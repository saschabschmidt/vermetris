// eigener API-Modus. Die lokalen Typen erlauben den Build vor dem Bot-Update
// von schema.d.ts. CSRF und 401-Behandlung entsprechen dem zentralen Client.
import { useQuery } from "@tanstack/react-query";
import { ApiFehler, csrfLesen, fehlertext, sitzungsFetch } from "./client";

export type Zeitraum = { gueltig_ab: string; gueltig_bis: string | null };
export type AfAStatus = "ungeklaert" | "gemeinsam" | "keine";
export type EinheitIn = Zeitraum & { einheit_id: number; selbstgenutzt: boolean; afa_status: AfAStatus };
export type Rolle = "alleineigentuemer" | "miteigentuemer" | "erbe" | "gesellschafter" | "sonstige";
export type Quote = { eigentuemer_id: number; zaehler: number; nenner: number };
export type Beteiligung = Zeitraum & Quote & { rolle: Rolle; beschraenkt_steuerpflichtig: boolean };
export type KreisIn = Zeitraum & {
  name: string; rechtsform: string; rechtsform_freitext: string | null; auswertbar: boolean;
  notiz: string | null; dokument_id: number | null; niessbrauch_ab: string | null;
  niessbrauch_bis: string | null; niessbrauch_notiz: string | null;
  einheiten: EinheitIn[]; beteiligte: Beteiligung[];
};
export type Kreis = KreisIn & { id: number };
export type VerfahrenStatus = "ungeklaert" | "feststellung" | "entbehrlich_bestaetigt" | "einzel";
export type Verfahren = { status: VerfahrenStatus; aktenzeichen: string | null; begruendung: string | null; kg_verlustbeschraenkung_nicht_relevant: boolean };
export type Regel = { art: "beteiligungsquote" | "vereinbart" | "jahrespool"; vereinbart_am: string | null; dokument_id: number | null; begruendung: string | null; bestaetigt: boolean; quoten: Quote[] };
export type Kosten = { immobilie_id: number; grundlage: "flaeche" | "mea" | "manuell"; zaehler: number | null; nenner: number | null; bestaetigt: boolean; begruendung: string | null };
export type JahrIn = { verfahren: Verfahren; regel: Regel; kostenschluessel: Kosten[] };
export type Jahr = { verfahren: Verfahren | null; regel: Regel | null; kostenschluessel: Kosten[] };
type Stamm = { id: number; name: string };
export type Stammdaten = {
  rechtsformen: { wert: string; name: string; unterstuetzt: boolean }[];
  eigentuemer: (Stamm & { typ: string })[];
  einheiten: (Stamm & { immobilie_id: number })[];
  objekte: Stamm[]; belege: Stamm[];
};
export type Vorschlag = { immobilie_id: number; name: string; rechtsform: string; einheiten: number[];
  beteiligte: Quote[]; hinweise: string[]; bestaetigbar: boolean; afa_status_vorschlag?: AfAStatus };
export type AfAVorschlag = { erwerb_id: number; name: string; baujahr: number; wohngebaeude: boolean; satz: string };
type Werte = { einnahmen: string; werbungskosten: string; nicht_abziehbar: string; afa: string; sondereinnahmen: string; sonderwerbungskosten: string; afa_individuell: string; ergaenzung: string; ergebnis: string };
export type Aufstellung = {
  kreis_id: number; jahr: number; methode: string;
  status: "ungeklaert" | "nicht_unterstuetzt" | "unvollstaendig" | "vollstaendig_zur_pruefung";
  hinweise: string[]; verfahren: VerfahrenStatus | null; version: string | null; bestaetigt_am: string | null; bestaetigbar: boolean;
  pruefliste: { quelle: string; quelle_id: number; datum: string; art: string; kategorie: string | null; einheit_id: number | null;
    betrag: string; objektweiter_rest: boolean; zahlung_id?: number | null; restwert?: string; originalquelle?: string; original_teilquelle?: string; original_id?: number; jahreskorrektur_id?: number; korrekturbezug_id?: number; restereignis_id?: number; verteilung_id?: number; zuordnungen: { eigentuemer_id: number | null; betrag: string }[] }[];
  beteiligte: (Werte & { eigentuemer_id: number; name: string; orientierung: string; pool_rundung?: string })[];
  gemeinsam: Werte | null; ergebnis: string | null;
  abschnitte?: { beginn: string; ende: string; quoten: Quote[] }[];
  abschnittspruefung?: { posten: ZurechnungsPosten[]; version: string; bestaetigt: boolean; anzahl_vorschlaege: number };
  jahrespool?: boolean;
  abweichungen: { quelle: string; quelle_id: number; art: string; eigentuemer_id: number | null; bestaetigt: string; aktuell: string; differenz: string }[];
};

export async function q5<T>(pfad: string, methode = "GET", body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (methode !== "GET" && csrfLesen()) headers["X-Vermetris-CSRF"] = csrfLesen();
  let antwort: Response;
  try {
    antwort = await sitzungsFetch("/api/steuer/q5" + pfad, { method: methode, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiFehler(0, fehlertext(0, undefined));
  }
  const daten: unknown = await antwort.json().catch(() => undefined);
  if (!antwort.ok || daten === undefined) throw new ApiFehler(antwort.status, fehlertext(antwort.status, daten));
  return daten as T;
}

export function mitJahr(pfad: string, jahr: number): string {
  return pfad + "?jahr=" + jahr;
}

export function leerVerfahren(status: VerfahrenStatus = "ungeklaert"): Verfahren {
  return { status, aktenzeichen: null, begruendung: null, kg_verlustbeschraenkung_nicht_relevant: false };
}
export function leerRegel(): Regel {
  return { art: "beteiligungsquote", vereinbart_am: null, dokument_id: null, begruendung: null, bestaetigt: false, quoten: [] };
}

export function kreisEingabe(k: Kreis): KreisIn {
  return { name: k.name, rechtsform: k.rechtsform, rechtsform_freitext: k.rechtsform_freitext, auswertbar: k.auswertbar,
    notiz: k.notiz, dokument_id: k.dokument_id, gueltig_ab: k.gueltig_ab, gueltig_bis: k.gueltig_bis,
    niessbrauch_ab: k.niessbrauch_ab, niessbrauch_bis: k.niessbrauch_bis, niessbrauch_notiz: k.niessbrauch_notiz,
    einheiten: k.einheiten.map(u => ({ einheit_id: u.einheit_id, gueltig_ab: u.gueltig_ab, gueltig_bis: u.gueltig_bis, selbstgenutzt: u.selbstgenutzt, afa_status: u.afa_status })),
    beteiligte: k.beteiligte.map(b => ({ eigentuemer_id: b.eigentuemer_id, gueltig_ab: b.gueltig_ab, gueltig_bis: b.gueltig_bis,
      rolle: b.rolle, zaehler: b.zaehler, nenner: b.nenner, beschraenkt_steuerpflichtig: b.beschraenkt_steuerpflichtig })) };
}

export function jahrEingabe(j: Jahr): JahrIn {
  const v = j.verfahren;
  const r = j.regel;
  return {
    verfahren: v ? { status: v.status, aktenzeichen: v.aktenzeichen, begruendung: v.begruendung, kg_verlustbeschraenkung_nicht_relevant: v.kg_verlustbeschraenkung_nicht_relevant } : leerVerfahren(),
    regel: r ? { art: r.art, vereinbart_am: r.vereinbart_am, dokument_id: r.dokument_id, begruendung: r.begruendung, bestaetigt: r.bestaetigt,
      quoten: r.quoten.map(q => ({ eigentuemer_id: q.eigentuemer_id, zaehler: q.zaehler, nenner: q.nenner })) } : leerRegel(),
    kostenschluessel: j.kostenschluessel.map(s => ({ immobilie_id: s.immobilie_id, grundlage: s.grundlage, zaehler: s.zaehler,
      nenner: s.nenner, bestaetigt: s.bestaetigt, begruendung: s.begruendung })),
  };
}

export type Belegt = { begruendung: string; dokument_id: number; bestaetigt: boolean; aktiv: boolean };
export type SonderpostenIn = Belegt & { kreis_id: number; eigentuemer_id: number; jahr: number; datum: string;
  betrag: string; rolle: "sonderwerbungskosten" | "sondereinnahme"; kategorie: string; keine_dublette: boolean };
export type SonderzuordnungIn = Belegt & { kreis_id: number; eigentuemer_id: number; jahr: number;
  ausgabe_position_id: number | null; zahlung_id: number | null; betrag: string; rolle: "sonderwerbungskosten" | "sondereinnahme" | "nicht_abziehbar" };
export type TrancheIn = Belegt & { kreis_id: number; eigentuemer_id: number; einheit_id: number;
  erwerb_id: number | null; art: "entgeltlich" | "fortgefuehrt"; gruppe: string | null; basis: string; satz: string;
  beginn: string; ende: string | null; bisherige_afa: string | null; ergaenzung: boolean };
export type VerteilungIn = { ausgabe_position_id: number; jahre: number; erstes_jahr: number; wohnzwecke_bestaetigt: boolean;
  begruendung: string; dokument_id: number | null; bestaetigt: boolean; aktiv: boolean };
export type Sonderposten = SonderpostenIn & { id: number };
export type Sonderzuordnung = Omit<SonderzuordnungIn,"ausgabe_position_id"|"zahlung_id"> & { id: number;
  ausgabe_position_id: number | null; zahlung_id: number | null; quellart: string; quell_id: number; quelle_snapshot: string };
export type Tranche = TrancheIn & { id: number };
export type Verteilung = Omit<VerteilungIn,"ausgabe_position_id"> & { id: number; ausgabe_position_id: number | null; quell_id: number;
  immobilie_id: number; einheit_id: number | null; quelle_snapshot: string; kreis_snapshot: string };
export type TrancheVorschlag = Pick<TrancheIn,"einheit_id"|"eigentuemer_id"|"erwerb_id"|"art"|"basis"|"satz"|"beginn"|"bisherige_afa"|"bestaetigt">;

export type Quellart = "zahlung" | "ausgabe_position" | "sonderposten";
export type Quelle = { quellart: Quellart; quell_id: number; datum: string; zahlungsjahr: number; steuerjahr: number; betrag: string; kategorie: string; label: string;
  vorschlag: { faellig_am: string; zieljahr: number; bestaetigt: false } | null };
type KorrekturBasis = { zahlung_id: number | null; ausgabe_position_id: number | null; begruendung: string; bestaetigt: boolean; aktiv: boolean };
export type JahreskorrekturIn = KorrekturBasis & { zahlungsjahr: number; zieljahr: number; faellig_am: string; regelmaessig_bestaetigt: boolean; dokument_id: number | null };
export type BezugIn = KorrekturBasis & { kreis_id: number; jahr: number; sonderposten_id: number | null;
  original_abschluss_id: number | null; original_quelle: Quellart | null; original_quelle_id: number | null; verteilung: "spiegeln" | "aktuell" };
export type Jahreskorrektur = JahreskorrekturIn & { id: number; quellart: Quellart; quell_id: number; quelle_snapshot: string };
export type Korrekturbezug = BezugIn & { id: number; quellart: Quellart; quell_id: number; quelle_snapshot: string };
export type Abschluss = { id: number; jahr: number; kreis_id: number; version: string; bestaetigt_am: string; ersetzt_am: string | null;
  daten: Pick<Aufstellung, "pruefliste"|"gemeinsam"|"beteiligte"|"hinweise"|"ergebnis"|"methode"|"status"|"verfahren"> };

export function useQ5Abschluesse(kreisId: number, enabled = true) {
  return useQuery({ queryKey: ["q5", "abschluesse", kreisId], queryFn: () => q5<Abschluss[]>("/jahresabschluesse?kreis_id=" + kreisId), enabled });
}

export type ZurechnungsPosten = { quellart: string; quell_id: number; datum: string; betrag: string; kategorie: string | null; einheit_id: number | null;
  leistung_von: string | null; leistung_bis: string | null; abschnitt_vorschlag: string | null; zurechnung_id: number | null };
export type Postenzurechnung = { id: number; quellart: string; quell_id: number; art: "abschnitt" | "person" | "offen"; eigentuemer_id: number | null; abschnitt_beginn: string | null;
  begruendung: string; dokument_id: number | null; aktiv: boolean; bestaetigt: boolean };
export type AfAAbgang = { id: number; tranche_id: number; ende: string; wahl: "einschliesslich" | "ausschliesslich"; begruendung: string; dokument_id: number | null; bestaetigt: boolean; aktiv: boolean };
export type Erhaltungsereignis = { id: number; verteilung_id: number; datum: string; art: string; erbfall_wahl: "bfh" | "fortfuehrung" | null;
  nachfolger_kreis_id: number | null; begruendung: string; dokument_id: number | null; bestaetigt: boolean; aktiv: boolean };
