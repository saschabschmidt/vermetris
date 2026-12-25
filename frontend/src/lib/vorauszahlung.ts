// Vorschlag für die neue Nebenkostenvorauszahlung.
// § 560 Abs. 4 BGB: Grundlage ist das Ergebnis der letzten Abrechnung; konkret zu erwartende Änderungen,
// etwa laut neuem Wirtschaftsplan, dürfen berücksichtigt werden, ein pauschaler Zuschlag nicht.
// Beide Teile werden deshalb getrennt ausgewiesen. Gerundet wird auf volle Euro.
import type { BerechnungIn, BerechnungsErgebnis } from "../api/betriebskosten";
import type { Wirtschaftsplan } from "../api/weg";

export type VorauszahlungsVorschlag = {
  ergebnisMonat: number;
  aenderungMonat: number;
  vorschlag: number;
  planAb: string | null;
  kategorien: string[];
  grund: string;
};

const tag = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / 86400000;
const euro = (x: number) => x.toFixed(2).replace(".", ",");
const datum = (iso: string) => iso.split("-").reverse().join(".");

export function vorauszahlungVorschlagen(
  eingabe: BerechnungIn, ergebnis: BerechnungsErgebnis, plaene: Wirtschaftsplan[], name: (kategorie: string) => string,
): VorauszahlungsVorschlag | null {
  const tage = tag(ergebnis.nutzung_bis) - tag(ergebnis.nutzung_von) + 1;
  if (!(tage > 0)) return null;
  // Teil A: Kosten des Mieters laut Abrechnung, tagesgenau auf einen Monat des Abrechnungsjahres umgerechnet
  const jahr = Number(eingabe.von.slice(0, 4));
  const jahrestage = (jahr % 4 === 0 && jahr % 100 !== 0) || jahr % 400 === 0 ? 366 : 365;
  // Umgerechnete Heizkosten über Gradtagszahlen (1000 Promille je Jahr) hochrechnen, sonst verzerrt die Jahreszeit der Mietzeit
  let kostenNachTagen = Number(ergebnis.kosten);
  let heizungJahr = 0;
  for (const { umrechnung: u } of ergebnis.positionen) {
    if (!u || !(Number(u.gradtage) > 0)) continue;
    kostenNachTagen -= Number(u.heizung_anteil);
    heizungJahr += Number(u.heizung_anteil) / Number(u.gradtage) * 1000;
  }
  const ergebnisMonat = (kostenNachTagen / tage * jahrestage + heizungJahr) / 12;

  // Teil B: Änderung laut neuestem Wirtschaftsplan je Einheit, nur für Kostenarten, die als WEG-Zeile abgerechnet wurden
  let aenderungJahr = 0;
  const planDaten: string[] = [];
  const kategorien = new Set<string>();
  for (const einheitId of new Set(eingabe.positionen.map((p) => p.einheit_id))) {
    const plan = plaene.filter((p) => p.einheit_id === einheitId && !p.ersetzt && p.gueltig_ab > eingabe.von)
      .sort((a, b) => b.gueltig_ab.localeCompare(a.gueltig_ab))[0];
    if (!plan) continue;
    const ist = new Map<string, number>();
    eingabe.positionen.forEach((p, i) => {
      const zeile = ergebnis.positionen[i];
      if (zeile && p.einheit_id === einheitId && p.quelle === "weg" && p.umlagefaehig) {
        ist.set(p.kategorie, (ist.get(p.kategorie) ?? 0) + Number(zeile.einheitsanteil));
      }
    });
    const geplant = new Map<string, number>();
    for (const p of plan.positionen) {
      if (p.umlagefaehig) geplant.set(p.kategorie, (geplant.get(p.kategorie) ?? 0) + Number(p.jahresbetrag));
    }
    for (const [k, betrag] of geplant) {
      const bisher = ist.get(k);
      if (bisher === undefined) continue;
      const diff = betrag - bisher;
      if (Math.abs(diff) >= 0.005) {
        aenderungJahr += diff;
        kategorien.add(name(k));
      }
    }
    planDaten.push(plan.gueltig_ab);
  }
  const planAb = planDaten.sort().at(-1) ?? null;
  const aenderungMonat = aenderungJahr / 12;
  const vorschlag = Math.max(0, Math.round(ergebnisMonat + aenderungMonat));
  const teile = [`Ergebnis der Abrechnung ${euro(ergebnisMonat)} € je Monat`];
  if (planAb && kategorien.size) {
    const liste = [...kategorien].join(", ");
    teile.push(`erwartete Änderung laut Wirtschaftsplan ab ${datum(planAb)} ${aenderungMonat >= 0 ? "+" : "−"}${euro(Math.abs(aenderungMonat))} € je Monat`
      + ` (${liste.length > 200 ? `${liste.slice(0, 197)}…` : liste})`);
  }
  const grund = `${teile.join("; ")}; auf volle Euro gerundet.`;
  return { ergebnisMonat, aenderungMonat, vorschlag, planAb, kategorien: [...kategorien], grund };
}
