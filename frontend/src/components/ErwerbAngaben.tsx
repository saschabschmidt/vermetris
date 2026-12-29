// Angaben zu einem Erwerb, die auf der Objektseite und auf der Seite des Erwerbs gleich aussehen.
import { Link } from "react-router-dom";
import { Datum } from "../design";
import type { Erwerb } from "../api/stammdaten";

export function HaltefristText({ erwerb }: { erwerb: Erwerb }) {
  const h = erwerb.haltefrist;
  const rest = h.restmonate ?? 0;
  return (
    <span title={h.hinweise.join(" ")}>
      {!h.frist_endet_am || h.status === "unbekannt"
        ? `unbekannt – ${h.hinweise[0] ?? ""}`
        : <>bis <Datum iso={h.frist_endet_am} /> – {h.status === "abgelaufen" ? "abgelaufen" : `läuft noch ${rest} ${rest === 1 ? "Monat" : "Monate"}`}</>}
    </span>
  );
}

export function OffenePunkte({ erwerb, offen = false }: { erwerb: Erwerb; offen?: boolean }) {
  const punkte = erwerb.offene_punkte ?? [];
  if (!punkte.length) return <span className="w-full text-ok">vollständig</span>;
  return (
    <details className="w-full" open={offen}>
      <summary className="cursor-pointer text-warn">{punkte.length === 1 ? "1 offener Punkt" : `${punkte.length} offene Punkte`}</summary>
      <ul className="mb-0 mt-1 list-disc pl-5">
        {punkte.map((p) => (
          <li key={p.schluessel}><Link to={`/erwerbe/${erwerb.id}/assistent?schritt=${p.schritt}`} className="text-accent-text underline">{p.text}</Link></li>
        ))}
      </ul>
    </details>
  );
}
