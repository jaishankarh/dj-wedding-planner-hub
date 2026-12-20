import { useEffect, useState } from "react";

// Staff/system page: English, not through the guest translation layer.

/** Written by the deploy next to the bundle (dev: served by vite.config.ts). */
export type RuntimeConfig = { environment: string; release: string; apiBase: string };

type Health =
  | { state: "checking" }
  | { state: "ok"; schemaRevision: string | null }
  | { state: "down"; reason: string };

type Loaded = { state: "loading" } | { state: "failed" } | { state: "ready"; config: RuntimeConfig };

async function getJson(url: string): Promise<{ ok: boolean; body: Record<string, unknown> | null }> {
  const res = await fetch(url, { cache: "no-store" });
  const body = await res.json().catch(() => null);
  return { ok: res.ok, body };
}

async function loadConfig(): Promise<RuntimeConfig | null> {
  try {
    const { ok, body } = await getJson("/config.json");
    return ok && body ? (body as RuntimeConfig) : null;
  } catch {
    return null;
  }
}

async function checkHealth(apiBase: string): Promise<Health> {
  try {
    const { ok, body } = await getJson(`${apiBase}/health`);
    if (ok) return { state: "ok", schemaRevision: (body?.schema_revision as string | null) ?? null };
    if (body?.database === "unreachable") return { state: "down", reason: "database unreachable" };
    return { state: "down", reason: "error response" };
  } catch {
    return { state: "down", reason: "no response" };
  }
}

export function Shell() {
  const [loaded, setLoaded] = useState<Loaded>({ state: "loading" });
  const [health, setHealth] = useState<Health>({ state: "checking" });

  useEffect(() => {
    let live = true;
    (async () => {
      const config = await loadConfig();
      if (!live) return;
      if (!config) return setLoaded({ state: "failed" });
      setLoaded({ state: "ready", config });
      const result = await checkHealth(config.apiBase);
      if (live) setHealth(result);
    })();
    return () => {
      live = false;
    };
  }, []);

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col gap-6 px-5 py-8">
      <header>
        <p className="text-xs font-medium uppercase tracking-widest text-rose-700">System status</p>
        <h1 className="mt-1 text-2xl font-semibold text-stone-900">Wedding Planner Hub</h1>
      </header>

      {loaded.state === "failed" ? (
        <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          Couldn't load /config.json. The deploy writes it next to the app; check the last deploy.
        </p>
      ) : (
        <dl className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
          <Row label="Environment" testId="environment">
            {loaded.state === "ready" ? loaded.config.environment : "…"}
          </Row>
          <Row label="Release" testId="release">
            <span className="font-mono [overflow-wrap:anywhere]">{loaded.state === "ready" ? loaded.config.release : "…"}</span>
          </Row>
          <Row label="API" testId="api-health">
            <HealthBadge health={health} />
          </Row>
        </dl>
      )}
    </main>
  );
}

function Row({ label, testId, children }: { label: string; testId: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3">
      <dt className="shrink-0 text-sm text-stone-500">{label}</dt>
      <dd data-testid={testId} className="min-w-0 text-right text-base font-medium text-stone-900">
        {children}
      </dd>
    </div>
  );
}

function HealthBadge({ health }: { health: Health }) {
  if (health.state === "checking") return <span className="text-stone-500">Checking…</span>;
  if (health.state === "ok")
    return (
      <span className="inline-flex items-center gap-2">
        <span aria-hidden className="size-2.5 rounded-full bg-emerald-500" />
        OK
        {health.schemaRevision && (
          <span className="text-sm font-normal text-stone-500">schema {health.schemaRevision}</span>
        )}
      </span>
    );
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="size-2.5 rounded-full bg-red-500" />
      Down
      <span className="text-sm font-normal text-stone-500">{health.reason}</span>
    </span>
  );
}
