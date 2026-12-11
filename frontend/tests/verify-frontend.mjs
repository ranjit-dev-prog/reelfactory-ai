import assert from "node:assert/strict";
import fs from "node:fs";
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

console.log(
  `Frontend verification passed: ${jsFiles.length} JS chunk(s) scanned cleanly and ${requiredRoutes.length} routes compiled.`
);
