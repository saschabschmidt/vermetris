import { QueryClient } from "@tanstack/react-query";
import { ApiFehler } from "./client";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Fehler der Anfrage selbst (4xx) nicht wiederholen, nur Verbindungs- und Serverfehler einmal.
      retry: (anzahl, fehler) => anzahl < 1 && !(fehler instanceof ApiFehler && fehler.status >= 400 && fehler.status < 500),
    },
  },
});
