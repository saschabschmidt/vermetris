import { useCallback, useEffect, useRef } from "react";
import { useBlocker, useLocation } from "react-router-dom";
import type { BlockerFunction } from "react-router-dom";
import { Button, Dialog } from "../design";
import { geschuetzteDialoge } from "../lib/verlustschutz";

/**
 * Fragt nach, bevor „Zurück“ oder „Vorwärts“ eine Seite mit offenem Dialog verlässt. Auf dem
 * Trackpad löst waagerechtes Scrollen leicht die Zurück-Geste aus; die Eingaben wären weg.
 * Links und Weiterleitungen nach dem Speichern sind nicht betroffen. Verlässt der Browser
 * die Anwendung ganz (Neuladen, Tab schließen, Zurück zu einer fremden Seite), kann nur
 * dessen eigene Warnung erscheinen.
 */
export function Verlustschutz() {
  const ort = useLocation();
  const verwerfen = useRef(false);
  const blockieren = useCallback<BlockerFunction>(
    ({ historyAction }) => historyAction === "POP" && geschuetzteDialoge().length > 0, []);
  const blocker = useBlocker(blockieren);

  useEffect(() => {
    const warnen = (e: BeforeUnloadEvent) => {
      if (geschuetzteDialoge().length > 0) e.preventDefault();
    };
    window.addEventListener("beforeunload", warnen);
    return () => window.removeEventListener("beforeunload", warnen);
  }, []);

  // Führt „Zurück“ nur zu einem anderen Reiter derselben Seite, bliebe der verworfene Dialog offen.
  useEffect(() => {
    if (!verwerfen.current) return;
    verwerfen.current = false;
    geschuetzteDialoge().forEach((d) => d.close());
  }, [ort]);

  if (blocker.state !== "blocked") return null;
  const titel = geschuetzteDialoge().at(-1)?.getAttribute("aria-label");
  return (
    <Dialog offen ohneVerlustschutz titel="Seite verlassen?" beiSchliessen={() => blocker.reset()} aktionen={<>
      <Button variante="primaer" onClick={() => blocker.reset()}>Weiter bearbeiten</Button>
      <Button variante="gefahr" onClick={() => { verwerfen.current = true; blocker.proceed(); }}>Verwerfen und verlassen</Button>
    </>}>
      <p className="m-0">{titel ? `„${titel}“ ist` : "Ein Dialog ist"} noch offen. Wenn du die Seite jetzt verlässt, gehen nicht gespeicherte Eingaben verloren.</p>
    </Dialog>
  );
}
