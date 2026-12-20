import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { App } from "./App";
import { installErrorListeners } from "./clientErrors";
import { registerServiceWorker } from "./registerServiceWorker";

// Uncaught errors, unhandled rejections and CSP violations are reported from the first moment (#149).
installErrorListeners(window);
// The Installable Web App's service worker (#259): the shell opens with no signal.
registerServiceWorker();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
