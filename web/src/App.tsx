import { Home } from "./Home";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { usePath } from "./router";

/** Screens: `/` signed-in home, `/sign-in`, `/status` (the system status page). */
export function App() {
  const path = usePath();
  if (path === "/sign-in") return <SignIn />;
  if (path === "/status") return <Shell />;
  return <Home />;
}
