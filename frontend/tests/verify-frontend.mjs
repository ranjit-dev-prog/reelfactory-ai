import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "..");
const CHUNKS_DIR = path.join(ROOT, ".next", "static", "chunks");
const SERVER_APP_DIR = path.join(ROOT, ".next", "server", "app");

function walkFiles(dir) {
  const results = [];
  if (!fs.existsSync(dir)) return results;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walkFiles(full));
    } else if (entry.isFile()) {
      results.push(full);
    }
  }
  return results;
}

function findBrowserExecutable() {
  const candidates = [
    process.env.CHROME_PATH,
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
  ].filter(Boolean);
  for (const exe of candidates) {
    if (fs.existsSync(exe)) return exe;
  }
  return null;
}

function getFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const addr = srv.address();
      srv.close(() => resolve(addr.port));
    });
  });
}

async function waitForHttp(url, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url);
      if (res.ok || res.status < 500) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function connectCdp(cdpPort) {
  const deadline = Date.now() + 15000;
  let wsUrl = null;
  while (Date.now() < deadline) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json();
      const target = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl) || list[0];
      if (target?.webSocketDebuggerUrl) {
        wsUrl = target.webSocketDebuggerUrl;
        break;
      }
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  if (!wsUrl) throw new Error("Could not connect to Chrome DevTools target");

  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, { once: true });
    ws.addEventListener("error", reject, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  const listeners = new Map();

  ws.addEventListener("message", (evt) => {
    const msg = JSON.parse(String(evt.data));
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
      else resolve(msg.result);
    } else if (msg.method && listeners.has(msg.method)) {
      for (const fn of listeners.get(msg.method)) fn(msg.params);
    }
  });

  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      const id = nextId++;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });

  const on = (method, fn) => {
    if (!listeners.has(method)) listeners.set(method, []);
    listeners.get(method).push(fn);
  };

  return { ws, send, on };
}

// ---------------------------------------------------------------------------
// 1. Static bundle & compiled Next.js route verification
// ---------------------------------------------------------------------------
assert.ok(fs.existsSync(CHUNKS_DIR), "Expected .next/static/chunks to exist. Run npm run build first.");

const jsFiles = walkFiles(CHUNKS_DIR).filter((f) => f.endsWith(".js"));
assert.ok(jsFiles.length > 0, "Expected compiled client JS chunks.");

const forbiddenPatterns = [
  /127\.0\.0\.1/,
  /localhost:8000/,
  /GEMINI_API_KEY/,
  /INTERNAL_TASK_SECRET/,
  /API_AUTH_TOKEN/,
  /CLOUD_SQL_PASSWORD/,
  /AIzaSy/,
  /Cloud Backend API Endpoint Needed/,
  /Configure NEXT_PUBLIC_API_BASE_URL/,
];

const allowSkipFiles = process.env.ALLOW_LOCAL_ENV_BUNDLE === "1";
for (const file of jsFiles) {
  const code = fs.readFileSync(file, "utf-8");
  for (const pat of forbiddenPatterns) {
    if (allowSkipFiles && (pat.source.includes("127") || pat.source.includes("localhost"))) {
      continue;
    }
    assert.equal(
      pat.test(code),
      false,
      `Forbidden pattern ${pat} found in compiled JS bundle: ${path.relative(ROOT, file)}`
    );
  }
}

const requiredRoutes = [
  "index.html",
  "login.html",
  "forgot-password.html",
  "dashboard.html",
  "topics.html",
  "scripts.html",
  "studio.html",
  "clips.html",
  "editor.html",
  "models.html",
  "library.html",
  "calendar.html",
  "brand.html",
  "settings.html",
  "admin.html",
];

for (const routeFile of requiredRoutes) {
  assert.ok(
    fs.existsSync(path.join(SERVER_APP_DIR, routeFile)),
    `Missing compiled Next.js route output: ${routeFile}`
  );
}

const indexHtml = fs.readFileSync(path.join(SERVER_APP_DIR, "index.html"), "utf-8");
const normalizedIndexHtml = indexHtml.replace(/<!--[\s\S]*?-->/g, "");
for (const expectedText of [
  "REELFACTORY // STUDIO",
  "New Chat",
  "Duration",
  "15s",
  "30s",
  "60s",
  "Tone",
  "Voice",
]) {
  assert.ok(
    normalizedIndexHtml.includes(expectedText),
    `Expected chatbot UI text '${expectedText}' on compiled '/' route`
  );
}

// ---------------------------------------------------------------------------
// 2. Live Browser E2E Verification on '/' (Chatbot UI + 4-Stage Tracker + Audio/Video)
// ---------------------------------------------------------------------------
async function runBrowserChatbotE2E() {
  const browserExe = findBrowserExecutable();
  if (!browserExe) {
    console.log("Skipping headless browser E2E check (Chrome/Edge executable not found).");
    return false;
  }

  const nextBin = path.join(ROOT, "node_modules", "next", "dist", "bin", "next");
  assert.ok(fs.existsSync(nextBin), "Expected Next.js binary in node_modules/next");

  const nextPort = await getFreePort();
  const cdpPort = await getFreePort();
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "rf-e2e-chrome-"));

  const nextProc = spawn(process.execPath, [nextBin, "start", "-H", "127.0.0.1", "-p", String(nextPort)], {
    cwd: ROOT,
    stdio: "ignore",
  });
  let browserProc = null;
  let cdp = null;

  try {
    await waitForHttp(`http://127.0.0.1:${nextPort}/`, 20000);

    browserProc = spawn(
      browserExe,
      [
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        `--remote-debugging-port=${cdpPort}`,
        `--user-data-dir=${userDataDir}`,
        "about:blank",
      ],
      { stdio: "ignore" }
    );

    cdp = await connectCdp(cdpPort);
    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    await cdp.send("Fetch.enable", {
      patterns: [
        { urlPattern: "*/health*" },
        { urlPattern: "*/api/*" },
        { urlPattern: "*/outputs/*" },
        { urlPattern: "*/storage/*" },
      ],
    });

    let pollCount = 0;
    let sawHealthPing = false;
    const tinyPngB64 =
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";

    cdp.on("Fetch.requestPaused", async (params) => {
      const { requestId, request } = params;
      const reqUrl = request.url;
      const corsHeaders = [
        { name: "Access-Control-Allow-Origin", value: `http://127.0.0.1:${nextPort}` },
        { name: "Access-Control-Allow-Credentials", value: "true" },
        { name: "Access-Control-Allow-Methods", value: "GET, POST, OPTIONS" },
        { name: "Access-Control-Allow-Headers", value: "Authorization, Content-Type, X-API-Key" },
      ];

      const jsonFulfill = (statusCode, bodyObj) =>
        cdp.send("Fetch.fulfillRequest", {
          requestId,
          responseCode: statusCode,
          responseHeaders: [
            ...corsHeaders,
            { name: "Content-Type", value: "application/json" },
          ],
          body: Buffer.from(JSON.stringify(bodyObj), "utf-8").toString("base64"),
        });

      try {
        if (request.method === "OPTIONS") {
          await cdp.send("Fetch.fulfillRequest", {
            requestId,
            responseCode: 204,
            responseHeaders: corsHeaders,
            body: "",
          });
          return;
        }

        if (reqUrl.endsWith("/health") || reqUrl.includes("/health?")) {
          sawHealthPing = true;
          await jsonFulfill(200, { status: "ok" });
          return;
        }

        if (reqUrl.includes("/api/auth/status")) {
          await jsonFulfill(200, { require_user_auth: false, user: null });
          return;
        }

        if (reqUrl.includes("/api/pipeline/generate") && request.method === "POST") {
          await jsonFulfill(200, {
            job_id: "e2e-job-001",
            project_id: "e2e-proj-001",
            status: "queued",
            progress: 0,
            current_step: "Queued for story & script generation",
          });
          return;
        }

        if (reqUrl.includes("/api/pipeline/jobs/e2e-job-001")) {
          pollCount += 1;
          if (pollCount === 1) {
            await jsonFulfill(200, {
              job_id: "e2e-job-001",
              project_id: "e2e-proj-001",
              status: "script",
              progress: 25,
              current_step: "Generating story & scene-by-scene script...",
              tone: "Suspense",
              duration_seconds: 15,
              voice_name: "en-US-AndrewNeural",
              stages: [
                { key: "script", label: "1. Story & Script", status: "running" },
                { key: "audio", label: "2. Voiceover & BGM", status: "pending" },
                { key: "clips", label: "3. Visual Clips & Subtitles", status: "pending" },
                { key: "render", label: "4. Final 9:16 Render", status: "pending" },
              ],
              script: {
                full_narration: "Did you know human sleep resets memory pathways every night?",
                scenes: [
                  {
                    scene_index: 0,
                    narration: "Human sleep resets memory pathways.",
                    visual_prompt: "Deep cosmic neural synapse glow",
                    camera_movement: "zoom_in",
                  },
                ],
              },
              clips: [],
            });
            return;
          }

          await jsonFulfill(200, {
            job_id: "e2e-job-001",
            project_id: "e2e-proj-001",
            status: "completed",
            progress: 100,
            current_step: "Final 9:16 MP4 reel ready to preview & download.",
            tone: "Suspense",
            duration_seconds: 15,
            voice_name: "en-US-AndrewNeural",
            stages: [
              { key: "script", label: "1. Story & Script", status: "completed" },
              { key: "audio", label: "2. Voiceover & BGM", status: "completed" },
              { key: "clips", label: "3. Visual Clips & Subtitles", status: "completed" },
              { key: "render", label: "4. Final 9:16 Render", status: "completed" },
            ],
            script: {
              full_narration: "Did you know human sleep resets memory pathways every night?",
              scenes: [
                {
                  scene_index: 0,
                  narration: "Human sleep resets memory pathways.",
                  visual_prompt: "Deep cosmic neural synapse glow",
                  camera_movement: "zoom_in",
                },
              ],
            },
            audio_url: "/outputs/e2e_voice.mp3",
            clips: [
              {
                scene_index: 0,
                narration: "Human sleep resets memory pathways.",
                visual_prompt: "Deep cosmic neural synapse glow",
                camera_movement: "zoom_in",
                image_url: "/storage/scenes/e2e_scene_1.png",
                duration_sec: 4.5,
                source_attribution: "Mock Test",
              },
            ],
            video_url: "/outputs/e2e_reel.mp4",
            thumbnail_url: "/storage/scenes/e2e_scene_1.png",
            duration_sec: 15.0,
          });
          return;
        }

        if (reqUrl.includes("/storage/") || reqUrl.includes(".png")) {
          await cdp.send("Fetch.fulfillRequest", {
            requestId,
            responseCode: 200,
            responseHeaders: [
              ...corsHeaders,
              { name: "Content-Type", value: "image/png" },
            ],
            body: tinyPngB64,
          });
          return;
        }

        if (reqUrl.includes(".mp3") || reqUrl.includes(".mp4")) {
          await cdp.send("Fetch.fulfillRequest", {
            requestId,
            responseCode: 200,
            responseHeaders: [
              ...corsHeaders,
              { name: "Content-Type", value: reqUrl.includes(".mp3") ? "audio/mpeg" : "video/mp4" },
            ],
            body: "",
          });
          return;
        }

        await cdp.send("Fetch.continueRequest", { requestId });
      } catch {
        // ignore if closing
      }
    });

    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${nextPort}/` });

    const waitEval = async (expr, timeoutMs = 15000) => {
      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        const res = await cdp.send("Runtime.evaluate", {
          expression: expr,
          returnByValue: true,
        });
        if (res?.result?.value) return res.result.value;
        await new Promise((r) => setTimeout(r, 200));
      }
      throw new Error(`Timed out waiting for DOM condition: ${expr}`);
    };

    // Wait for SSR HTML + React 19 client hydration on textarea & submit button
    await waitEval(
      `(() => {
        const ta = document.querySelector('textarea');
        const btn = document.querySelector('button[aria-label="Generate Reel"]');
        if (!ta || !btn) return false;
        return Object.keys(ta).some((k) => k.startsWith('__reactProps') || k.startsWith('__reactFiber'));
      })()`
    );

    // Focus textarea and type via real Chromium CDP Input.insertText
    await cdp.send("Runtime.evaluate", {
      expression: `(() => { document.querySelector('textarea').focus(); return true; })()`,
    });
    await cdp.send("Input.insertText", { text: "3 psychology facts about sleep" });

    // Confirm Generate Reel button became enabled, then click it
    await waitEval(
      `(() => {
        const btn = document.querySelector('button[aria-label="Generate Reel"]');
        return Boolean(btn && !btn.disabled);
      })()`,
      8000
    );
    await cdp.send("Runtime.evaluate", {
      expression: `(() => { document.querySelector('button[aria-label="Generate Reel"]').click(); return true; })()`,
    });

    // Verify 4-stage tracker renders
    await waitEval(
      `(() => {
        const el = document.querySelector('[data-testid="pipeline-stage-tracker"]');
        if (!el) return false;
        const txt = el.textContent || '';
        return (
          txt.includes('01 Story') &&
          txt.includes('02 Voiceover') &&
          txt.includes('03 Visual Clips') &&
          txt.includes('04 9:16 Master Render')
        );
      })()`
    );

    assert.ok(sawHealthPing, "Expected silent wakeUpServer() ping to /health on page mount.");

    // Wait for completed pipeline <audio>, <video>, Download MP4, and zero localStorage persistence
    await waitEval(
      `Boolean(
        document.querySelector('audio') &&
        document.querySelector('video') &&
        (document.body.innerText || '').includes('Download MP4') &&
        (document.body.innerText || '').includes('Regenerate')
      )`,
      15000
    );

    const lsCount = await cdp.send("Runtime.evaluate", {
      expression: "window.localStorage.length + window.sessionStorage.length",
      returnByValue: true,
    });
    assert.equal(lsCount?.result?.value, 0, "Expected zero localStorage/sessionStorage persistence.");

    return true;
  } finally {
    try {
      cdp?.ws?.close();
    } catch {
      // ignore
    }
    try {
      browserProc?.kill("SIGTERM");
    } catch {
      // ignore
    }
    try {
      nextProc?.kill("SIGTERM");
    } catch {
      // ignore
    }
    try {
      fs.rmSync(userDataDir, { recursive: true, force: true });
    } catch {
      // ignore
    }
  }
}

const ranBrowserE2E = await runBrowserChatbotE2E();
console.log(
  `Frontend verification passed: ${jsFiles.length} JS chunk(s) scanned cleanly, ${requiredRoutes.length} routes compiled, browserChatbotE2E=${ranBrowserE2E}.`
);
