import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
// Schriften liegen im Projekt (keine Anfragen an externe Server).
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./index.css";
import App from "./App.tsx";
import { queryClient } from "./api/queryClient";
import { DarstellungProvider } from "./design";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <DarstellungProvider>
        <App />
      </DarstellungProvider>
    </QueryClientProvider>
  </StrictMode>,
);
