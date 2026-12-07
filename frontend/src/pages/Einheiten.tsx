// Alle Einheiten (23.11.2026): Miete wird je Einheit fällig; Objekte bleiben über die Objektseite erreichbar.
import { Link } from "react-router-dom";
import { Panel, SeitenKopf } from "../design";
import { useEinheiten } from "../api/stammdaten";
import { EinheitenTabelle } from "../components/EinheitenTabelle";

export default function Einheiten() {
  const einheiten = useEinheiten();
  return (
    <>
      <SeitenKopf
        titel="Einheiten"
        unter={einheiten.data ? `${einheiten.data.length} Einheiten` : undefined}
        aktionen={
          <span className="flex gap-2">
            <Link to="/erwerbe/neu" className="inline-flex h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised">Erwerb erfassen</Link>
            <Link to="/objekte" className="inline-flex h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised">Objekte</Link>
          </span>
        }
      />
      <Panel titel="Einheiten mit Mieter und Miete des Monats">
        <div className="pb-2"><EinheitenTabelle /></div>
      </Panel>
    </>
  );
}
