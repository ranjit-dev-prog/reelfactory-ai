"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { ArrowRight, Sparkles } from "lucide-react";

export default function ForgotPasswordRedirectPage() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/");
  }, [router]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#050505] px-4 text-white">
      <div className="w-full max-w-md rounded-2xl border border-white/10 bg-white/[0.04] p-7 text-center shadow-[0_8px_32px_rgba(0,0,0,0.8)] backdrop-blur-2xl">
        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-xl border border-white/15 bg-white/[0.06]">
          <Sparkles className="h-5 w-5 text-white" />
        </div>
        <h1 className="font-mono text-sm font-semibold tracking-widest text-white">
          REELFACTORY // STUDIO
        </h1>
        <p className="mt-2 text-sm text-zinc-400">
          Open workspace mode enabled — accounts and password recovery are not needed.
        </p>
        <Link
          href="/"
          className="mt-5 inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-semibold text-black transition hover:bg-neutral-200"
        >
          <span>Open Chatbot Studio</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>
    </div>
  );
}
