import { Fragment, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useAusgaben, useKategorien } from "../api/ausgaben";
import { saldoText, useBetriebskosten, useBetriebskostenAendern, useBetriebskostenEntwurf, useBetriebskostenVorauszahlungsvorschlag, useBetriebskostenVorschau } from "../api/betriebskosten";
import type { BerechnungIn, BerechnungsEntwurf, BerechnungsErgebnis, BetriebskostenAbrechnung, KostenzeileIn } from "../api/betriebskosten";
import { dateiUrl, useDokumente, useDokumenteAnZielen } from "../api/dokumente";
import { useGrundsteuerbescheide } from "../api/grundsteuer";
import { einheitName, useKonditionen } from "../api/stammdaten";
import { HEIZUNG, useWegAbrechnungen, useWirtschaftsplaene, zahlText } from "../api/weg";
import { fehlendeGrundsteuer, grundsteuerLautBescheid, vorauszahlungVorschlagen, vorauszahlungsRahmen, weitereAlsAenderung } from "../lib/vorauszahlung";
import type { WeitereKosten } from "../lib/vorauszahlung";
import type { Einheit, Mietvertrag } from "../api/stammdaten";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import BelegAuswahl from "./BelegAuswahl";
import VorauszahlungVorschlag, { DirekteKosten } from "./VorauszahlungVorschlag";

const tkArten = new Set(["kabel_grundgebuehren", "tk_betriebsstrom", "glasfaser_bereitstellung"]);
const inEuro = (wert: string | number | null | undefined) => betragAlsText(wert == null ? null : Number(wert));

export function BerechnungErgebnis({ ergebnis }: { ergebnis: BerechnungsErgebnis }) {
  return <div className="flex flex-col gap-3">
    <p className="m-0 text-sm">Nutzung <Datum iso={ergebnis.nutzung_von} /> bis <Datum iso={ergebnis.nutzung_bis} /></p>
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">
        <thead><tr className="border-b border-line">
          <th className="p-2">Kostenposition</th><th className="p-2">Gesamtkosten und Schlüssel</th>
          <th className="p-2">Anteil Einheit</th><th className="p-2">Anteil Mieter</th>
        </tr></thead>
        <tbody>{ergebnis.positionen.map((p, index) => <tr key={index} className="border-b border-line-soft align-top">
          <td className="p-2">
            <strong>{p.bezeichnung}</strong><br />{p.einheit} · <a className="underline" href={dateiUrl(p.beleg_id)} target="_blank" rel="noreferrer">{p.belegname}</a> · {p.belegzeile}
          </td>
          <td className="p-2"><Betrag wert={Number(p.gesamt)} waehrung /><br />{p.schluessel}
            <br /><Datum iso={p.zeitraum_von} /> bis <Datum iso={p.zeitraum_bis} />
            {p.umrechnung && <><br />Umrechnung auf die Mietzeit:{Number(p.umrechnung.heizung) > 0 && <> Heizung <Betrag wert={Number(p.umrechnung.heizung)} waehrung /> × {zahlText(p.umrechnung.gradtage)}/{zahlText(p.umrechnung.gradtage_gesamt)} Promille Gradtagszahlen = <Betrag wert={Number(p.umrechnung.heizung_anteil)} waehrung /></>}
              {Number(p.umrechnung.warmwasser) > 0 && <><br />Warmwasser <Betrag wert={Number(p.umrechnung.warmwasser)} waehrung /> × {p.umrechnung.tage}/{p.umrechnung.gesamttage} Tage = <Betrag wert={Number(p.umrechnung.warmwasser_anteil)} waehrung /></>}</>}
            {p.heizkosten && <>
              {Number(p.heizkosten.kaltwasser) > 0 && <><br />Kaltwasser <Betrag wert={Number(p.heizkosten.kaltwasser)} waehrung />
                {p.umrechnung && <> × {p.umrechnung.tage}/{p.umrechnung.gesamttage} Tage = <Betrag wert={Number(p.heizkosten.kaltwasser_anteil)} waehrung /></>}</>}
              {Number(p.heizkosten.nicht_umlagefaehig) > 0 && <><br />Trägt der Vermieter: {p.heizkosten.nicht_umlagefaehig_grund} <Betrag wert={Number(p.heizkosten.nicht_umlagefaehig)} waehrung /></>}
              {Number(p.heizkosten.co2_vermieter) > 0 && <><br />CO₂-Anteil des Vermieters <Betrag wert={Number(p.heizkosten.co2_vermieter)} waehrung />
                {p.heizkosten.co2_abgezogen ? " (im Gesamtbetrag schon abgezogen)" : " (hier abgezogen)"}</>}
            </>}
            {Number(p.abgedeckt) > 0 && <><br />WEG-Abdeckung <Betrag wert={Number(p.abgedeckt)} waehrung /></>}
          </td>
          <td className="p-2">{p.umlagefaehig && <Betrag wert={Number(p.einheitsanteil)} waehrung />}</td>
          <td className="p-2">{p.umlagefaehig
            ? <><Betrag wert={Number(p.mieteranteil)} waehrung />{!p.umrechnung && <><br />{p.tage}/{p.gesamttage} Tage</>}</>
            : "Ausgeschlossen"}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <dl className="m-0 grid grid-cols-[1fr_auto] gap-1 text-sm">
      <dt>Kostenanteil</dt><dd className="m-0"><Betrag wert={Number(ergebnis.kosten)} waehrung /></dd>
      <dt>Vorauszahlungssoll im Mietkonto</dt><dd className="m-0"><Betrag wert={Number(ergebnis.voraus_soll)} waehrung /></dd>
      <dt>Zugeordnete Vorauszahlungen im Mietkonto</dt><dd className="m-0"><Betrag wert={Number(ergebnis.voraus_ist)} waehrung /></dd>
      <dt>Angerechnete Vorauszahlungen</dt><dd className="m-0"><Betrag wert={Number(ergebnis.anrechnung)} waehrung /></dd>
      <dt className="font-semibold">{saldoText(Number(ergebnis.saldo))}</dt>
      <dd className="m-0 font-semibold"><Betrag wert={Math.abs(Number(ergebnis.saldo))} waehrung /></dd>
    </dl>
    {ergebnis.zahlungszuordnungen.length > 0 && <details className="text-sm">
      <summary>Angerechnete Zuordnungen aus dem Mietkonto</summary>
      <ul>{ergebnis.zahlungszuordnungen.map((z) => <li key={z.zuordnung_id}>
        <Datum iso={z.zahlungsdatum} /> · <Betrag wert={Number(z.betrag)} waehrung />
      </li>)}</ul>
    </details>}
  </div>;
}

// Kostenzeilen als Tabelle (eine Zeile je Position, seltene Angaben unter „Details“),
// Vorbelegung aus dem Entwurf (Zeitraum, Mietzeit, Anschriften, Zeilen der Vorjahresabrechnung).
type Tk = { errichtet_am: string; erhebung_von: string; erhebung_bis: string; betrag_jahr: string; betrag_gesamt: string; anbieterwahl: boolean; modernisierung: boolean };
type Zeile = {
  id: number; quelle: KostenzeileIn["quelle"]; kategorie: string; beleg: number | null; belegzeile: string; bezeichnung: string;
  gesamt: string; umlagefaehig: boolean; einheit?: number; von: string; bis: string; schluessel: string; zaehler: string; nenner: string;
  ausgabePosition: string; grundsteuer: number | null; abdeckung: number | null; abdeckungBetrag: string; fachvermerk: string; tk: Tk; details: boolean;
  warmwasser: string; umrechnungsgrund: string; verbrauchGeschaetzt: boolean;
  kaltwasser: string; nichtUmlage: string; nichtUmlageGrund: string; co2: string; co2Stand: "" | "enthalten" | "abgezogen";
};
const leerTk: Tk = { errichtet_am: "", erhebung_von: "", erhebung_bis: "", betrag_jahr: "", betrag_gesamt: "", anbieterwahl: false, modernisierung: false };
const neueZeile = (id: number, beleg: number | null = null): Zeile => ({
  id, quelle: "weg", kategorie: "", beleg, belegzeile: "", bezeichnung: "", gesamt: "", umlagefaehig: true, von: "", bis: "",
  schluessel: "", zaehler: "", nenner: "", ausgabePosition: "", grundsteuer: null, abdeckung: null, abdeckungBetrag: "", fachvermerk: "", tk: leerTk, details: false,
  warmwasser: "", umrechnungsgrund: "", verbrauchGeschaetzt: false,
  kaltwasser: "", nichtUmlage: "", nichtUmlageGrund: "", co2: "", co2Stand: "",
});
const kurzQuelle = { weg: "WEG", direkt: "Direkt", messdienst: "Messdienst" };
const tage = (von: string, bis: string) => Math.round((Date.parse(bis) - Date.parse(von)) / 86400000) + 1;
const datumText = (iso: string) => iso.split("-").reverse().join(".");

const ohneNull = (wert: string | number | null | undefined) => Number(wert) ? inEuro(wert) : "";

// Umlagefähiger Teil der Heizkostenabrechnung; null, solange ein Betrag fehlt oder nicht lesbar ist
function heizkostenRest(z: Zeile): { heizung: number; kaltwasser: number } | null {
  const [gesamt, kaltwasser, nichtUmlage, co2] = [z.gesamt, z.kaltwasser || "0", z.nichtUmlage || "0", z.co2 || "0"].map((wert) => parseBetrag(wert));
  if (gesamt === null || kaltwasser === null || nichtUmlage === null || co2 === null || (co2 > 0 && !z.co2Stand)) return null;
  const cent = (x: number) => Math.round(x * 100);
  return { heizung: (cent(gesamt) - cent(kaltwasser) - cent(nichtUmlage) - (z.co2Stand === "enthalten" ? cent(co2) : 0)) / 100, kaltwasser };
}

function ausEingabe(p: KostenzeileIn, id: number): Zeile {
  const tk = p.telekommunikation;
  const h = p.heizkosten;
  return {
    ...neueZeile(id, p.beleg_id), quelle: p.quelle, kategorie: p.kategorie, belegzeile: p.belegzeile, bezeichnung: p.bezeichnung,
    gesamt: inEuro(p.gesamt), umlagefaehig: p.umlagefaehig, einheit: p.einheit_id, von: p.zeitraum_von ?? "", bis: p.zeitraum_bis ?? "",
    schluessel: p.schluessel ?? "", zaehler: p.zaehler != null ? String(p.zaehler).replace(".", ",") : "", nenner: p.nenner != null ? String(p.nenner).replace(".", ",") : "",
    ausgabePosition: p.ausgabe_position_id ? String(p.ausgabe_position_id) : "", grundsteuer: p.grundsteuerbescheid_id ?? null,
    abdeckung: p.abdeckung_weg_zeile ?? null, abdeckungBetrag: inEuro(p.abdeckung_betrag), fachvermerk: p.fachvermerk ?? "",
    warmwasser: inEuro(p.umrechnung?.warmwasser), umrechnungsgrund: p.umrechnung?.grund ?? "", verbrauchGeschaetzt: p.umrechnung?.verbrauch_geschaetzt ?? false,
    kaltwasser: ohneNull(h?.kaltwasser), nichtUmlage: ohneNull(h?.nicht_umlagefaehig), nichtUmlageGrund: h?.nicht_umlagefaehig_grund ?? "",
    co2: inEuro(h?.co2_vermieter), co2Stand: h?.co2_vermieter == null ? "" : h.co2_abgezogen ? "abgezogen" : "enthalten",
    tk: tk ? { errichtet_am: tk.errichtet_am, erhebung_von: tk.erhebung_von ?? "", erhebung_bis: tk.erhebung_bis ?? "",
      betrag_jahr: inEuro(tk.betrag_jahr), betrag_gesamt: inEuro(tk.betrag_gesamt), anbieterwahl: tk.faser_und_anbieterwahl, modernisierung: tk.modernisierungserhoehung } : leerTk,
  };
}

export default function BerechnungsDialog(props: { vertrag: Mietvertrag; einheiten: Einheit[]; a?: BetriebskostenAbrechnung; schliessen: () => void }) {
  const entwurf = useBetriebskostenEntwurf(props.vertrag.id, !props.a);
  if (!props.a && !entwurf.data) {
    return <Dialog offen breit titel="Betriebskostenabrechnung erstellen" beiSchliessen={props.schliessen}
      aktionen={<Button onClick={props.schliessen}>Abbrechen</Button>}>
      {entwurf.isError ? <Hinweis art="fehler">{entwurf.error.message}</Hinweis> : <p role="status">Vorschlag wird geladen …</p>}
    </Dialog>;
  }
  return <BerechnungsFormular {...props} entwurf={props.a ? undefined : entwurf.data} />;
}

function BerechnungsFormular({ vertrag, einheiten, a, schliessen, entwurf }: {
  vertrag: Mietvertrag; einheiten: Einheit[]; a?: BetriebskostenAbrechnung; schliessen: () => void; entwurf?: BerechnungsEntwurf;
}) {
  const letzte = a?.fassungen.at(-1);
  const vorher = letzte?.berechnung?.eingabe;
  const [zeilen, setZeilen] = useState<Zeile[]>(() => {
    if (vorher) return vorher.positionen.map((p, i) => ausEingabe(p, i + 1));
    if (entwurf?.positionen.length) return entwurf.positionen.map((p, i) => ({
      ...neueZeile(i + 1), quelle: p.quelle, kategorie: p.kategorie, bezeichnung: p.bezeichnung, belegzeile: p.belegzeile,
      umlagefaehig: p.umlagefaehig, einheit: p.einheit_id, schluessel: p.schluessel ?? "", fachvermerk: p.fachvermerk ?? "",
      zaehler: p.zaehler != null ? String(p.zaehler).replace(".", ",") : "", nenner: p.nenner != null ? String(p.nenner).replace(".", ",") : "",
    }));
    return [neueZeile(1)];
  });
  const [nummer, setNummer] = useState(zeilen.length + 1);
  const [kopf, setKopf] = useState({
    von: a?.von ?? entwurf?.von ?? "", bis: a?.bis ?? entwurf?.bis ?? "", einheit_id: String(a?.einheit_id ?? vertrag.einheit_id),
    absender: vorher?.absender ?? entwurf?.absender ?? "", empfaengeranschrift: vorher?.empfaengeranschrift ?? entwurf?.empfaengeranschrift ?? "",
    umlagegrundlage: vorher?.umlagegrundlage ?? entwurf?.umlagegrundlage ?? "", korrekturgrund: "",
    waerme_pruefung: vorher?.waerme_pruefung ?? "",
    zahlungsfrist_tage: String(vorher?.zahlungsfrist_tage ?? 14),
    gezahlt_extern: inEuro(vorher?.gezahlt_extern), vorschuss_neu: inEuro(vorher?.vorschuss_neu), vorschuss_ab: vorher?.vorschuss_ab ?? "", vorschuss_grund: vorher?.vorschuss_grund ?? "",
  });
  // null: Text folgt dem Betrag aus dem Mietkonto, bis er von Hand geändert wird
  const [abgleichManuell, setAbgleichManuell] = useState<string | null>(vorher?.zahlungsabgleich ?? null);
  const [standardbeleg, setStandardbeleg] = useState<number | null>(null);
  const [zahlungsbeleg, setZahlungsbeleg] = useState<number | null>(vorher?.zahlungsnachweis_id ?? null);
  const [eingabe, setEingabe] = useState<BerechnungIn | null>(null);
  const [fehler, setFehler] = useState("");
  const dokumente = useDokumente("mietvertrag", vertrag.id);
  const kategorien = useKategorien();
  const vorschau = useBetriebskostenVorschau(vertrag.id);
  const speichern = useBetriebskostenAendern();
  const vertragseinheiten = einheiten.filter((e) => vertrag.einheit_ids.includes(e.id));
  const objektIds = [...new Set(vertragseinheiten.map((e) => e.immobilie_id))];
  const weitereBelege = useDokumenteAnZielen([
    ...vertragseinheiten.map((e) => ({ typ: "einheit" as const, id: e.id })),
    ...objektIds.map((id) => ({ typ: "immobilie" as const, id })),
  ]);
  const kostenbelege = [...(dokumente.data ?? []), ...weitereBelege.flatMap((q) => q.data ?? [])]
    .filter((d, i, alle) => alle.findIndex((x) => x.id === d.id) === i);
  const bescheide = useGrundsteuerbescheide();
  const ausgaben = useAusgaben({ immobilie_id: objektIds.length === 1 ? objektIds[0] : undefined });
  const gesperrt = vorschau.isPending || speichern.isPending;
  const mehrereEinheiten = vertrag.einheit_ids.length > 1;
  const schluesselVorschlaege = [...new Set(zeilen.map((z) => z.schluessel.trim()).filter(Boolean))];
  // WEG-Jahresabrechnungen der Vertragseinheiten, deren Wirtschaftsjahr im Abrechnungszeitraum liegt
  const wegAbrechnungen = useWegAbrechnungen(vertrag.einheit_ids);
  const passendeWeg = (wegAbrechnungen.data ?? []).filter((w) => kopf.von && kopf.bis && w.von >= kopf.von && w.bis <= kopf.bis);
  const [wegMeldung, setWegMeldung] = useState("");
  const plaene = useWirtschaftsplaene(vertrag.einheit_ids);
  const [vorschussOffen, setVorschussOffen] = useState(vorher?.vorschuss_neu != null);
  const konditionen = useKonditionen(vertrag.id);
  const abrechnungen = useBetriebskosten(vertrag.id);
  const vorschlagRef = useRef<HTMLDivElement>(null);
  // Direkte Kosten im Vorschlag: künftiger Betrag je abgerechneter Zeile (von Hand oder laut neuerem Grundsteuerbescheid) und weitere
  const [kuenftig, setKuenftig] = useState<Record<number, string>>({});
  const [weitereKosten, setWeitereKosten] = useState<WeitereKosten[]>([]);
  const lautBescheid = eingabe && vorschau.data ? grundsteuerLautBescheid(eingabe, vorschau.data.ergebnis, bescheide.data ?? []) : [];
  const direkteZeilen = eingabe && vorschau.data ? eingabe.positionen.flatMap((p, i) => {
    const id = zeilen[i]?.id;
    if (p.quelle !== "direkt" || !p.umlagefaehig || id === undefined) return [];
    return [{
      id, bezeichnung: p.bezeichnung, bisher: Number(vorschau.data.ergebnis.positionen[i].einheitsanteil),
      kuenftig: kuenftig[id] ?? inEuro(lautBescheid[i]), lautBescheid: lautBescheid[i] != null && kuenftig[id] === undefined,
      setzen: (wert: string) => setKuenftig((alt) => ({ ...alt, [id]: wert })),
    }];
  }) : [];
  const fehlend = eingabe ? fehlendeGrundsteuer(eingabe, bescheide.data ?? [], vertrag.einheit_ids, (immobilieId) => {
    const imObjekt = einheiten.filter((e) => e.immobilie_id === immobilieId);
    return imObjekt.length === 1 ? imObjekt[0].id : null;
  }) : [];
  const kostenaenderungen = [
    ...direkteZeilen.flatMap((z) => {
      const betrag = parseBetrag(z.kuenftig);
      return betrag !== null && betrag >= 0 ? [{ bezeichnung: z.bezeichnung, bisher: z.bisher, kuenftig: betrag }] : [];
    }),
    ...weitereAlsAenderung(weitereKosten),
  ];
  const vorschlag = eingabe && vorschau.data
    ? vorauszahlungVorschlagen(eingabe, vorschau.data.ergebnis, plaene.data ?? [],
      (k) => kategorien.data?.grund.find((x) => x.schluessel === k)?.name ?? k, kostenaenderungen)
    : null;
  const rahmen = vorschlag && konditionen.data && abrechnungen.data
    ? vorauszahlungsRahmen(vertrag, konditionen.data, abrechnungen.data, { id: a?.id, bis: kopf.bis }, heute())
    : null;

  function wegUebernehmen() {
    bearbeitung();
    const einheitenMitWeg = new Set(passendeWeg.map((w) => w.einheit_id));
    let n = nummer;
    let heizung = false;
    const ohneBeleg = passendeWeg.some((w) => !w.dokument_id);
    const neu: Zeile[] = passendeWeg.flatMap((w) => w.positionen.filter((p) => {
      if (p.umlagefaehig && p.kategorie === HEIZUNG) heizung = true;
      return p.umlagefaehig && p.kategorie !== HEIZUNG;
    }).map((p) => ({
      ...neueZeile(n++, w.dokument_id ?? standardbeleg), kategorie: p.kategorie, bezeichnung: p.bezeichnung,
      belegzeile: p.belegstelle, umlagefaehig: true, einheit: w.einheit_id,
      von: w.von === kopf.von ? "" : w.von, bis: w.bis === kopf.bis ? "" : w.bis,
      // Ohne Schlüssel direkt der Einheit zugeordnet: als direkte Kosten mit dem Anteil der Einheit (Review #49)
      ...(p.zaehler == null
        ? { quelle: "direkt" as const, gesamt: inEuro(p.anteil) }
        : { quelle: "weg" as const, gesamt: inEuro(p.gesamt), schluessel: p.schluessel ?? "", zaehler: zahlText(p.zaehler), nenner: zahlText(p.nenner) }),
    })));
    const leer = (z: Zeile) => !z.bezeichnung.trim() && !z.gesamt.trim() && !z.belegzeile.trim();
    const ersatz = neueZeile(n++);
    setZeilen((alt) => {
      // WEG-Zeilen derselben Einheiten werden ersetzt, direkte Kosten und Messdienst bleiben.
      const bleiben = alt.filter((z) => !leer(z) && !(z.quelle === "weg" && einheitenMitWeg.has(z.einheit ?? vertrag.einheit_id)));
      const ids = new Set(bleiben.map((z) => z.id));
      const ergebnis = [...bleiben.map((z) => z.abdeckung !== null && !ids.has(z.abdeckung) ? { ...z, abdeckung: null, abdeckungBetrag: "" } : z), ...neu];
      return ergebnis.length ? ergebnis : [ersatz];
    });
    setNummer(n);
    setWegMeldung(`${neu.length} umlagefähige ${neu.length === 1 ? "Position" : "Positionen"} aus der WEG-Jahresabrechnung übernommen.`
      + (heizung ? " Heizkosten bitte wie bisher als Zeile mit Quelle „Messdienst“ und der Heizkostenabrechnung erfassen." : "")
      + (neu.some((z) => z.kategorie === "sonstige_betriebskosten") ? " Für sonstige Betriebskosten bitte unter „Details“ den Fachvermerk ergänzen." : "")
      + (ohneBeleg ? " Zur Jahresabrechnung ist kein Beleg hinterlegt; bitte den Beleg der Zeilen prüfen." : ""));
  }

  // Mietzeit im Abrechnungszeitraum: kürzt den Mieteranteil tagesgenau (der Zeitraum selbst bleibt das Kostenjahr).
  const nutzungVon = kopf.von && vertrag.startdatum > kopf.von ? vertrag.startdatum : kopf.von;
  const nutzungBis = kopf.bis && vertrag.enddatum && vertrag.enddatum < kopf.bis ? vertrag.enddatum : kopf.bis;
  const teilzeit = !!(kopf.von && kopf.bis && nutzungVon <= nutzungBis && (nutzungVon !== kopf.von || nutzungBis !== kopf.bis));

  // Heizkostenabrechnung über einen anderen Zeitraum als die Mietzeit: auf die Mietzeit umrechnen
  const umrechnen = (z: Zeile) => z.quelle === "messdienst" && !!z.von && !!z.bis && (z.von !== nutzungVon || z.bis !== nutzungBis);

  // Zugeordnete Vorauszahlungen aus dem Mietkonto, wie beim Erfassen; angerechnet werden sie in der Berechnung.
  const mietkonto = useBetriebskostenVorauszahlungsvorschlag(vertrag.id, { von: kopf.von, bis: kopf.bis }, true);
  const mietkontoBetrag = mietkonto.data?.betrag;
  const zusaetzlich = parseBetrag(kopf.gezahlt_extern) ?? 0;
  // Nur vorbelegen, wenn das Mietkonto den Zeitraum abdeckt; sonst muss der Abgleich dokumentiert werden.
  const abgleichVorschlag = mietkontoBetrag && !mietkonto.data?.hinweis
    ? `Zugeordnete Vorauszahlungen vom ${datumText(nutzungVon)} bis ${datumText(nutzungBis)} aus dem Mietkonto übernommen.`
      + (zusaetzlich > 0 ? " Weitere Vorauszahlungen laut Zahlungsnachweis." : "")
    : "";
  const zahlungsabgleich = abgleichManuell ?? abgleichVorschlag;

  function bearbeitung() {
    setEingabe(null);
    vorschau.reset();
    speichern.reset();
  }
  function zeileAendern(id: number, teil: Partial<Zeile>) {
    bearbeitung();
    setZeilen((alt) => alt.map((z) => z.id === id ? { ...z, ...teil } : z));
  }
  function kopfAendern(teil: Partial<typeof kopf>) {
    bearbeitung();
    setKopf((k) => ({ ...k, ...teil }));
  }

  // Übernehmen oder Zurücknehmen ändert nur das Anschreiben: gleich neu prüfen, damit gespeichert werden kann.
  function vorschussSetzen(neu: { betrag: number; ab: string; grund: string } | null) {
    if (!eingabe) return;
    const daten: BerechnungIn = { ...eingabe, vorschuss_neu: neu?.betrag ?? null, vorschuss_ab: neu?.ab ?? null, vorschuss_grund: neu?.grund.slice(0, 500) ?? null };
    kopfAendern({ vorschuss_neu: betragAlsText(neu?.betrag), vorschuss_ab: neu?.ab ?? "", vorschuss_grund: daten.vorschuss_grund ?? "" });
    setVorschussOffen(!!neu);
    vorschau.mutate(daten, { onSuccess: () => {
      setEingabe(daten);
      // Die Vorschau war während der Prüfung ausgeblendet: zurück an dieselbe Stelle
      requestAnimationFrame(() => vorschlagRef.current?.scrollIntoView({ block: "center" }));
    } });
  }

  function berechnen(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const betrag = (wert: string, wo: string) => {
      const ergebnis = wert.trim() ? parseBetrag(wert) : null;
      if (wert.trim() && ergebnis === null) throw new Error(`${wo}: Bitte den Geldbetrag prüfen.`);
      return ergebnis;
    };
    const zahl = (wert: string) => wert.trim() ? wert.trim().replace(",", ".") : null;
    try {
      const positionen = zeilen.map((z, index): KostenzeileIn => {
        const wo = `Zeile ${index + 1}`;
        const b = bescheide.data?.find((b) => b.id === z.grundsteuer);
        if (z.grundsteuer && !b) throw new Error(`${wo}: Der gewählte Grundsteuerbescheid konnte nicht geladen werden.`);
        const gesamt = b?.jahresbetrag ?? betrag(z.gesamt, wo);
        if (gesamt === null) throw new Error(`${wo}: Bitte den Betrag eintragen.`);
        if (!z.beleg) throw new Error(`${wo}: Bitte den Beleg wählen.`);
        if (!z.bezeichnung.trim() || !z.belegzeile.trim()) throw new Error(`${wo}: Bitte Bezeichnung und Seite/Zeile im Beleg eintragen.`);
        const abdeckungIndex = zeilen.findIndex((p) => p.id === z.abdeckung);
        const tk = z.quelle !== "messdienst" && z.umlagefaehig && tkArten.has(z.kategorie);
        const warmwasser = umrechnen(z) ? betrag(z.warmwasser, wo) : null;
        if (umrechnen(z) && (warmwasser === null || !z.umrechnungsgrund.trim())) {
          throw new Error(`${wo}: Bitte Warmwasseranteil und Grund der Umrechnung eintragen.`);
        }
        const messdienst = z.quelle === "messdienst";
        const kaltwasser = messdienst ? betrag(z.kaltwasser, wo) : null;
        const nichtUmlage = messdienst ? betrag(z.nichtUmlage, wo) : null;
        const co2 = messdienst ? betrag(z.co2, wo) : null;
        if (nichtUmlage && !z.nichtUmlageGrund.trim()) throw new Error(`${wo}: Bitte angeben, wofür der nicht umlagefähige Betrag anfällt.`);
        if (co2 && !z.co2Stand) throw new Error(`${wo}: Bitte angeben, ob der CO₂-Anteil im Gesamtbetrag noch enthalten ist.`);
        return {
          einheit_id: z.einheit ?? vertrag.einheit_id, beleg_id: z.beleg, belegzeile: z.belegzeile.trim(), bezeichnung: z.bezeichnung.trim(),
          kategorie: z.quelle === "messdienst" ? "heizung_warmwasser" : z.kategorie,
          quelle: z.quelle, zeitraum_von: b?.leistung_von ?? (z.von || null), zeitraum_bis: b?.leistung_bis ?? (z.bis || null),
          gesamt, umlagefaehig: z.quelle === "messdienst" || z.umlagefaehig,
          schluessel: z.schluessel.trim() || null, zaehler: zahl(z.zaehler), nenner: zahl(z.nenner),
          ausgabe_position_id: Number(z.ausgabePosition) || null, grundsteuerbescheid_id: b?.id ?? null,
          abdeckung_weg_zeile: abdeckungIndex >= 0 && z.quelle === "direkt" ? abdeckungIndex + 1 : null,
          abdeckung_betrag: z.abdeckung !== null ? betrag(z.abdeckungBetrag, wo) : null, fachvermerk: z.fachvermerk.trim() || null,
          telekommunikation: tk ? {
            errichtet_am: z.tk.errichtet_am, erhebung_von: z.tk.erhebung_von || null, erhebung_bis: z.tk.erhebung_bis || null,
            betrag_jahr: betrag(z.tk.betrag_jahr, wo), betrag_gesamt: betrag(z.tk.betrag_gesamt, wo),
            faser_und_anbieterwahl: z.tk.anbieterwahl, modernisierungserhoehung: z.tk.modernisierung,
          } : null,
          umrechnung: warmwasser !== null ? { warmwasser, grund: z.umrechnungsgrund.trim(), verbrauch_geschaetzt: z.verbrauchGeschaetzt } : null,
          heizkosten: kaltwasser || nichtUmlage || co2 !== null ? {
            kaltwasser: kaltwasser ?? 0, nicht_umlagefaehig: nichtUmlage ?? 0, nicht_umlagefaehig_grund: nichtUmlage ? z.nichtUmlageGrund.trim() : null,
            co2_vermieter: co2, co2_abgezogen: z.co2Stand === "abgezogen",
          } : null,
        };
      });
      const daten: BerechnungIn = {
        von: kopf.von, bis: kopf.bis, einheit_id: a?.einheit_id ?? (Number(kopf.einheit_id) || null), positionen,
        // Heizkosten sind eine Kostenzeile mit Quelle Messdienst; ein eigener Block entfällt.
        heizung: zeilen.some((z) => z.quelle === "messdienst") ? "messdienst" : "kein_vermieteraufwand",
        waerme_pruefung: kopf.waerme_pruefung.trim(),
        gezahlt_extern: betrag(kopf.gezahlt_extern, "Vorauszahlungen") ?? 0, zahlungsnachweis_id: zahlungsbeleg,
        zahlungsabgleich: zahlungsabgleich.trim(), umlagegrundlage: kopf.umlagegrundlage.trim(),
        absender: kopf.absender.trim(), empfaengeranschrift: kopf.empfaengeranschrift.trim(),
        zahlungsfrist_tage: Number(kopf.zahlungsfrist_tage) || null,
        korrekturgrund: a ? kopf.korrekturgrund.trim() || null : null,
        vorschuss_neu: betrag(kopf.vorschuss_neu, "Neue Vorauszahlung"), vorschuss_ab: kopf.vorschuss_ab || null, vorschuss_grund: kopf.vorschuss_grund.trim() || null,
      };
      setFehler("");
      setEingabe(null);
      vorschau.mutate(daten, { onSuccess: () => setEingabe(daten) });
    } catch (problem) {
      setFehler(problem instanceof Error ? problem.message : "Bitte die Eingaben prüfen.");
    }
  }

  const zelle = "p-1 align-top";
  return <Dialog offen breit sehrBreit titel={a ? "Abrechnung neu berechnen" : "Betriebskostenabrechnung erstellen"}
    beiSchliessen={schliessen} schliessenGesperrt={gesperrt}
    aktionen={<Button disabled={gesperrt} onClick={schliessen}>Abbrechen</Button>}>
    <form className="flex flex-col gap-4" onSubmit={berechnen}>
      <fieldset disabled={gesperrt} className="m-0 grid min-w-0 gap-2 border-0 p-0 sm:grid-cols-2">
        {a ? <Feld label="Korrekturgrund"><Eingabe required maxLength={500} value={kopf.korrekturgrund} onChange={(e) => kopfAendern({ korrekturgrund: e.target.value })} /></Feld> : <>
          <Feld label="Abrechnungszeitraum von" hinweis="Zeitraum der Kosten, meist das Kalenderjahr – auch wenn der Mietvertrag später beginnt.">
            <Eingabe type="date" required value={kopf.von} onChange={(e) => kopfAendern({ von: e.target.value })} />
          </Feld>
          <Feld label="Abrechnungszeitraum bis"><Eingabe type="date" required value={kopf.bis} onChange={(e) => kopfAendern({ bis: e.target.value })} /></Feld>
          {teilzeit && <p className="m-0 text-sm sm:col-span-2" role="note">
            Mietzeit in diesem Zeitraum: {datumText(nutzungVon)} bis {datumText(nutzungBis)} ({tage(nutzungVon, nutzungBis)} von {tage(kopf.von, kopf.bis)} Tagen).
            Der Mieteranteil wird je Position nur für diese Tage berechnet.
          </p>}
          {mehrereEinheiten && <Feld label="Einheit für die finanzielle Zuordnung">
            <Auswahl value={kopf.einheit_id} onChange={(e) => kopfAendern({ einheit_id: e.target.value })}>
              {vertragseinheiten.map((e) => <option key={e.id} value={e.id}>{einheitName(e)}</option>)}
            </Auswahl>
          </Feld>}
        </>}
        <Feld label="Absender mit Anschrift"><textarea className="rounded border border-line px-2 py-1" required maxLength={500} rows={3}
          value={kopf.absender} onChange={(e) => kopfAendern({ absender: e.target.value })} /></Feld>
        <Feld label="Anschrift des Mieters"><textarea className="rounded border border-line px-2 py-1" required maxLength={500} rows={3}
          value={kopf.empfaengeranschrift} onChange={(e) => kopfAendern({ empfaengeranschrift: e.target.value })} /></Feld>
        <Feld label="Zahlungsfrist für eine Nachzahlung (Tage)" hinweis="Steht im Anschreiben, gezählt ab Erhalt. Leer = keine Frist nennen.">
          <Eingabe type="number" min={1} max={90} step={1} value={kopf.zahlungsfrist_tage} onChange={(e) => kopfAendern({ zahlungsfrist_tage: e.target.value })} />
        </Feld>
        <div className="sm:col-span-2"><Feld label="Geprüfte Umlagegrundlage" hinweis="Mietvertrag, WEG-Schlüssel oder abweichende Vereinbarung. Bei Mieterwechsel auch den Nutzungsmaßstab belegen.">
          <Eingabe required maxLength={500} value={kopf.umlagegrundlage} onChange={(e) => kopfAendern({ umlagegrundlage: e.target.value })} />
        </Feld></div>
      </fieldset>

      <section aria-label="Kostenzeilen" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-end gap-3">
          <h3 className="m-0 text-base font-semibold">Kostenzeilen</h3>
          <div className="min-w-[16rem]"><BelegAuswahl label="Beleg für alle Zeilen ohne Beleg" wert={standardbeleg} dokumente={kostenbelege}
            ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "betriebskosten" }}
            setzen={(id) => { setStandardbeleg(id); if (id) { bearbeitung(); setZeilen((alt) => alt.map((z) => z.beleg ? z : { ...z, beleg: id })); } }} /></div>
          {passendeWeg.length ? <Button disabled={gesperrt} onClick={wegUebernehmen}>WEG-Zeilen aus der Jahresabrechnung übernehmen</Button>
            : wegAbrechnungen.data?.length && kopf.von && kopf.bis ? <span className="text-[12.5px] text-muted">
              Keine WEG-Jahresabrechnung liegt vollständig in diesem Abrechnungszeitraum.
            </span> : null}
        </div>
        {wegMeldung ? <p className="m-0 text-sm" role="status">{wegMeldung}</p> : null}
        {!vorher && entwurf?.positionen.length ? <Hinweis art="info">
          Zeilen aus der Abrechnung ab {datumText(entwurf.vorlage_von ?? "")}{entwurf.vorlage_gleicher_vertrag ? "" : " (früherer Mietvertrag dieser Einheit)"} übernommen.
          Beleg und Beträge bitte neu eintragen.
        </Hinweis> : null}
        <div className="overflow-x-auto">
          <table className="w-full min-w-[56rem] border-collapse text-left text-sm">
            <thead><tr className="border-b border-line text-[12.5px] text-muted">
              <th className={zelle}>Quelle</th><th className={zelle}>Kostenart</th><th className={zelle}>Bezeichnung im Beleg</th>
              <th className={zelle}>Beleg</th><th className={zelle}>Seite/Zeile</th><th className={zelle}>Gesamt (€)</th>
              <th className={zelle}>Umlegen</th><th className={zelle}>Schlüssel</th><th className={zelle}>Anteil (Zähler/Nenner)</th><th className={zelle}><span className="sr-only">Aktionen</span></th>
            </tr></thead>
            <tbody>{zeilen.map((z, index) => {
              const nr = index + 1;
              const messdienst = z.quelle === "messdienst";
              const rest = messdienst && (z.kaltwasser || z.nichtUmlage || z.co2) ? heizkostenRest(z) : null;
              const einheit = vertragseinheiten.find((e) => e.id === (z.einheit ?? vertrag.einheit_id));
              const passendeBescheide = z.quelle === "direkt" && z.kategorie === "grundsteuer" && z.beleg && einheit
                ? bescheide.data?.filter((b) => (b.dokument_id == null || b.dokument_id === z.beleg)
                  && b.immobilie_id === einheit.immobilie_id && (b.einheit_id == null || b.einheit_id === einheit.id)) ?? []
                : [];
              const b = passendeBescheide.find((b) => b.id === z.grundsteuer);
              const mitSchluessel = ((z.quelle === "weg" || (b != null && b.einheit_id == null)) && z.umlagefaehig && !messdienst);
              const tk = !messdienst && z.umlagefaehig && tkArten.has(z.kategorie);
              const detailsNoetig = messdienst || tk || passendeBescheide.length > 0;
              const offen = z.details || detailsNoetig;
              return <Fragment key={z.id}>
                <tr className={offen ? "" : "border-b border-line-soft"} aria-label={`Kostenzeile ${nr}`}>
                  <td className={zelle}><Auswahl aria-label={`Quelle Zeile ${nr}`} value={z.quelle}
                    onChange={(e) => zeileAendern(z.id, { quelle: e.target.value as Zeile["quelle"], abdeckung: null, grundsteuer: null })}>
                    {Object.entries(kurzQuelle).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                  </Auswahl></td>
                  <td className={zelle}>{messdienst ? <span className="text-muted">Heizung/Warmwasser</span> : <Auswahl aria-label={`Kostenart Zeile ${nr}`} value={z.kategorie} required
                    onChange={(e) => zeileAendern(z.id, { kategorie: e.target.value, grundsteuer: null })}>
                    <option value="">Bitte wählen</option>
                    {kategorien.data?.grund.map((k) => <option key={k.schluessel} value={k.schluessel}>{k.name}</option>)}
                  </Auswahl>}</td>
                  <td className={zelle}><Eingabe aria-label={`Bezeichnung Zeile ${nr}`} required maxLength={500} value={z.bezeichnung} onChange={(e) => zeileAendern(z.id, { bezeichnung: e.target.value })} /></td>
                  <td className={zelle}><BelegAuswahl kompakt required label={`Beleg Zeile ${nr}`} leer="Beleg wählen" wert={z.beleg}
                    setzen={(id) => zeileAendern(z.id, { beleg: id, grundsteuer: null })} dokumente={kostenbelege}
                    ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "betriebskosten" }} /></td>
                  <td className={zelle}><Eingabe aria-label={`Belegstelle Zeile ${nr}`} className="w-20" required maxLength={500} value={z.belegzeile} onChange={(e) => zeileAendern(z.id, { belegzeile: e.target.value })} /></td>
                  <td className={zelle}>{b ? <Betrag wert={Number(b.jahresbetrag)} waehrung /> : <BetragEingabe aria-label={`Gesamtbetrag Zeile ${nr}`} className="w-28" required
                    value={z.gesamt} onChange={(e) => zeileAendern(z.id, { gesamt: e.target.value })} />}</td>
                  <td className={`${zelle} text-center`}>{messdienst ? "ja" : <input type="checkbox" aria-label={`Auf Mieter umlegen Zeile ${nr}`} checked={z.umlagefaehig}
                    onChange={(e) => zeileAendern(z.id, { umlagefaehig: e.target.checked })} />}</td>
                  <td className={zelle}>{mitSchluessel ? <Eingabe aria-label={`Schlüssel Zeile ${nr}`} list="bk-schluessel" required maxLength={500} value={z.schluessel}
                    onChange={(e) => zeileAendern(z.id, { schluessel: e.target.value })} /> : <span className="text-muted">direkt</span>}</td>
                  <td className={zelle}>{mitSchluessel && <div className="flex items-center gap-1">
                    <Eingabe aria-label={`Zähler Zeile ${nr}`} className="w-16" inputMode="decimal" required value={z.zaehler} onChange={(e) => zeileAendern(z.id, { zaehler: e.target.value })} />
                    <span className="text-muted">/</span>
                    <Eingabe aria-label={`Nenner Zeile ${nr}`} className="w-16" inputMode="decimal" required value={z.nenner} onChange={(e) => zeileAendern(z.id, { nenner: e.target.value })} />
                  </div>}</td>
                  <td className={`${zelle} whitespace-nowrap`}>
                    <Button groesse="klein" variante="leise" aria-expanded={offen} disabled={detailsNoetig}
                      onClick={() => zeileAendern(z.id, { details: !z.details })}>Details</Button>
                    {zeilen.length > 1 && <Button groesse="klein" variante="leise" aria-label={`Kostenzeile ${nr} entfernen`} onClick={() => {
                      bearbeitung();
                      setZeilen((alt) => alt.filter((x) => x.id !== z.id).map((x) => x.abdeckung === z.id ? { ...x, abdeckung: null } : x));
                    }}>×</Button>}
                  </td>
                </tr>
                {offen && <tr className="border-b border-line-soft"><td colSpan={10} className="px-1 pb-3">
                  <div className="grid gap-2 rounded-md border border-line-soft p-2 sm:grid-cols-3">
                    {messdienst && <p className="m-0 max-w-[54rem] text-[12.5px] text-muted sm:col-span-3">
                      Gesamtbetrag = Endbetrag {umrechnen(z) ? "der Einheit für den ganzen Zeitraum" : "des Mieters"}, so wie er in der Abrechnung des Messdienstes steht.
                      Was davon Kaltwasser ist oder du selbst trägst, gibst du unten an. Die Abrechnung des Messdienstes ist der Beleg und wird als Anlage beigefügt.
                    </p>}
                    {mehrereEinheiten && <Feld label="Einheit"><Auswahl value={z.einheit ?? vertrag.einheit_id}
                      onChange={(e) => zeileAendern(z.id, { einheit: Number(e.target.value), grundsteuer: null })}>
                      {vertragseinheiten.map((e) => <option key={e.id} value={e.id}>{einheitName(e)}</option>)}
                    </Auswahl></Feld>}
                    {!b && <>
                      <Feld label="Leistungszeitraum von" hinweis={messdienst ? "Beginn laut Anlage" : "leer = Abrechnungszeitraum"}>
                        <Eingabe type="date" required={messdienst} value={z.von} onChange={(e) => zeileAendern(z.id, { von: e.target.value })} />
                      </Feld>
                      <Feld label="Leistungszeitraum bis" hinweis={messdienst ? "Ende laut Anlage" : undefined}>
                        <Eingabe type="date" required={messdienst} value={z.bis} onChange={(e) => zeileAendern(z.id, { bis: e.target.value })} />
                      </Feld>
                    </>}
                    {messdienst && <fieldset className="m-0 grid min-w-0 max-w-[54rem] gap-2 rounded-md border border-line p-3 sm:col-span-3 sm:grid-cols-2">
                      <legend>Im Gesamtbetrag enthalten</legend>
                      <Feld label="Kaltwasser (€)" hinweis="Leer, wenn nicht enthalten. Steht beim Mieter als eigene Zeile; nicht noch einmal aus der WEG-Abrechnung ansetzen.">
                        <BetragEingabe value={z.kaltwasser} onChange={(e) => zeileAendern(z.id, { kaltwasser: e.target.value })} />
                      </Feld>
                      <div className="hidden sm:block" />
                      <Feld label="Nicht umlagefähig (€)" hinweis="Kosten, die du selbst trägst. Vermetris zieht sie ab.">
                        <BetragEingabe value={z.nichtUmlage} onChange={(e) => zeileAendern(z.id, { nichtUmlage: e.target.value })} />
                      </Feld>
                      <Feld label="Wofür" hinweis="Steht in der Abrechnung, z. B. „Nutzerwechsel“.">
                        <Eingabe required={!!parseBetrag(z.nichtUmlage)} maxLength={500} value={z.nichtUmlageGrund} onChange={(e) => zeileAendern(z.id, { nichtUmlageGrund: e.target.value })} />
                      </Feld>
                      <Feld label="CO₂-Kosten: Anteil des Vermieters (€)" hinweis="Leer, wenn die Abrechnung keinen ausweist. Fehlt er zu Unrecht, darf der Mieter die Heizkosten um 3 % kürzen.">
                        <BetragEingabe value={z.co2} onChange={(e) => zeileAendern(z.id, { co2: e.target.value })} />
                      </Feld>
                      <Feld label="CO₂-Anteil im Gesamtbetrag" hinweis="Bei WEG-Abrechnungen steht der Anteil oft nur zur Information da und ist noch enthalten.">
                        <Auswahl required={!!parseBetrag(z.co2)} value={z.co2Stand} onChange={(e) => zeileAendern(z.id, { co2Stand: e.target.value as Zeile["co2Stand"] })}>
                          <option value="">Bitte wählen</option>
                          <option value="enthalten">Noch enthalten, hier abziehen</option>
                          <option value="abgezogen">Schon abgezogen</option>
                        </Auswahl>
                      </Feld>
                      {rest && <output className="text-sm sm:col-span-2" aria-label="Umlagefähiger Betrag">
                        {rest.heizung < 0 ? "Die Beträge übersteigen zusammen den Gesamtbetrag." : <>
                          Umlagefähig: <strong><Betrag wert={rest.heizung + rest.kaltwasser} waehrung /></strong>
                          {rest.kaltwasser > 0 && <> (Heizung und Warmwasser <Betrag wert={rest.heizung} waehrung />, Kaltwasser <Betrag wert={rest.kaltwasser} waehrung />)</>}
                        </>}
                      </output>}
                    </fieldset>}
                    {umrechnen(z) && <fieldset className="m-0 grid min-w-0 max-w-[54rem] gap-2 rounded-md border border-line p-3 sm:col-span-3 sm:grid-cols-2">
                      <legend>Auf die Mietzeit umrechnen</legend>
                      <p className="m-0 text-[12.5px] text-muted sm:col-span-2">
                        Die Heizkostenabrechnung umfasst nicht genau die Mietzeit ({datumText(nutzungVon)} bis {datumText(nutzungBis)}). Vermetris rechnet
                        Heizung nach Gradtagszahlen, Warmwasser und Kaltwasser nach Tagen um und erläutert den Rechenweg in der Abrechnung. Gibt es einen
                        verwertbaren Zählerstand zum Ein- oder Auszug, geht dieser vor.
                      </p>
                      <Feld label="Davon Warmwasser (€)" hinweis="Betrag laut Abrechnung, ohne Kaltwasser; 0, wenn kein Warmwasser enthalten ist">
                        <BetragEingabe required value={z.warmwasser} onChange={(e) => zeileAendern(z.id, { warmwasser: e.target.value })} />
                      </Feld>
                      <Feld label="Grund der Umrechnung" hinweis="Steht in der Abrechnung, z. B. „Zählerstand zum Einzug nicht verwertbar“.">
                        <Eingabe required maxLength={500} value={z.umrechnungsgrund} onChange={(e) => zeileAendern(z.id, { umrechnungsgrund: e.target.value })} />
                      </Feld>
                      <label className="flex items-center gap-2 sm:col-span-2">
                        <input type="checkbox" checked={z.verbrauchGeschaetzt} onChange={(e) => zeileAendern(z.id, { verbrauchGeschaetzt: e.target.checked })} />
                        Der Messdienst hat den Verbrauch geschätzt
                      </label>
                    </fieldset>}
                    {passendeBescheide.length > 0 && <Feld label="Gespeicherter Grundsteuerbescheid">
                      <Auswahl value={z.grundsteuer ?? ""} onChange={(e) => zeileAendern(z.id, { grundsteuer: Number(e.target.value) || null })}>
                        <option value="">Bitte wählen</option>
                        {passendeBescheide.map((b) => <option key={b.id} value={b.id}>{b.referenz || b.lieferant} · {b.leistung_von} bis {b.leistung_bis} · {inEuro(b.jahresbetrag)} €</option>)}
                      </Auswahl>
                    </Feld>}
                    {z.quelle === "direkt" && <>
                      {!b && <Feld label="Verknüpfte Ausgabeposition">
                        <Auswahl value={z.ausgabePosition} onChange={(e) => zeileAendern(z.id, { ausgabePosition: e.target.value })}>
                          <option value="">Keine gespeicherte Ausgabeposition</option>
                          {ausgaben.data?.filter((beleg) => !beleg.grundsteuerbescheid_id && beleg.dokument_id === z.beleg && vertrag.einheit_ids.includes(beleg.einheit_id ?? 0))
                            .flatMap((beleg) => beleg.positionen.map((pos) => <option key={pos.id} value={pos.id}>
                              {beleg.lieferant || beleg.datum} · {pos.text || pos.kategorie} · {inEuro(pos.betrag)} €
                            </option>))}
                        </Auswahl>
                      </Feld>}
                      <Feld label="Bereits in WEG-Kosten enthalten"><Auswahl value={z.abdeckung ?? ""} onChange={(e) => zeileAendern(z.id, { abdeckung: Number(e.target.value) || null })}>
                        <option value="">Keine Überschneidung</option>
                        {zeilen.map((andere, i) => andere.quelle === "weg" && andere.umlagefaehig
                          ? <option key={andere.id} value={andere.id}>Kostenzeile {i + 1}</option> : null)}
                      </Auswahl></Feld>
                      {z.abdeckung !== null && <Feld label="Abgedeckter Betrag (€)"><BetragEingabe required value={z.abdeckungBetrag} onChange={(e) => zeileAendern(z.id, { abdeckungBetrag: e.target.value })} /></Feld>}
                    </>}
                    {tk && <>
                      <Feld label="Errichtungsdatum der Anlage"><Eingabe type="date" required value={z.tk.errichtet_am} onChange={(e) => zeileAendern(z.id, { tk: { ...z.tk, errichtet_am: e.target.value } })} /></Feld>
                      {z.kategorie !== "kabel_grundgebuehren" && <label className="flex items-center gap-2">
                        <input type="checkbox" checked={z.tk.anbieterwahl} onChange={(e) => zeileAendern(z.id, { tk: { ...z.tk, anbieterwahl: e.target.checked } })} />
                        Vollständige Glasfaser und freie Anbieterwahl belegt
                      </label>}
                      {z.kategorie === "glasfaser_bereitstellung" && <>
                        <Feld label="Erhebungszeitraum von"><Eingabe type="date" required value={z.tk.erhebung_von} onChange={(e) => zeileAendern(z.id, { tk: { ...z.tk, erhebung_von: e.target.value } })} /></Feld>
                        <Feld label="Erhebungszeitraum bis"><Eingabe type="date" required value={z.tk.erhebung_bis} onChange={(e) => zeileAendern(z.id, { tk: { ...z.tk, erhebung_bis: e.target.value } })} /></Feld>
                        <Feld label="Jahresbetrag je Wohnung (€)"><BetragEingabe required value={z.tk.betrag_jahr} onChange={(e) => zeileAendern(z.id, { tk: { ...z.tk, betrag_jahr: e.target.value } })} /></Feld>
                        <Feld label="Gesamtbetrag je Wohnung (€)"><BetragEingabe required value={z.tk.betrag_gesamt} onChange={(e) => zeileAendern(z.id, { tk: { ...z.tk, betrag_gesamt: e.target.value } })} /></Feld>
                        <label className="flex items-center gap-2">
                          <input type="checkbox" checked={z.tk.modernisierung} onChange={(e) => zeileAendern(z.id, { tk: { ...z.tk, modernisierung: e.target.checked } })} />
                          Modernisierungsmieterhöhung für dieselbe Maßnahme
                        </label>
                      </>}
                    </>}
                    <div className="sm:col-span-3"><Feld label="Fachvermerk" hinweis="Bei Telekommunikation auch Vertragsgrundlage, Wirtschaftlichkeit und gegebenenfalls Altanlage oder Verlängerung dokumentieren.">
                      <Eingabe maxLength={500} value={z.fachvermerk} onChange={(e) => zeileAendern(z.id, { fachvermerk: e.target.value })} />
                    </Feld></div>
                  </div>
                </td></tr>}
              </Fragment>;
            })}</tbody>
          </table>
          <datalist id="bk-schluessel">{[...schluesselVorschlaege, "Miteigentumsanteile", "Wohnfläche", "Anzahl Einheiten"].map((s) => <option key={s} value={s} />)}</datalist>
        </div>
        <Button className="self-start" disabled={gesperrt || zeilen.length >= 200} onClick={() => {
          bearbeitung();
          const letzteZeile = zeilen.at(-1);
          setZeilen((alt) => [...alt, { ...neueZeile(nummer, standardbeleg ?? letzteZeile?.beleg ?? null), quelle: letzteZeile?.quelle ?? "weg", schluessel: letzteZeile?.schluessel ?? "",
            zaehler: letzteZeile?.zaehler ?? "", nenner: letzteZeile?.nenner ?? "" }]);
          setNummer(nummer + 1);
        }}>Kostenzeile hinzufügen</Button>
      </section>

      {[dokumente, ...weitereBelege, ausgaben].find((q) => q.isError)?.error?.message &&
        <Hinweis art="fehler">Mindestens eine Beleg- oder Ausgabenliste konnte nicht geladen werden.</Hinweis>}
      {kategorien.isError && <Hinweis art="fehler">{kategorien.error.message}</Hinweis>}
      <fieldset disabled={gesperrt} className="m-0 grid min-w-0 gap-2 rounded-md border border-line p-3 sm:grid-cols-2">
        <legend>Vorauszahlungen</legend>
        <div className="flex flex-col gap-1 text-sm sm:col-span-2" role="group" aria-label="Vorauszahlungen aus dem Mietkonto" aria-live="polite">
          {mietkonto.isFetching && mietkontoBetrag == null ? <span className="text-muted">Vorauszahlungen werden geladen …</span> : null}
          {mietkontoBetrag != null ? <span>
            Aus dem Mietkonto übernommen: <strong><Betrag wert={mietkontoBetrag} waehrung /></strong>
            {zusaetzlich > 0 ? <> + zusätzlich belegt <Betrag wert={zusaetzlich} waehrung /> = angerechnet <strong><Betrag wert={mietkontoBetrag + zusaetzlich} waehrung /></strong></> : null}
          </span> : null}
          {mietkonto.isError ? <span className="text-muted">Vorauszahlungen aus dem Mietkonto nicht verfügbar: {mietkonto.error.message}</span> : null}
          {mietkonto.data?.hinweis ? <span className="text-muted">
            {mietkonto.data.hinweis} Fehlende Vorauszahlungen im Mietkonto zuordnen oder unten mit Zahlungsnachweis ergänzen.
          </span> : null}
        </div>
        <div className="sm:col-span-2"><Feld label="Abgleich der Vorauszahlungen" hinweis="Interner Vermerk, steht nicht in der Abrechnung an den Mieter.">
          <Eingabe required maxLength={500} value={zahlungsabgleich} onChange={(e) => { bearbeitung(); setAbgleichManuell(e.target.value); }} />
        </Feld></div>
        <Feld label="Zusätzlich belegte Vorauszahlungen (€)"><BetragEingabe value={kopf.gezahlt_extern} onChange={(e) => kopfAendern({ gezahlt_extern: e.target.value })} /></Feld>
        <BelegAuswahl label="Zahlungsnachweis" wert={zahlungsbeleg} setzen={(id) => { bearbeitung(); setZahlungsbeleg(id); }}
          dokumente={dokumente.data ?? []} ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "betriebskosten" }} />
      </fieldset>
      <details open={vorschussOffen} onToggle={(e) => setVorschussOffen(e.currentTarget.open)} className="rounded-md border border-line p-3">
        <summary className="cursor-pointer text-sm font-medium">Vorauszahlung im Anschreiben anpassen
          <span className="font-normal text-muted"> · Vorschlag für Betrag und Beginn nach „Berechnung prüfen“</span></summary>
        <fieldset disabled={gesperrt} className="m-0 mt-2 grid min-w-0 gap-2 border-0 p-0 sm:grid-cols-2">
          <Feld label="Neue monatliche Vorauszahlung (€)"><BetragEingabe value={kopf.vorschuss_neu} onChange={(e) => kopfAendern({ vorschuss_neu: e.target.value })} /></Feld>
          <Feld label="Neue Vorauszahlung ab"><Eingabe type="date" value={kopf.vorschuss_ab} onChange={(e) => kopfAendern({ vorschuss_ab: e.target.value })} /></Feld>
          <Feld label="Grundlage der Anpassung"><Eingabe maxLength={500} value={kopf.vorschuss_grund} onChange={(e) => kopfAendern({ vorschuss_grund: e.target.value })} /></Feld>
        </fieldset>
      </details>
      {(fehler || vorschau.error || speichern.error) && <Hinweis art="fehler">{fehler || vorschau.error?.message || speichern.error?.message}</Hinweis>}
      <Button className="self-start" type="submit" disabled={gesperrt}>Berechnung prüfen</Button>
    </form>
    {eingabe && vorschau.data && <section className="mt-4 flex flex-col gap-3 border-t border-line pt-4" aria-label="Berechnungsvorschau">
      <h3 className="m-0 text-base font-semibold">Berechnungsvorschau</h3>
      <BerechnungErgebnis ergebnis={vorschau.data.ergebnis} />
      {Number(vorschau.data.ergebnis.saldo) > 0 && <p className="m-0 text-[12.5px] text-muted">
        {vorschau.data.ergebnis.zahlungskonto ? <>Das Anschreiben nennt das Empfangskonto der Miete mit der IBAN {vorschau.data.ergebnis.zahlungskonto}.</>
          : <>Am Mietvertrag ist kein Empfangskonto mit IBAN hinterlegt. Das Anschreiben verweist auf das Konto, auf das der Mieter die Miete zahlt.</>}
      </p>}
      {!vertragseinheiten.find((e) => e.id === vertrag.einheit_id)?.nummer_im_haus && <p className="m-0 text-[12.5px] text-muted">
        Für die Einheit ist keine Nummer im Haus hinterlegt. Die Schreiben nennen dann nur die Anschrift; ergänzen kannst du die Nummer unter „Einheit bearbeiten“.
      </p>}
      {vorschlag && rahmen ? <div ref={vorschlagRef}><VorauszahlungVorschlag vorschlag={vorschlag} rahmen={rahmen} gesperrt={gesperrt}
        uebernommen={eingabe.vorschuss_ab && Number(eingabe.vorschuss_neu) === vorschlag.vorschlag ? eingabe.vorschuss_ab : null}
        grundVeraltet={eingabe.vorschuss_grund !== vorschlag.grund.slice(0, 500)}
        knopf="In das Anschreiben übernehmen"
        uebernehmen={() => vorschussSetzen({ betrag: vorschlag.vorschlag, ab: rahmen.ab, grund: vorschlag.grund })}
        zuruecknehmen={() => vorschussSetzen(null)}>
        <DirekteKosten zeilen={direkteZeilen} weitere={weitereKosten} setWeitere={setWeitereKosten} gesperrt={gesperrt}
          vorschlaege={fehlend.map((b) => ({
            bezeichnung: `Grundsteuer${fehlend.length > 1 && b.referenz ? ` ${b.referenz}` : ""}`.slice(0, 60), betrag: Number(b.jahresbetrag),
            text: `Grundsteuer ist in dieser Abrechnung nicht enthalten; laut Bescheid ab ${datumText(b.leistung_von)} ${inEuro(b.jahresbetrag)} € im Jahr${b.referenz ? ` (${b.referenz})` : ""}.`
              + (b.leistung_von <= eingabe.bis ? " Gehört sie zu diesem Zeitraum, ergänze sie oben als Kostenzeile." : " Nimm sie nur auf, wenn sie laut Mietvertrag umgelegt wird."),
          }))} />
        {!vorschlag.planAb && eingabe.positionen.some((p) => p.quelle === "weg")
          ? <p className="m-0 text-[12.5px] text-muted">Gibt es schon einen neuen Wirtschaftsplan der WEG, erfasse ihn an der Einheit; dann fließen die erwarteten Änderungen ein.</p>
          : null}
        <p className="m-0 text-[12.5px] text-muted">Grundlage ist das Ergebnis dieser Abrechnung (§ 560 Abs. 4 BGB); berücksichtigt sind nur konkret erwartete
          Änderungen, kein pauschaler Zuschlag. Betrag und Beginn kannst du oben ändern.</p>
      </VorauszahlungVorschlag></div> : null}
      <Button variante="primaer" className="self-start" disabled={gesperrt} onClick={() => speichern.mutate({
        art: "erstellen", vertragId: vertrag.id, abrechnungId: a?.id,
        body: { eingabe, pruefsumme: vorschau.data.pruefsumme, erwartete_fassung_id: letzte?.id },
      }, { onSuccess: schliessen })}>PDFs erstellen und als Fassung speichern</Button>
    </section>}
  </Dialog>;
}
