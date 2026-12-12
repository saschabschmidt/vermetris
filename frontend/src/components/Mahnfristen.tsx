import type { Schemas } from "../api/client";
import { Datum, Hinweis } from "../design";

type Fristen = Schemas["Mahnfristen"];

export function MahnfristWarnung({ fristen }: { fristen: Fristen }) {
  if (!fristen.warnstufe) return null;
  return <Hinweis art="warnung">
    {fristen.warnstufe === "abgelaufen" ? "Sechsmonatsfrist abgelaufen" : "Sechsmonatsfrist endet in höchstens 28 Tagen"}
    {" · "}<Datum iso={fristen.wirkungsverlust_am} />
  </Hinweis>;
}

export function Mahnfristen({ fristen }: { fristen?: Fristen | null }) {
  if (!fristen) return null;
  return <div className="grid gap-1">
    {fristen.widerspruch_bis && <span>Widerspruchsfrist endet am <Datum iso={fristen.widerspruch_bis} /></span>}
    {fristen.vollstreckungsbescheid_ab && <span>Vollstreckungsbescheid beantragbar ab <Datum iso={fristen.vollstreckungsbescheid_ab} /></span>}
    {fristen.wirkungsverlust_am && <span>Mahnbescheid verliert Wirkung am <Datum iso={fristen.wirkungsverlust_am} />
      {fristen.wirkungsverlust_verschoben && <> (verschobenes Fristende am <Datum iso={fristen.wirkungsverlust_verschoben} />)</>}
    </span>}
    {fristen.einspruch_bis && <span>Einspruchsfrist endet am <Datum iso={fristen.einspruch_bis} /> – vollstrecken ist schon vorher möglich</span>}
    {fristen.hinweise?.map(h => <span key={h} className="text-muted">{h}</span>)}
    <MahnfristWarnung fristen={fristen} />
    <span className="text-xs text-muted">Fristen ohne Gewähr; maßgeblich sind die Angaben des Gerichts.</span>
  </div>;
}
