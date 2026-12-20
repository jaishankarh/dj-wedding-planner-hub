import { useEffect, useState } from "react";
import { apiFetch } from "./api";

export type MyAccess = { role: string; permissions: string[] };

/** The caller's Role and Permissions, for showing or hiding controls. The API decides every call. */
export function useMyAccess(): MyAccess | null {
  const [access, setAccess] = useState<MyAccess | null>(null);
  useEffect(() => {
    let live = true;
    apiFetch("/my-access")
      .then(async (r) => (live && r.ok ? setAccess(await r.json()) : undefined))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return access;
}
