// Ergebnisse je Eigentümer: anteilig nach Eigentum je Einheit, bei Wechsel im Jahr taggenau.
import { useState } from "react";
import { Auswahl, Betrag, FehlerAnzeige, Hinweis, Laden, Panel } from "../design";
import { useEigentuemerAuswertung } from "../api/eigentum";

export function EigentuemerAuswertungBereich() {
  const [jahr, setJahr] = useState(new Date().getFullYear());
  const q = useEigentuemerAuswertung(jahr);
  const jahrwahl = (
    <Auswahl aria-label="Jahr je Eigentümer" value={jahr} onChange={(e) => setJahr(Number(e.target.value))} className="h-8 w-24 text-[13px]">
      {[0, 1, 2, 3].map((d) => <option key={d} value={new Date().getFullYear() - d}>{new Date().getFullYear() - d}</option>)}
    </Auswahl>
  );
  if (!q.data?.eigentuemer.length) {
    return (
      <Panel titel="Je Eigentümer" aktionen={jahrwahl}>
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} />
          : <p className="m-0 px-4 pb-4 text-sm text-muted">Für {jahr} ist kein Eigentum erfasst.</p>}
      </Panel>
    );
  }
  return (
    <Panel
      titel="Je Eigentümer"
      aktionen={jahrwahl}
    >
      <div className="px-4 pb-3">
        <Hinweis art="info" titel="Vereinfachte Jahresverteilung">
          Die Beträge jeder Einheit werden aus der Jahressumme mit dem zeitgewichteten Anteil an dieser Einheit errechnet,
          gemeinsame Beträge des Hauses mit dem Anteil am Objekt.
          Zahlungen zum Zeitpunkt des Eigentümerwechsels, individuelle Kosten und steuerliche Zurechnung
          werden nicht berücksichtigt. Keine Eigentümerabrechnung oder Steuererklärung.
        </Hinweis>
      </div>
      <div className="overflow-x-auto px-4 pb-4">
        <table className="w-full min-w-[640px] border-collapse text-sm" aria-label="Ergebnis je Eigentümer">
          <thead className="text-left text-[12.5px] text-muted">
            <tr><th className="py-1.5 pr-3">Eigentümer</th><th className="py-1.5 pr-3">Objekte (Anteil im Jahr)</th><th className="py-1.5 pr-3 text-right">Einnahmen</th><th className="py-1.5 pr-3 text-right">Ausgaben</th><th className="py-1.5 pr-3 text-right">Cashflow</th><th className="py-1.5 text-right">Steuerl. Modellwert</th></tr>
          </thead>
          <tbody>
            {q.data.eigentuemer.map((e) => (
              <tr key={e.eigentuemer_id} className="border-t border-line-soft align-top">
                <td className="py-1.5 pr-3 font-semibold">{e.name}</td>
                <td className="py-1.5 pr-3 text-[13px] text-muted">{e.objekte.map((o) => o.anteil == null ? `${o.name} (je Einheit)` : `${o.name} ${(o.anteil * 100).toLocaleString("de-DE", { maximumFractionDigits: 1 })} %`).join(", ") || "–"}</td>
                <td className="py-1.5 pr-3 text-right"><Betrag wert={e.einnahmen} /></td>
                <td className="py-1.5 pr-3 text-right"><Betrag wert={e.ausgaben} /></td>
                <td className="py-1.5 pr-3 text-right"><Betrag wert={e.cashflow} className={e.cashflow < 0 ? "text-warn" : ""} /></td>
                <td className="py-1.5 text-right">{e.steuer_ergebnis == null ? <span className="text-muted">Nicht verfügbar</span> : <Betrag wert={e.steuer_ergebnis} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {q.data.hinweise.map((h) => <div key={h} className="mt-2"><Hinweis art="warnung">{h}</Hinweis></div>)}
      </div>
    </Panel>
  );
}
