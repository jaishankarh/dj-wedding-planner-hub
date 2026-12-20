import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { App } from "./App";
import { installErrorListeners } from "./clientErrors";

// Uncaught errors, unhandled rejections and CSP violations are reported from the first moment (#149).
installErrorListeners(window);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
