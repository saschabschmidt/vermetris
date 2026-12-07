import type { Aufstellung, Quelle } from "../api/q5";

export const schritte = [
  "Kreis & Beteiligte", "Verfahren & Verteilung", "Prüfliste",
  "AfA & Sonderposten", "Abweichungen", "Jahr bestätigen", "Export",
] as const;

type Posten = Aufstellung["pruefliste"][number];
export type Pruefaktion = {
  ziel: string; text: string; grund: string;
  quelle?: { art: "zahlung" | "ausgabe_position" | "sonderposten"; id: number };
};
export const offen = (p: Posten) => p.zuordnungen.some(z => z.eigentuemer_id === null);

export function pruefaktion(p: Posten, a: Aufstellung, quellen: Quelle[]): Pruefaktion {
  // Ausschließlich vorhandene Prüfdaten verwenden. Jahresweite Hinweise sind
  // keine eindeutige Diagnose für eine bestimmte Quelle.
  if (p.objektweiter_rest) return {
    ziel: "q5-schritt-2", text: "Kostenschlüssel prüfen",
    grund: "Objektweiter Rest: kein vollständiger bestätigter Kostenschlüssel oder nicht vermieteter Anteil.",
  };
  const kandidat = a.abschnittspruefung?.posten.find(z =>
    z.quellart === (p.original_teilquelle ?? p.quelle) && z.quell_id === p.quelle_id);
  if (kandidat) {
    const sammel = !!kandidat.abschnitt_vorschlag && !kandidat.zurechnung_id && !a.abschnittspruefung?.bestaetigt;
    return {
      ziel: sammel ? "q5-abschnitt" : "q5-posten-" + kandidat.quellart + "-" + kandidat.quell_id,
      text: sammel ? "Abschnitte bestätigen" : "Einzeln zuordnen",
      grund: sammel ? "Abschnittsvorschlag noch nicht gemeinsam bestätigt."
        : kandidat.zurechnung_id ? "Einzelpostenzurechnung noch offen oder erneut zu prüfen."
        : !kandidat.leistung_von || !kandidat.leistung_bis ? "Leistungszeitraum fehlt: einzeln zuordnen."
        : "Zahlung und Leistung nicht eindeutig im selben Abschnitt; einzeln zuordnen.",
    };
  }
  const art = p.originalquelle ?? (p.zahlung_id ? "zahlung" : p.quelle);
  const id = p.original_id ?? p.zahlung_id ?? p.quelle_id;
  const quelle = art === "zahlung" || art === "ausgabe_position" || art === "sonderposten" ? { art, id } as Pruefaktion["quelle"] : undefined;
  if (quelle && Number(p.betrag) < 0) return {
    ziel: "q5-korrektur", text: "Korrektur prüfen", quelle,
    grund: "Negativer Posten mit unbestimmter Zuordnung: Originalbezug und Korrektur prüfen.",
  };
  const q = quellen.find(x => x.quellart === art && x.quell_id === id);
  if (quelle && q && q.vorschlag && q.steuerjahr === q.zahlungsjahr && p.quelle !== "jahreskorrektur_11") return {
    ziel: "q5-jahreskorrektur", text: "§ 11 prüfen", quelle,
    grund: "Unbestimmte Zuordnung; ein unbestätigter Vorschlag zum wirtschaftlichen Zieljahr liegt vor.",
  };
  if (p.quelle === "verteilung_82b") return {
    ziel: "q5-restereignis", text: "§ 82b prüfen",
    grund: "Der Erhaltungsaufwand ist nicht vollständig zugeordnet; Verteilung und Restereignis prüfen.",
  };
  if (["afa", "afa_individuell", "ergaenzung"].includes(p.art)) return {
    ziel: "q5-schritt-4", text: "AfA prüfen", grund: "AfA-Betrag nicht vollständig zugeordnet.",
  };
  // Keine künstliche Zuordnung zu Sonderkosten oder § 82b bei bloß
  // unvollständiger Quote. Die fachlichen Hinweise stehen unmittelbar darüber.
  return {
    ziel: "q5-schritt-2", text: "Zuordnung und Regeln prüfen",
    grund: "Mindestens ein Einzelposten ist nicht vollständig zugeordnet. Kreis, Verteilregel und die Hinweise des Kreisjahres prüfen.",
  };
}

// Kreisweite Hinweise können auch dann sperren, wenn es noch keine Prüflistenzeile gibt.
export function hinweisziel(h: string): { ziel: string; text: string } | undefined {
  if (/Jahreswechsel|§ 11-Jahreskorrektur/.test(h)) return { ziel: "q5-jahreskorrektur", text: "Jahreskorrekturen prüfen" };
  if (/Restabzug|Rechtsnachfolge|§ 82b-Ereignis/.test(h)) return { ziel: "q5-restereignis", text: "Restereignis prüfen" };
  if (/§ 82b|Erhaltungsverteilung/.test(h)) return { ziel: "q5-erhaltung", text: "Verteilung prüfen" };
  if (/Abgangsmonat|AfA|Sonderposten|Sonderzuordnung/.test(h)) return { ziel: "q5-schritt-4", text: "AfA und Sonderposten prüfen" };
  if (/Abschnittsvorschläge|Einzelpostenzurechnung|Postenzurechnung/.test(h)) return { ziel: "q5-abschnitt", text: "Postenzurechnung prüfen" };
  if (/Korrekturbezug|Korrektur für ausgeschiedenen/.test(h)) return { ziel: "q5-korrektur", text: "Korrektur prüfen" };
  if (/Verteilregel|Objektkosten|Feststellungsverfahren|Jahrespool erforderlich/.test(h)) return { ziel: "q5-schritt-2", text: "Jahresregeln prüfen" };
  return undefined;
}

export function fokusQ5(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  for (let parent = el.parentElement; parent; parent = parent.parentElement) {
    if (parent instanceof HTMLDetailsElement) parent.open = true;
  }
  if (el instanceof HTMLDetailsElement) el.open = true;
  if (id === "q5-schritt-2") {
    const regeln = el.querySelector("details");
    if (regeln) regeln.open = true;
  }
  const fokus = el instanceof HTMLDetailsElement ? el.querySelector("summary") ?? el : el;
  fokus.focus({ preventScroll: true });
  el.scrollIntoView({ block: "start", behavior: "auto" });
}
