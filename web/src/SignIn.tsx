import { useState } from "react";
import { postJson, safeNext } from "./api";
import { navigate } from "./router";

// Staff sign-in: email, then the 6-digit code from `codes@`. English only.

type Step = "email" | "code";

const CODE_PROBLEMS: Record<string, string> = {
  wrong: "That code isn't right. Check the email and try again.",
  expired: "That code has expired. Ask for a new one.",
  used: "That code was already used. Ask for a new one.",
  replaced: "A newer code was sent after that one. Use the latest email, or ask for a new one.",
  locked: "Too many wrong tries on that code. Ask for a new one.",
};

export function SignIn() {
  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function askForCode(): Promise<boolean> {
    setProblem(null);
    setNotice(null);
    setBusy(true);
    try {
      const response = await postJson("/auth/code", { email });
      if (response.status === 429) {
        setProblem("Too many requests. Please wait a while and try again.");
        return false;
      }
      if (!response.ok) {
        setProblem("Something went wrong. Please try again.");
        return false;
      }
      return true;
    } catch {
      setProblem("Couldn't reach the server. Please try again.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function sendCode(event: React.FormEvent) {
    event.preventDefault();
    if (await askForCode()) {
      setCode("");
      setStep("code");
    }
  }

  async function resend() {
    if (await askForCode()) {
      setCode("");
      setNotice("If that address belongs to someone on the team, a new code is on its way.");
    }
  }

  async function verify(event: React.FormEvent) {
    event.preventDefault();
    setProblem(null);
    setNotice(null);
    setBusy(true);
    try {
      const response = await postJson("/auth/verify", { email, code });
      if (response.ok) {
        const next = safeNext(new URLSearchParams(window.location.search).get("next"));
        // A link from the docs site returns through the server, which issues the Docs Pass.
        if (next.startsWith("/api/")) window.location.assign(next);
        else navigate(next, { replace: true });
        return;
      }
      const body = await response.json().catch(() => null);
      setProblem(CODE_PROBLEMS[body?.error as string] ?? "Couldn't sign you in. Ask for a new code.");
    } catch {
      setProblem("Couldn't reach the server. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <p className="text-xs font-medium uppercase tracking-widest text-rose-700">Staff sign-in</p>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Wedding Planner Hub</h1>
      </header>

      {step === "email" ? (
        <form onSubmit={sendCode} className="flex flex-col gap-4">
          <label className="flex flex-col gap-1.5 text-sm font-medium text-stone-700">
            Your email
            <input
              type="email"
              name="email"
              autoComplete="email"
              inputMode="email"
              autoCapitalize="none"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-base text-stone-900"
            />
          </label>
          <p className="text-sm text-stone-500">We'll email you a 6-digit code. There is no password.</p>
          <Message problem={problem} notice={notice} />
          <button type="submit" disabled={busy} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60">
            Send code
          </button>
        </form>
      ) : (
        <form onSubmit={verify} className="flex flex-col gap-4">
          <p className="text-sm text-stone-600">
            If that address belongs to someone on the team, we've sent a 6-digit code to it. It works once, for 10 minutes.
          </p>
          <label className="flex flex-col gap-1.5 text-sm font-medium text-stone-700">
            6-digit code
            <input
              type="text"
              name="code"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]*"
              maxLength={6}
              required
              autoFocus
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-center font-mono text-2xl tracking-[0.4em] text-stone-900"
            />
          </label>
          <Message problem={problem} notice={notice} />
          <button type="submit" disabled={busy || code.length !== 6} className="rounded-xl bg-rose-700 px-4 py-3 text-base font-medium text-white disabled:opacity-60">
            Sign in
          </button>
          <button type="button" onClick={resend} disabled={busy} className="rounded-xl border border-stone-300 bg-white px-4 py-3 text-base font-medium text-stone-800 disabled:opacity-60">
            Send a new code
          </button>
          <button type="button" onClick={() => { setStep("email"); setProblem(null); setNotice(null); }} className="text-sm text-stone-500 underline">
            Use a different email
          </button>
        </form>
      )}
    </main>
  );
}

function Message({ problem, notice }: { problem: string | null; notice: string | null }) {
  if (problem)
    return (
      <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">
        {problem}
      </p>
    );
  if (notice)
    return (
      <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        {notice}
      </p>
    );
  return null;
}
