// Restschuld, Zinsbindungen und Kapitaldienstdeckung für ein Objekt, eine Einheit oder einen Erwerb, umschaltbar in einem Block.
import { useState } from "react";
import { Button, FehlerAnzeige, Laden, Panel } from "../../design";
import { useFinanzierungsVerlauf } from "../../api/analytics";
import type { FinanzierungsUmfang } from "../../api/analytics";
import { Kapitaldienstdeckung, RestschuldGrafik, RestschuldTabelle, ZinsbindungGrafik, ZinsbindungTabelle } from "./Finanzierungsuebersicht";
import type { Sicht } from "./Finanzierungsuebersicht";

type Art = "restschuld" | "zinsbindung" | "dscr";
const TITEL: Record<Art, string> = { restschuld: "Restschuldverlauf", zinsbindung: "Zinsbindungen", dscr: "Kapitaldienstdeckung (DSCR)" };
const SICHTEN: Record<Sicht, string> = { zahlungsfluss: "Zahlungsfluss", kaltmiete: "Nettokaltmiete" };

function Umschalter<T extends string>({ name, werte, wert, setzen }: { name: string; werte: Record<T, string>; wert: T; setzen: (w: T) => void }) {
  return <div className="flex flex-wrap gap-1" role="group" aria-label={name}>{(Object.keys(werte) as T[]).map(w => <Button key={w} groesse="klein"
    variante={wert === w ? "sekundaer" : "leise"} aria-pressed={wert === w} onClick={() => setzen(w)}>{werte[w]}</Button>)}</div>;
}

export default function FinanzierungImVerlauf({ umfang }: { umfang: FinanzierungsUmfang }) {
  const q = useFinanzierungsVerlauf(umfang);
  const [art, setArt] = useState<Art>("restschuld");
  const [tabelle, setTabelle] = useState(false);
  const [sicht, setSicht] = useState<Sicht>("zahlungsfluss");
  const titel = "Finanzierung im Verlauf";
  if (q.isPending) return <Panel titel={titel}><Laden /></Panel>;
  if (q.isError) return <Panel titel={titel}><FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /></Panel>;
  const d = q.data;
  if (!d.darlehen.length) return <Panel titel={titel}><p className="m-0 px-4 pb-4 text-sm text-muted">Kein Darlehen erfasst.</p></Panel>;
  const anteilig = d.darlehen.filter(x => x.anteil_text);
  return <Panel titel={titel} aktionen={art === "dscr" ? undefined : <Button groesse="klein" variante="leise" aria-pressed={tabelle} onClick={() => setTabelle(!tabelle)}>{tabelle ? "Diagramm" : "Tabelle"}</Button>}>
    <div className="flex flex-wrap items-center justify-between gap-2 px-4 pb-3">
      <Umschalter name="Finanzierungsgrafik" werte={TITEL} wert={art} setzen={setArt} />
      {art === "dscr" ? <Umschalter name="DSCR-Sicht" werte={SICHTEN} wert={sicht} setzen={setSicht} /> : null}
    </div>
    {art === "dscr" ? <Kapitaldienstdeckung daten={d} sicht={sicht} /> : <div className="px-4 pb-4">
      {art === "restschuld" ? tabelle ? <RestschuldTabelle daten={d} /> : <RestschuldGrafik daten={d} />
        : tabelle ? <ZinsbindungTabelle daten={d} /> : <ZinsbindungGrafik daten={d} />}
    </div>}
    {anteilig.length || (art === "dscr" && umfang.ebene !== "objekt") ? <div className="flex flex-col gap-1 px-4 pb-4 text-[12.5px] text-muted">
      {anteilig.map(x => <p key={x.darlehen_id} className="m-0">{x.bezeichnung}: Hier zählen {x.anteil_text}.</p>)}
      {art === "dscr" && umfang.ebene !== "objekt" ? <p className="m-0">Gemeinsame Kosten des Hauses sind nach Wohnfläche enthalten.</p> : null}
    </div> : null}
  </Panel>;
}
