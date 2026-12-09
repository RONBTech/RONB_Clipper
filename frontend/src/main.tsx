import "@astryxdesign/core/reset.css";
import "@astryxdesign/core/astryx.css";
import "./app.css";
import {StrictMode} from "react";
import {createRoot} from "react-dom/client";
import {Theme} from "@astryxdesign/core/theme";
import {themes, defaultThemeSlug} from "./astryx-themes";
import {AppProvider} from "./store";
import App from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Theme theme={(themes as any)[defaultThemeSlug]} mode="light">
      <AppProvider>
        <App />
      </AppProvider>
    </Theme>
  </StrictMode>,
);
