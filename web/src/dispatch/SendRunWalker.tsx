import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { card, primary, secondary } from "../householdUi";
import { didNotSend, flush, type Result, type Tap } from "./outbox";

// The walker of a Send Run (Spec 4.4, #217): one item at a time, "12 of 40", skip, pause, resume,
// finish, and on to the next when the sender comes back from their app. It knows nothing of
// Households: the run comes from a `source` (the server's answers and how to show one item), so
// Spec 5.4's Notice Run can reuse it.

/** `key` changes when the same item has something else to send, so its card starts afresh. */
export type RunItem = { id: string; name: string; reason?: string; by?: string; key?: string; target?: string | null };
export type RunState = {
  run: {
    id: string; paused: boolean; finished: boolean; total: number; sent: number; skipped: number; number: number;
    filter: { channel: string | null; include_sent?: boolean };
  };
  item: RunItem | null;
  skipped: RunItem[]; unreachable: RunItem[]; just_sent: RunItem[];
};
export type Tapped = (body: Tap, owner: string, delivery: Promise<Result>) => void;
/** The run as it now stands, "finished" if it has been finished (here or elsewhere), or null if it couldn't be read. */
export type RunAnswer = RunState | "finished" | null;
export type RunSource = {
  current: () => Promise<RunAnswer>;
  act: (runId: string, action: "skip" | "pause" | "resume" | "finish", item?: RunItem) => Promise<RunAnswer>;
  /** The item to send now; `onTapped` and `onUndone` tell the walker how its send went. */
  Card: (props: { item: RunItem; run: RunState["run"]; onTapped: Tapped; onUndone: (delivery: Promise<unknown>) => void }) => ReactNode;
  /** A list at the end: what each row links to, and the words over those that can't be messaged. */
  row: (item: RunItem) => ReactNode;
  unreachableNote: string;
  reasons: Record<string, string>;
};

type Last = { item: RunItem; body: Tap; owner: string; delivery: Promise<Result>; result?: Result };

function EndList({ title, note, items, source }: { title: string; note?: string; items: RunItem[]; source: RunSource }) {
  if (items.length === 0) return null;
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold text-stone-900">{title} <span className="text-sm font-normal text-stone-500">{items.length}</span></h2>
      {note && <p className="text-sm text-stone-600">{note}</p>}
      <ul className="divide-y divide-stone-200 rounded-xl border border-stone-200 bg-white shadow-sm">
        {items.map((i) => (
          <li key={i.id} className="flex flex-col gap-1 px-4 py-3 text-base text-stone-900">
            {source.row(i)}
            {i.reason && <span className="text-sm text-stone-500">{source.reasons[i.reason]}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function SendRunWalker({ initial, source, onStartAnother }: { initial: RunState; source: RunSource; onStartAnother: () => void }) {
  const [state, setState] = useState(initial);
  const [last, setLast] = useState<Last | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [gone, setGone] = useState(false); // finished elsewhere, so there is nothing more to read
  const away = useRef(false);
  const lastRef = useRef<Last | null>(null);
  const takingBack = useRef<Promise<unknown>>(Promise.resolve());
  const finished = gone || state.run.finished;

  const remember = useCallback((next: Last | null) => {
    lastRef.current = next;
    setLast(next);
  }, []);

  const show = useCallback((found: RunAnswer) => {
    if (found === "finished") setGone(true);
    else if (found) setState(found);
    setProblem(found ? "" : "Couldn't reach the run. Check your connection and try again.");
  }, []);

  // Back from the app: wait for the tap to be recorded, then read the run as it now stands.
  const refresh = useCallback(async () => {
    const tapped = lastRef.current;
    if (tapped) {
      const result = await tapped.delivery;
      if (lastRef.current === tapped && !tapped.result) remember({ ...tapped, result });
    }
    await takingBack.current;
    await flush();
    show(await source.current().catch(() => null));
  }, [remember, show, source]);

  // A send the sheet is taking back (the share sheet may refuse after the run has moved on): forget
  // it, and read the run again once the API has been told, so the item is back.
  function takenBack(item: RunItem, delivery: Promise<unknown>) {
    if (lastRef.current?.item.id === item.id) remember(null);
    takingBack.current = delivery
      .then(async () => show(await source.current().catch(() => null)))
      .catch(() => undefined);
  }

  useEffect(() => {
    if (finished) return;
    const left = () => { away.current = true; };
    const back = () => {
      if (!away.current) return;
      away.current = false;
      refresh().catch(() => undefined);
    };
    const visibility = () => (document.visibilityState === "hidden" ? left() : back());
    const online = () => { refresh().catch(() => undefined); };
    window.addEventListener("blur", left);
    window.addEventListener("focus", back);
    window.addEventListener("online", online);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      window.removeEventListener("blur", left);
      window.removeEventListener("focus", back);
      window.removeEventListener("online", online);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [finished, refresh]);

  async function act(action: "skip" | "pause" | "resume" | "finish") {
    setBusy(true);
    const skipped = state.item;
    show(await source.act(state.run.id, action, skipped ?? undefined).catch(() => null));
    if (action === "skip" && lastRef.current?.item.id === skipped?.id) remember(null); // an earlier send can still be taken back
    setBusy(false);
  }

  async function undo(tapped: Last) {
    const result = await tapped.delivery;
    await didNotSend({ owner: tapped.owner, householdId: tapped.item.id, body: tapped.body }, result.id);
    remember(null);
    show(await source.current().catch(() => null));
  }

  const { run, item } = state;
  const keyOf = (i?: RunItem | null) => i?.key ?? i?.id;
  const movedOn = last && keyOf(last.item) !== keyOf(item) ? last : null;
  const tappedThis = last && keyOf(last.item) === keyOf(item);

  return (
    <div className="flex flex-col gap-4">
      {movedOn && (
        <div className="flex flex-col gap-2 rounded-xl bg-stone-100 px-4 py-3">
          <p role="status" className="text-sm text-stone-800">
            {movedOn.result?.refused && !movedOn.result.recorded
              ? `The send to ${movedOn.item.name} couldn't be recorded, so it doesn't count as sent.`
              : `Recorded as sent to ${movedOn.item.name}.`}
          </p>
          {!movedOn.result?.refused && <button type="button" onClick={() => undo(movedOn).catch(() => undefined)} className={secondary}>I didn't send it</button>}
        </div>
      )}
      {state.just_sent.map((j) => (
        <p key={j.id} className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Just sent by {j.by}: {j.name}. Left out of this run.</p>
      ))}
      {problem && <p role="alert" className="text-sm text-rose-700">{problem}</p>}

      {gone ? (
        <p className="text-base text-stone-800">This Send Run is finished. It may have been finished on another device.</p>
      ) : finished ? (
        <p className="text-base text-stone-800">Send Run finished. {run.sent} of {run.total} sent.</p>
      ) : run.paused ? (
        <div className={card}>
          <p className="text-base text-stone-800">This run is paused: {run.sent} of {run.total} sent. It is waiting here, on any device you sign in on.</p>
          <button type="button" disabled={busy} onClick={() => act("resume")} className={primary}>Resume</button>
          <button type="button" disabled={busy} onClick={() => act("finish")} className={secondary}>Finish the run</button>
        </div>
      ) : (
        <>
          <p data-testid="run-progress" className="text-base font-semibold text-stone-900">
            {item ? `${run.number} of ${run.total}` : `${run.sent} of ${run.total} sent`}
            <span className="ml-2 text-sm font-normal text-stone-500">{run.sent} sent · {run.skipped} skipped</span>
          </p>
          {item ? (
            <section aria-label="Now sending" className="flex flex-col gap-3">
              <h2 className="break-words text-xl font-semibold text-stone-900">{item.name}</h2>
              <source.Card key={keyOf(item)} item={item} run={run} onTapped={(body, owner, delivery) => remember({ item, body, owner, delivery })} onUndone={(delivery) => takenBack(item, delivery)} />
              {tappedThis && <button type="button" onClick={() => refresh().catch(() => undefined)} className={primary}>Next</button>}
              <button type="button" disabled={busy} onClick={() => act("skip")} className={secondary}>Skip</button>
            </section>
          ) : (
            <p className="text-base text-stone-800">That's everyone in this run.</p>
          )}
          <div className="grid grid-cols-2 gap-3">
            {item && <button type="button" disabled={busy} onClick={() => act("pause")} className={secondary}>Pause</button>}
            <button type="button" disabled={busy} onClick={() => act("finish")} className={item ? secondary : `${primary} col-span-2`}>Finish</button>
          </div>
        </>
      )}

      {!gone && (finished || !item) && (
        <>
          <EndList title="Can't be messaged" note={source.unreachableNote} items={state.unreachable} source={source} />
          <EndList title="Skipped" items={state.skipped} source={source} />
        </>
      )}
      {finished && <button type="button" onClick={onStartAnother} className={primary}>Start another run</button>}
    </div>
  );
}
