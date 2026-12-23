import { useEffect, useState } from "react";
import { PublicHome } from "./guest/PublicHome";
import { Home } from "./Home";

// `/`: a signed-in person's home, or the public page for everyone else (#378). Only a plain 401
// means signed out; with no answer (offline) the signed-in home stays, as before.
export function HomeScreen() {
  const [signedOut, setSignedOut] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    fetch("/api/auth/me", { cache: "no-store" })
      .then((response) => live && setSignedOut(response.status === 401))
      .catch(() => live && setSignedOut(false));
    return () => {
      live = false;
    };
  }, []);
  if (signedOut === null) return <main className="min-h-dvh" aria-busy="true" />;
  return signedOut ? <PublicHome /> : <Home />;
}
