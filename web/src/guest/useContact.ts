import { useEffect, useState } from "react";

/** The families' address, from settings; never written into the pages. */
export function useContact(): string | null | undefined {
  const [email, setEmail] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    fetch("/api/public-contact", { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => live && setEmail(body?.email ?? null))
      .catch(() => live && setEmail(null));
    return () => {
      live = false;
    };
  }, []);
  return email;
}
