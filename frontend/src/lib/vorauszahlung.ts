// Vorschlag für die neue Nebenkostenvorauszahlung.
// § 560 Abs. 4 BGB: Grundlage ist das Ergebnis der letzten Abrechnung; konkret zu erwartende Änderungen,
// etwa laut neuem Wirtschaftsplan, dürfen berücksichtigt werden, ein pauschaler Zuschlag nicht.
// Beide Teile werden deshalb getrennt ausgewiesen. Gerundet wird auf volle Euro.
import type { BerechnungIn, BerechnungsErgebnis, BetriebskostenAbrechnung } from "../api/betriebskosten";
import type { Kondition, Mietvertrag } from "../api/stammdaten";
import type { Wirtschaftsplan } from "../api/weg";

export type VorauszahlungsVorschlag = {
  ergebnisMonat: number;
  aenderungMonat: number;
  vorschlag: number;
  planAb: string | null;
  kategorien: string[];
  grund: string;
  /** Tage der Mietzeit, wenn die Abrechnung deutlich weniger als ein Jahr umfasst, sonst null. */
  kurzeMietzeit: number | null;
};

const tag = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / 86400000;
const euro = (x: number) => x.toFixed(2).replace(".", ",");
const datum = (iso: string) => iso.split("-").reverse().join(".");
const schaltjahr = (jahr: number) => (jahr % 4 === 0 && jahr % 100 !== 0) || jahr % 400 === 0;
const jahrestageAb = (von: string) => schaltjahr(Number(von.slice(0, 4))) ? 366 : 365;
const kurz = (tage: number) => tage < 335 ? tage : null;

function monatserster(iso: string, monate: number): string {
  const nummer = Number(iso.slice(0, 4)) * 12 + Number(iso.slice(5, 7)) - 1 + monate;
  return `${Math.floor(nummer / 12)}-${String(nummer % 12 + 1).padStart(2, "0")}-01`;
}

export type VorauszahlungsRahmen = {
  /** Grund, warum keine Anpassung vorgeschlagen wird. */
  entfaellt: string | null;
  ab: string;
  bisher: number | null;
  hinweis: string | null;
};

/**
 * Beginn und bisheriger Betrag für eine neue Vorauszahlung, die heute erklärt wird.
 * § 560 Abs. 4 BGB nennt keine Frist. Vorgeschlagen wird der übernächste Monatserste (wie bei der
 * Pauschale nach Abs. 2), damit die Erklärung sicher vor dem Beginn zugeht.
 */
export function vorauszahlungsRahmen(
  vertrag: Mietvertrag, konditionen: Kondition[], abrechnungen: BetriebskostenAbrechnung[],
  abrechnung: { id?: number; bis: string }, heute: string,
): VorauszahlungsRahmen {
  // Zum selben Tag kann keine zweite Kondition beginnen: dann einen Monat später
  let ab = monatserster(heute, 2);
  while (konditionen.some((k) => k.gueltig_ab === ab)) ab = monatserster(ab, 1);
  const gueltig = konditionen.find((k) => k.gueltig_ab <= ab && (!k.gueltig_bis || k.gueltig_bis >= ab));
  const spaeter = konditionen.filter((k) => k.gueltig_ab > ab && k.nk_vorauszahlung != null)
    .sort((a, b) => a.gueltig_ab.localeCompare(b.gueltig_ab))[0];
  const ende = [vertrag.enddatum, vertrag.kuendigung_zum].filter((d): d is string => !!d).sort()[0];
  const neuere = abrechnungen.find((a) => a.id !== abrechnung.id && a.bis > abrechnung.bis);
  let entfaellt: string | null = null;
  if (ende && ende < ab) entfaellt = `Kein Vorschlag für eine neue Vorauszahlung: Der Mietvertrag endet am ${datum(ende)}.`;
  else if (neuere) entfaellt = `Kein Vorschlag für eine neue Vorauszahlung: Grundlage ist die letzte Abrechnung, hier die bis ${datum(neuere.bis)}.`;
  else if (!gueltig) entfaellt = `Kein Vorschlag für eine neue Vorauszahlung: Zum ${datum(ab)} ist keine Mietkondition erfasst.`;
  return {
    entfaellt, ab, bisher: gueltig?.nk_vorauszahlung ?? null,
    hinweis: spaeter ? `Ab ${datum(spaeter.gueltig_ab)} ist schon eine weitere Mietkondition mit ${euro(spaeter.nk_vorauszahlung!)} € Vorauszahlung erfasst. Die neue Vorauszahlung gilt nur bis dahin; passe die spätere Kondition selbst an.` : null,
  };
}

/** Vorschlag aus den Summen einer vorhandenen Abrechnung: ohne Kostenzeilen, also ohne Wirtschaftsplan und Gradtagszahlen. */
export function vorauszahlungAusSumme(kosten: number, abrechnungVon: string, nutzungVon: string, nutzungBis: string): VorauszahlungsVorschlag | null {
  const tage = tag(nutzungBis) - tag(nutzungVon) + 1;
  if (!(tage > 0) || !(kosten > 0)) return null;
  const ergebnisMonat = kosten / tage * jahrestageAb(abrechnungVon) / 12;
  return {
    ergebnisMonat, aenderungMonat: 0, vorschlag: Math.round(ergebnisMonat), planAb: null, kategorien: [],
    grund: `Ergebnis der Abrechnung ${euro(ergebnisMonat)} € je Monat; auf volle Euro gerundet.`, kurzeMietzeit: kurz(tage),
  };
}

export function vorauszahlungVorschlagen(
  eingabe: BerechnungIn, ergebnis: BerechnungsErgebnis, plaene: Wirtschaftsplan[], name: (kategorie: string) => string,
): VorauszahlungsVorschlag | null {
  const tage = tag(ergebnis.nutzung_bis) - tag(ergebnis.nutzung_von) + 1;
  if (!(tage > 0)) return null;
  // Teil A: Kosten des Mieters laut Abrechnung, tagesgenau auf einen Monat des Abrechnungsjahres umgerechnet
  const jahrestage = jahrestageAb(eingabe.von);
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
  // Nicht umgerechnete Heizkosten einer kurzen Mietzeit hängen an der Jahreszeit
  const heizungNachTagen = ergebnis.positionen.some((p, i) => !p.umrechnung && eingabe.positionen[i]?.quelle === "messdienst");
  return {
    ergebnisMonat, aenderungMonat, vorschlag, planAb, kategorien: [...kategorien], grund,
    kurzeMietzeit: heizungNachTagen ? kurz(tage) : null,
  };
}
