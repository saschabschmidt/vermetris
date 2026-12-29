// Wirtschaftliche Abrechnung je Eigentümer nach Leistungszeitraum:
// Mieten nach Leistungsmonat, Kosten mit Einheitsbezug an die Eigentümer der Einheit, sonst nach MEA.
import { useState } from "react";
import { Auswahl, Betrag, FehlerAnzeige, Hinweis, Laden, Panel } from "../design";
import { useEigentuemerAbrechnung } from "../api/eigentum";

export function EigentuemerAbrechnungBereich() {
  const [jahr, setJahr] = useState(new Date().getFullYear());
  const q = useEigentuemerAbrechnung(jahr);
  const jahrwahl = (
    <Auswahl aria-label="Jahr der Abrechnung" value={jahr} onChange={(e) => setJahr(Number(e.target.value))} className="h-8 w-24 text-[13px]">
      {[0, 1, 2, 3].map((d) => <option key={d} value={new Date().getFullYear() - d}>{new Date().getFullYear() - d}</option>)}
    </Auswahl>
  );
  if (!q.data?.eigentuemer.length) {
    return (
      <Panel titel="Abrechnung je Eigentümer (Leistungszeitraum)" aktionen={jahrwahl}>
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} />
          : <p className="m-0 px-4 pb-4 text-sm text-muted">Für {jahr} ist kein Eigentum erfasst.</p>}
      </Panel>
    );
  }
  const [erster, ...weitere] = q.data.hinweise;
  return (
    <Panel
      titel="Abrechnung je Eigentümer (Leistungszeitraum)"
      aktionen={jahrwahl}
    >
      <div className="px-4 pb-3"><Hinweis art="info" titel="Wirtschaftliche Abrechnung">{erster}</Hinweis></div>
      <div className="overflow-x-auto px-4 pb-4">
        <table className="w-full min-w-[640px] border-collapse text-sm" aria-label="Abrechnung je Eigentümer">
          <thead className="text-left text-[12.5px] text-muted">
            <tr><th className="py-1.5 pr-3">Eigentümer</th><th className="py-1.5 pr-3">Objekte</th><th className="py-1.5 pr-3 text-right">Miete</th><th className="py-1.5 pr-3 text-right">Umlagen</th><th className="py-1.5 pr-3 text-right">Kosten</th><th className="py-1.5 text-right">Ergebnis</th></tr>
          </thead>
          <tbody>
            {q.data.eigentuemer.map((e) => (
              <tr key={e.eigentuemer_id} className="border-t border-line-soft align-top">
                <td className="py-1.5 pr-3 font-semibold">{e.name}</td>
                <td className="py-1.5 pr-3 text-[13px] text-muted">{e.objekte.map((o) => o.name).join(", ") || "–"}</td>
                <td className="py-1.5 pr-3 text-right"><Betrag wert={e.miete} /></td>
                <td className="py-1.5 pr-3 text-right"><Betrag wert={e.umlagen} /></td>
                <td className="py-1.5 pr-3 text-right"><Betrag wert={e.ausgaben} /></td>
                <td className="py-1.5 text-right"><Betrag wert={e.ergebnis} className={e.ergebnis < 0 ? "text-warn" : ""} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {weitere.map((h) => <div key={h} className="mt-2"><Hinweis art="warnung">{h}</Hinweis></div>)}
      </div>
    </Panel>
  );
}
