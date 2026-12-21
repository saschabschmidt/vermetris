import { MutationCache, QueryClient } from "@tanstack/react-query";
import { ApiFehler } from "./client";

export const queryClient = new QueryClient({
  // Offene Eingaben hängen von Vertrag, WEG, Erwerb und Darlehen ab: nach jeder Änderung neu ermitteln.
  mutationCache: new MutationCache({
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ["offene-eingaben"] }); },
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Fehler der Anfrage selbst (4xx) nicht wiederholen, nur Verbindungs- und Serverfehler einmal.
      retry: (anzahl, fehler) => anzahl < 1 && !(fehler instanceof ApiFehler && fehler.status >= 400 && fehler.status < 500),
    },
  },
});
