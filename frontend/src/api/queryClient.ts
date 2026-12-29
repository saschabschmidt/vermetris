import { MutationCache, QueryClient, type InvalidateOptions, type InvalidateQueryFilters, type QueryKey } from "@tanstack/react-query";
import { ApiFehler } from "./client";

/**
 * Lädt eine Abfrage noch zum ersten Mal, verwendet React Query die laufende Anfrage auch nach
 * `invalidateQueries` weiter. Wurde sie vor dem Speichern beantwortet, bliebe der alte Stand stehen.
 * Deshalb wird eine solche Anfrage verworfen und neu gestellt.
 *
 * Dasselbe gilt für Abfragen, die in einem verlassenen Reiter oder auf der vorigen Seite noch laden:
 * Ihre späte Antwort gälte sonst als frisch. Sie werden verworfen und beim nächsten Öffnen neu geladen.
 */
class AktuellerQueryClient extends QueryClient {
  override invalidateQueries<TKey extends QueryKey = QueryKey>(filter?: InvalidateQueryFilters<TKey>, optionen: InvalidateOptions = {}): Promise<void> {
    if (filter?.refetchType !== "none" && optionen.cancelRefetch !== false) {
      for (const abfrage of this.getQueryCache().findAll({ ...filter, type: "active", fetchStatus: "fetching" })) {
        if (abfrage.state.data === undefined) void abfrage.cancel({ silent: true });
      }
    }
    for (const abfrage of this.getQueryCache().findAll({ ...filter, type: "inactive", fetchStatus: "fetching" })) {
      void abfrage.cancel({ revert: true });
    }
    return super.invalidateQueries(filter, optionen);
  }
}

export const queryClient = new AktuellerQueryClient({
  // Offene Eingaben und die Grafiken auf den Seiten hängen von fast allen Angaben ab:
  // nach jeder Änderung neu ermitteln.
  mutationCache: new MutationCache({
    onSuccess: () => {
      for (const k of ["offene-eingaben", "analytics"]) void queryClient.invalidateQueries({ queryKey: [k] });
    },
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
