import { useEffect, useState } from "react";
import { sitzungsFetch } from "../api/client";
import type { Sitzungsfristen } from "../api/client";
import { Button, useDarstellung } from "../design";

const VORWARNZEIT = 120_000;

export function Sitzungswarnung({ fristen }: { fristen: Sitzungsfristen | null }) {
  const { attribute } = useDarstellung();
  const [warnung, setWarnung] = useState<"leerlauf" | "absolut" | null>(null);
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");

  useEffect(() => {
    if (!fristen) return;
    let timer: number;
    const aktualisieren = () => {
      window.clearTimeout(timer);
      const jetzt = Date.now();
      const absolutRest = fristen.gueltigBis - jetzt;
      const rest = Math.min(absolutRest, fristen.leerlaufBis - jetzt);
      if (document.visibilityState !== "visible" || rest <= 0) {
        setWarnung(null);
        return;
      }
      if (rest > VORWARNZEIT) {
        setWarnung(null);
        timer = window.setTimeout(aktualisieren, rest - VORWARNZEIT);
      } else if (absolutRest <= VORWARNZEIT) {
        setWarnung("absolut");
        timer = window.setTimeout(aktualisieren, rest);
      } else {
        setWarnung("leerlauf");
        timer = window.setTimeout(aktualisieren, Math.min(rest, absolutRest - VORWARNZEIT));
      }
    };
    aktualisieren();
    document.addEventListener("visibilitychange", aktualisieren);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", aktualisieren);
    };
  }, [fristen]);

  const verlaengern = async () => {
    setLaedt(true);
    setFehler("");
    try {
      const antwort = await sitzungsFetch("/api/auth/status", { cache: "no-store" });
      if (!antwort.ok && antwort.status !== 401) throw new Error();
    } catch {
      setFehler("Die Sitzung konnte gerade nicht verlängert werden.");
    } finally {
      setLaedt(false);
    }
  };

  if (!warnung || !fristen) return null;
  const absolut = warnung === "absolut";
  return (
    <div {...attribute} className="sticky top-0 z-40 flex flex-wrap items-center justify-center gap-2 border-b border-line bg-raised px-4 py-2 font-sans text-sm text-ink">
      <span role="status">{absolut
        ? `Sitzung endet um ${new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit" }).format(fristen.gueltigBis)} – danach neu anmelden`
        : "Deine Sitzung läuft in 2 Minuten ab"}</span>
      {!absolut && <Button disabled={laedt} onClick={() => void verlaengern()}>Angemeldet bleiben</Button>}
      {fehler && <span role="alert" className="text-danger">{fehler}</span>}
    </div>
  );
}
