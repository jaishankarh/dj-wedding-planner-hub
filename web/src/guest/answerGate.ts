import type { ReactNode } from "react";

// The gate slot of the link pages (Spec 4.3, #195). Spec 4.1 (#207) fills it in: until the Household
// has accepted the Privacy Notice, `notice` is the notice and `open` is false. The page renders
// `notice` before everything it can answer, and shows answer controls only when `open`; the
// invitation itself always shows. The API refuses answers on its own side (`answer_scope`).

export type AnswerGate = { open: boolean; notice: ReactNode };

export function useAnswerGate(): AnswerGate {
  return { open: true, notice: null };
}
