import React from "react";
import ReactDOM from "react-dom/client";
import "./design-system/tokens.css";
import "./design-system/primitives.css";
import { ThemeProvider } from "./design-system";
import { App } from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>
);
