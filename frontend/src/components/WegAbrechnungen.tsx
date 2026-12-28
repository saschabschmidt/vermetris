// WEG-Jahresabrechnung (Einzelabrechnung) je Einheit und Wirtschaftsjahr.
// Die umlagefähigen Positionen übernimmt die Betriebskostenabrechnung des Mieters als Kopie.
import { useState } from "react";
import type { FormEvent } from "react";
import { useKategorien } from "../api/ausgaben";
import { useEinheit } from "../api/stammdaten";
import { dateiUrl, useDokumenteAnZielen } from "../api/dokumente";
import {
  TELEKOMMUNIKATION, WEG_OHNE, WEG_SCHLUESSEL, anteileText, euro, kostenartAusBezeichnung, useWegAbrechnungLoeschen, useWegAbrechnungSpeichern, useWegAbrechnungen, useWirtschaftsplaene, zahlText,
} from "../api/weg";
import type { WegAbrechnung, WegAbrechnungIn, Wirtschaftsplan } from "../api/weg";
import { WegBuchenKnopf } from "./WegBuchen";
import { WirtschaftsplanDialog, WirtschaftsplanListe } from "./Wirtschaftsplan";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, formatEUR } from "../design";
import { verschoben } from "../lib/liste";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import BelegAuswahl from "./BelegAuswahl";
import { PositionVerschieben } from "./PositionVerschieben";

type Pos = {
  schluesselId: number; kategorie: string; bezeichnung: string; belegstelle: string; gesamt: string;
  schluessel: string; zaehler: string; nenner: string; anteil: string; umlagefaehig: boolean;
  // Kostenart aus der Bezeichnung erkannt (wird bei Änderung der Bezeichnung nachgeführt) statt selbst gewählt
  kategorieErkannt: boolean;
  // Direkt der Einheit zugeordnet: ohne Schlüssel, Anteil gleich Gesamtbetrag
  direkt: boolean;
  // Eigener Schlüssel als Freitext statt aus der Liste
  eigenerSchluessel: boolean;
};
const leerePos = (id: number): Pos => ({
  schluesselId: id, kategorie: "", bezeichnung: "", belegstelle: "", gesamt: "", schluessel: "", zaehler: "", nenner: "", anteil: "",
  umlagefaehig: false, kategorieErkannt: false, direkt: false, eigenerSchluessel: false,
});
// Besondere Werte der Schlüssel-Auswahl
const DIREKT = "\u0001direkt";
const EIGENER = "\u0001eigen";
const gleicherSchluessel = (a: string, b: string) => a.trim().toLocaleLowerCase("de") === b.trim().toLocaleLowerCase("de");
const zahl = (text: string) => text.trim() ? Number(text.trim().replace(/\./g, "").replace(",", ".")) : null;
const plusJahr = (iso: string) => `${Number(iso.slice(0, 4)) + 1}${iso.slice(4)}`;
/** Kaufmännisch auf Cent runden wie das Backend (ROUND_HALF_UP, auch bei negativen Beträgen). */
const aufCent = (x: number) => Math.sign(x) * Math.round(Math.abs(x) * 100) / 100;

/** Zuführung zur Rücklage als Kostenzeile erfasst? Entnahmen und aus der Rücklage bezahlte Maßnahmen sind nicht gemeint. */
function istZufuehrung(bezeichnung: string) {
  const text = bezeichnung.toLocaleLowerCase("de");
  return /r(ü|ue)cklage/.test(text) && !/entnahme|entnommen|finanziert|bezahlt|\baus\b/.test(text);
}

/** Anteil der Einheit: eingetragen oder Gesamt × Zähler / Nenner. */
function anteilVon(p: Pos): number | null {
  if (p.direkt) return parseBetrag(p.gesamt);
  const eigen = p.anteil.trim() ? parseBetrag(p.anteil) : null;
  if (eigen !== null) return eigen;
  const gesamt = parseBetrag(p.gesamt);
  const z = zahl(p.zaehler);
  const n = zahl(p.nenner);
  return gesamt !== null && z && n ? aufCent(gesamt * z / n) : null;
}

function spitzeText(wert: number) {
  return wert > 0 ? `Nachzahlung ${formatEUR(wert)}` : wert < 0 ? `Erstattung ${formatEUR(-wert)}` : "ausgeglichen";
}

export function WegAbrechnungenBereich({ einheitId, immobilieId }: { einheitId: number; immobilieId?: number }) {
  const abrechnungen = useWegAbrechnungen([einheitId]);
  const plaene = useWirtschaftsplaene([einheitId]);
  const loeschen = useWegAbrechnungLoeschen();
  const [dialog, setDialog] = useState<WegAbrechnung | "neu" | null>(null);
  const [planDialog, setPlanDialog] = useState<Wirtschaftsplan | "neu" | null>(null);
  const [loeschfrage, setLoeschfrage] = useState<WegAbrechnung | null>(null);
  const liste = abrechnungen.data ?? [];
  return (
    <Panel titel="WEG: Jahresabrechnungen und Wirtschaftspläne" aktionen={<>
      {/* Erst nach dem Laden öffnen: Beide Dialoge belegen sich aus vorhandenen Abrechnungen und Plänen vor. */}
      <Button groesse="klein" variante="primaer" disabled={abrechnungen.isPending} onClick={() => setDialog("neu")}>Jahresabrechnung erfassen</Button>
      <Button groesse="klein" disabled={abrechnungen.isPending || plaene.isPending} onClick={() => setPlanDialog("neu")}>Wirtschaftsplan erfassen</Button>
    </>}>
      <div className="flex flex-col gap-2 px-4 pb-4">
        <h3 className="m-0 text-sm font-semibold">Jahresabrechnungen</h3>
        {abrechnungen.isPending ? <Laden /> : abrechnungen.isError ? <FehlerAnzeige fehler={abrechnungen.error} erneut={() => void abrechnungen.refetch()} />
          : liste.length === 0 ? (
            <p className="m-0 text-sm text-muted">
              Für Eigentumswohnungen: Erfasse die Einzelabrechnung der WEG einmal je Wirtschaftsjahr. Die Betriebskostenabrechnungen
              der Mieter übernehmen die umlagefähigen Positionen daraus, auch bei Mieterwechsel.
            </p>
          ) : (
            <ul className="m-0 list-none p-0" aria-label="WEG-Jahresabrechnungen">
              {liste.map((a) => (
                <li key={a.id} className="flex flex-col gap-1 border-t border-line-soft py-2 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="flex flex-col">
                    <span className="font-semibold"><Datum iso={a.von} /> bis <Datum iso={a.bis} /></span>
                    <span className="text-[12.5px] text-muted">
                      Kosten der Einheit {formatEUR(Number(a.kosten))}, davon umlagefähig {formatEUR(Number(a.umlagefaehig))}
                      {a.abrechnungsspitze != null ? ` · ${spitzeText(Number(a.abrechnungsspitze))}` : ""}
                      {a.ruecklage_entnahme_erhaltung != null && Number(a.ruecklage_entnahme_erhaltung) > 0
                        ? ` · Entnahme aus der Rücklage für Erhaltung ${formatEUR(Number(a.ruecklage_entnahme_erhaltung))}` : ""}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {a.dokument_id ? <a className="text-accent-text underline" href={dateiUrl(a.dokument_id)} target="_blank" rel="noreferrer">Beleg</a> : null}
                    <Button groesse="klein" onClick={() => setDialog(a)}>Bearbeiten</Button>
                    <Button groesse="klein" variante="leise" onClick={() => { loeschen.reset(); setLoeschfrage(a); }}>Löschen</Button>
                  </span>
                  </div>
                  {a.spitze_aufteilung && a.abrechnungsspitze != null && Number(a.abrechnungsspitze) !== 0 ? (
                    <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
                      <span>Abrechnungsspitze nach Hausgeldanteilen: {anteileText(a.spitze_aufteilung)}</span>
                      <WegBuchenKnopf art="spitze" id={a.id} summe={Number(a.abrechnungsspitze)} anteile={a.spitze_aufteilung} gebucht={a.spitze_ausgabe_id != null} />
                    </div>
                  ) : null}
                  {a.spitze_hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
                </li>
              ))}
            </ul>
          )}
        <h3 className="m-0 mt-3 text-sm font-semibold">Wirtschaftspläne</h3>
        <WirtschaftsplanListe abfrage={plaene} bearbeiten={setPlanDialog} />
      </div>
      {planDialog ? <WirtschaftsplanDialog einheitId={einheitId} immobilieId={immobilieId} plan={planDialog === "neu" ? undefined : planDialog}
        plaene={plaene.data ?? []} abrechnungen={liste} schliessen={() => setPlanDialog(null)} /> : null}
      {dialog ? <WegAbrechnungDialog einheitId={einheitId} immobilieId={immobilieId} abrechnung={dialog === "neu" ? undefined : dialog}
        vorlage={dialog === "neu" ? liste[0] : undefined} schliessen={() => setDialog(null)} /> : null}
      {loeschfrage ? (
        <Dialog offen titel="WEG-Jahresabrechnung löschen" beiSchliessen={() => setLoeschfrage(null)} schliessenGesperrt={loeschen.isPending}
          aktionen={<>
            <Button disabled={loeschen.isPending} onClick={() => setLoeschfrage(null)}>Abbrechen</Button>
            <Button variante="gefahr" disabled={loeschen.isPending}
              onClick={() => loeschen.mutate(loeschfrage.id, { onSuccess: () => setLoeschfrage(null) })}>Löschen</Button>
          </>}>
          <p className="m-0">Die Jahresabrechnung <Datum iso={loeschfrage.von} /> bis <Datum iso={loeschfrage.bis} /> wird gelöscht.
            Bereits erstellte Betriebskostenabrechnungen der Mieter bleiben unverändert.</p>
          {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
        </Dialog>
      ) : null}
    </Panel>
  );
}

function WegAbrechnungDialog({ einheitId, immobilieId, abrechnung: a, vorlage, schliessen }: {
  einheitId: number; immobilieId?: number; abrechnung?: WegAbrechnung; vorlage?: WegAbrechnung; schliessen: () => void;
}) {
  const kategorien = useKategorien();
  const einheit = useEinheit(einheitId).data;
  const speichern = useWegAbrechnungSpeichern();
  const doks = useDokumenteAnZielen([{ typ: "einheit", id: einheitId }, { typ: "immobilie", id: immobilieId ?? 0 }]);
  const dokumente = doks.flatMap((q) => q.data ?? []);
  const dokFehler = doks.find((q) => q.isError)?.error;
  const vorjahr = jahrVoraus();
  const [kopf, setKopf] = useState({
    von: a?.von ?? (vorlage ? plusJahr(vorlage.von) : `${vorjahr}-01-01`),
    bis: a?.bis ?? (vorlage ? plusJahr(vorlage.bis) : `${vorjahr}-12-31`),
    beschluss_am: a?.beschluss_am ?? "", bemerkung: a?.bemerkung ?? "",
    vorschuesse_soll: euro(a?.vorschuesse_soll), ruecklage_zufuehrung: euro(a?.ruecklage_zufuehrung),
    ruecklage_entnahme_erhaltung: euro(a?.ruecklage_entnahme_erhaltung), ruecklage_anteil_ende: euro(a?.ruecklage_anteil_ende),
  });
  // Wie die Verwaltung rechnet, bleibt meist gleich: von der letzten Abrechnung übernehmen.
  const [zufuehrungZaehlt, setZufuehrungZaehlt] = useState((a ?? vorlage)?.zufuehrung_in_spitze ?? false);
  const [beleg, setBeleg] = useState<number | null>(a?.dokument_id ?? null);
  const [positionen, setPositionen] = useState<Pos[]>(() => {
    // Neue Abrechnung: Zeilen der letzten Abrechnung ohne Beträge, Schlüssel bleiben meist gleich.
    const quelle = a ?? vorlage;
    if (!quelle) return [leerePos(1)];
    return quelle.positionen.map((p, i) => {
      const direkt = p.schluessel == null && p.zaehler == null && Number(p.anteil) === Number(p.gesamt);
      return {
        schluesselId: i + 1, kategorie: p.kategorie, bezeichnung: p.bezeichnung,
        // Automatisch vergebene Positionsnummern nicht übernehmen, sie ergeben sich beim Speichern neu.
        belegstelle: /^Pos\. \d+$/.test(p.belegstelle) ? "" : p.belegstelle,
        gesamt: a ? euro(p.gesamt) : "", schluessel: p.schluessel ?? "", zaehler: zahlText(p.zaehler), nenner: zahlText(p.nenner),
        anteil: a && !direkt && (p.zaehler == null || p.nenner == null
          || aufCent(Number(p.gesamt) * Number(p.zaehler) / Number(p.nenner)) !== Number(p.anteil)) ? euro(p.anteil) : "",
        umlagefaehig: p.umlagefaehig, kategorieErkannt: false, direkt, eigenerSchluessel: false,
      };
    });
  });
  const [naechste, setNaechste] = useState(positionen.length + 1);
  const [fehler, setFehler] = useState("");
  const auswahl = (kategorien.data?.grund ?? []).filter((k) => !WEG_OHNE.has(k.schluessel));
  // Telekommunikation wird in der Betriebskostenabrechnung mit Angaben zur Anlage umgelegt, nicht über die WEG (Review #49).
  const umlegbar = (schluessel: string) => !TELEKOMMUNIKATION.has(schluessel) && !!auswahl.find((k) => k.schluessel === schluessel)?.umlagefaehig;
  const kostenartName = (schluessel: string) => auswahl.find((k) => k.schluessel === schluessel)?.name ?? "";
  // Schlüssel zur Auswahl: die üblichen und alle schon verwendeten eigenen
  const schluesselListe = [...WEG_SCHLUESSEL];
  for (const p of positionen) {
    if (p.schluessel.trim() && !p.eigenerSchluessel && !schluesselListe.some((s) => gleicherSchluessel(s, p.schluessel))) schluesselListe.push(p.schluessel.trim());
  }

  /** Bezeichnung ändern; eine erkannte (nicht selbst gewählte) Kostenart folgt der Bezeichnung. */
  function bezeichnungAendern(p: Pos, bezeichnung: string) {
    const teil: Partial<Pos> = { bezeichnung };
    if (!p.kategorie || p.kategorieErkannt) {
      const erkannt = kostenartAusBezeichnung(bezeichnung);
      const kategorie = erkannt && auswahl.some((k) => k.schluessel === erkannt) ? erkannt : "";
      if (kategorie !== p.kategorie) Object.assign(teil, { kategorie, umlagefaehig: kategorie ? umlegbar(kategorie) : false });
      teil.kategorieErkannt = !!kategorie;
    }
    aendern(p.schluesselId, teil);
  }

  /** Zähler und Nenner zum gewählten Schlüssel: aus einer anderen Position mit demselben Schlüssel, sonst aus den Daten der Einheit. */
  function vorbelegung(p: Pos, schluessel: string): Pick<Pos, "zaehler" | "nenner"> {
    const andere = positionen.find((x) => x.schluesselId !== p.schluesselId && !x.direkt && gleicherSchluessel(x.schluessel, schluessel)
      && x.zaehler.trim() && x.nenner.trim());
    if (andere) return { zaehler: andere.zaehler, nenner: andere.nenner };
    if (gleicherSchluessel(schluessel, "MEA") && einheit?.mea_zaehler != null && einheit.mea_nenner != null) {
      return { zaehler: zahlText(einheit.mea_zaehler), nenner: zahlText(einheit.mea_nenner) };
    }
    if (gleicherSchluessel(schluessel, "Wohnfläche") && einheit?.flaeche != null) return { zaehler: zahlText(einheit.flaeche), nenner: "" };
    if (gleicherSchluessel(schluessel, "Einheiten")) return { zaehler: "1", nenner: "" };
    return { zaehler: "", nenner: "" };
  }

  function schluesselWaehlen(p: Pos, wert: string) {
    if (wert === DIREKT) {
      aendern(p.schluesselId, { direkt: true, eigenerSchluessel: false, schluessel: "", zaehler: "", nenner: "", anteil: "" });
    } else if (wert === EIGENER) {
      aendern(p.schluesselId, { direkt: false, eigenerSchluessel: true, schluessel: "", zaehler: "", nenner: "" });
    } else if (!wert) {
      aendern(p.schluesselId, { direkt: false, eigenerSchluessel: false, schluessel: "", zaehler: "", nenner: "" });
    } else {
      aendern(p.schluesselId, { direkt: false, eigenerSchluessel: false, schluessel: wert, anteil: "", ...vorbelegung(p, wert) });
    }
  }

  const anteile = positionen.map(anteilVon);
  const kosten = anteile.reduce<number>((s, x) => s + (x ?? 0), 0);
  const umlagefaehig = positionen.reduce<number>((s, p, i) => s + (p.umlagefaehig ? anteile[i] ?? 0 : 0), 0);
  const vorschuesse = kopf.vorschuesse_soll.trim() ? parseBetrag(kopf.vorschuesse_soll) : null;
  const zufuehrung = kopf.ruecklage_zufuehrung.trim() ? parseBetrag(kopf.ruecklage_zufuehrung) : null;
  // Wie in der Einzelabrechnung: Kostenzeilen, je nach Verwaltung + Zuführung, − Vorschüsse laut Plan. Die Entnahme wirkt nicht.
  const ergebnis = (mitZufuehrung: boolean) => vorschuesse !== null ? aufCent(kosten + (mitZufuehrung ? zufuehrung ?? 0 : 0) - vorschuesse) : null;
  const spitze = ergebnis(zufuehrungZaehlt);
  const andereSpitze = zufuehrung ? ergebnis(!zufuehrungZaehlt) : null;

  const aendern = (id: number, teil: Partial<Pos>) => {
    speichern.reset();
    setPositionen((alt) => alt.map((p) => p.schluesselId === id ? { ...p, ...teil } : p));
  };
  const kopfAendern = (teil: Partial<typeof kopf>) => { speichern.reset(); setKopf((k) => ({ ...k, ...teil })); };

  /** Als Kostenzeile erfasste Zuführung in das Feld zur Rücklage verschieben; das Ergebnis bleibt gleich. */
  function alsZufuehrung(p: Pos, betrag: number) {
    kopfAendern({ ruecklage_zufuehrung: euro(betrag) });
    setZufuehrungZaehlt(true);
    setPositionen((alt) => alt.filter((x) => x.schluesselId !== p.schluesselId));
  }

  function absenden(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try {
      const betrag = (text: string, wo: string) => {
        if (!text.trim()) return null;
        const wert = parseBetrag(text);
        if (wert === null) throw new Error(`${wo}: Bitte den Betrag prüfen.`);
        return wert;
      };
      const body: WegAbrechnungIn = {
        einheit_id: einheitId, von: kopf.von, bis: kopf.bis, beschluss_am: kopf.beschluss_am || null, dokument_id: beleg,
        vorschuesse_soll: betrag(kopf.vorschuesse_soll, "Hausgeld-Vorschüsse"),
        ruecklage_zufuehrung: betrag(kopf.ruecklage_zufuehrung, "Zuführung zur Rücklage"),
        zufuehrung_in_spitze: zufuehrungZaehlt,
        ruecklage_entnahme_erhaltung: betrag(kopf.ruecklage_entnahme_erhaltung, "Entnahme für Erhaltung"),
        ruecklage_anteil_ende: betrag(kopf.ruecklage_anteil_ende, "Anteil an der Rücklage"),
        bemerkung: kopf.bemerkung.trim() || null,
        positionen: positionen.map((p, i) => {
          const wo = `Position ${i + 1}`;
          const gesamt = betrag(p.gesamt, wo);
          if (gesamt === null) throw new Error(`${wo}: Bitte den Gesamtbetrag eintragen.`);
          if (p.direkt) {
            return {
              kategorie: p.kategorie, bezeichnung: p.bezeichnung.trim() || kostenartName(p.kategorie), belegstelle: p.belegstelle.trim() || null,
              gesamt, schluessel: null, zaehler: null, nenner: null, anteil: gesamt, umlagefaehig: p.umlagefaehig,
            };
          }
          return {
            kategorie: p.kategorie, bezeichnung: p.bezeichnung.trim() || kostenartName(p.kategorie), belegstelle: p.belegstelle.trim() || null, gesamt,
            schluessel: p.schluessel.trim() || null,
            zaehler: p.zaehler.trim() ? p.zaehler.trim().replace(/\./g, "").replace(",", ".") : null,
            nenner: p.nenner.trim() ? p.nenner.trim().replace(/\./g, "").replace(",", ".") : null,
            anteil: betrag(p.anteil, wo), umlagefaehig: p.umlagefaehig,
          };
        }),
      };
      setFehler("");
      speichern.mutate({ id: a?.id, body }, { onSuccess: schliessen });
    } catch (problem) {
      setFehler(problem instanceof Error ? problem.message : "Bitte die Eingaben prüfen.");
    }
  }

  const zelle = "p-1 align-top";
  return (
    <Dialog offen breit sehrBreit titel={a ? "WEG-Jahresabrechnung bearbeiten" : "WEG-Jahresabrechnung erfassen"} beiSchliessen={schliessen}
      schliessenGesperrt={speichern.isPending} aktionen={<Button disabled={speichern.isPending} onClick={schliessen}>Abbrechen</Button>}>
      <form className="flex flex-col gap-4" onSubmit={absenden}>
        {!a && vorlage ? <p className="m-0 text-sm" role="note">
          Zeilen und Schlüssel aus der Abrechnung <Datum iso={vorlage.von} /> bis <Datum iso={vorlage.bis} /> übernommen. Bitte die Beträge eintragen.
        </p> : null}
        <fieldset disabled={speichern.isPending} className="m-0 grid min-w-0 gap-3 border-0 p-0 sm:grid-cols-4">
          <Feld label="Wirtschaftsjahr von"><Eingabe type="date" required value={kopf.von} onChange={(e) => kopfAendern({ von: e.target.value })} /></Feld>
          <Feld label="Wirtschaftsjahr bis"><Eingabe type="date" required value={kopf.bis} onChange={(e) => kopfAendern({ bis: e.target.value })} /></Feld>
          <Feld label="Beschlossen am" hinweis="optional"><Eingabe type="date" value={kopf.beschluss_am} onChange={(e) => kopfAendern({ beschluss_am: e.target.value })} /></Feld>
          <Feld label="Hausgeld-Vorschüsse laut Plan (€)" hinweis="Summe des Jahres einschließlich Rücklagenanteil">
            <BetragEingabe value={kopf.vorschuesse_soll} onChange={(e) => kopfAendern({ vorschuesse_soll: e.target.value })} />
          </Feld>
          <Feld label="Zuführung zur Erhaltungsrücklage (€)" hinweis="Anteil der Einheit">
            <BetragEingabe required={zufuehrungZaehlt} value={kopf.ruecklage_zufuehrung} onChange={(e) => kopfAendern({ ruecklage_zufuehrung: e.target.value })} />
          </Feld>
          <Feld label="Entnahme für Erhaltung (€)" hinweis="Anteil der Einheit; nur Angabe (Steuer), ohne Einfluss auf die Spitze">
            <BetragEingabe value={kopf.ruecklage_entnahme_erhaltung} onChange={(e) => kopfAendern({ ruecklage_entnahme_erhaltung: e.target.value })} />
          </Feld>
          <Feld label="Anteil an der Rücklage am Jahresende (€)" hinweis="laut Vermögensbericht, optional">
            <BetragEingabe value={kopf.ruecklage_anteil_ende} onChange={(e) => kopfAendern({ ruecklage_anteil_ende: e.target.value })} />
          </Feld>
          <Feld label="Bemerkung" hinweis="optional"><Eingabe maxLength={4000} value={kopf.bemerkung} onChange={(e) => kopfAendern({ bemerkung: e.target.value })} /></Feld>
          <label className="flex items-start gap-2 text-sm sm:col-span-4">
            <input type="checkbox" className="mt-1" checked={zufuehrungZaehlt} onChange={(e) => { speichern.reset(); setZufuehrungZaehlt(e.target.checked); }} />
            <span>Zuführung zählt zum Ergebnis
              <span className="block text-[12.5px] text-muted">Setzen, wenn die Verwaltung Kosten und Zuführung zusammen gegen die Vorschüsse abrechnet.
                Sonst ist die Zuführung nur eine Angabe.</span></span>
          </label>
          <div className="sm:col-span-4">
            <BelegAuswahl label="Jahresabrechnung (Beleg)" hinweis="Dokument der Einheit oder des Objekts" leer="Kein Beleg" wert={beleg}
              setzen={(id) => { speichern.reset(); setBeleg(id); }} dokumente={dokumente}
              ziel={{ typ: "einheit", id: einheitId, kategorie: "abrechnung" }} />
          </div>
        </fieldset>

        <section aria-label="Positionen" className="flex flex-col gap-2">
          <h3 className="m-0 text-base font-semibold">Positionen der Einzelabrechnung</h3>
          <p className="m-0 text-[12.5px] text-muted">
            Alle Kostenzeilen der Einzelabrechnung, wie die Verwaltung sie aufführt, auch Maßnahmen, die teilweise aus der Rücklage
            bezahlt wurden. Die Zuführung zur Rücklage gehört nicht hierher, sondern in das Feld oben. Die Kostenart wird aus der Bezeichnung erkannt
            und steuert Umlagefähigkeit und Steuerzuordnung; ohne Bezeichnung gilt der Name der Kostenart. Beim Schlüssel werden Zähler (Einheit)
            und Nenner (gesamt) vorbelegt, bei MEA aus den Daten der Einheit. Ohne Schlüssel, etwa bei Heizkosten laut Messdienst, den Anteil
            direkt eintragen. Die Belegstelle (Seite oder Nummer in der Abrechnung) ist optional, ohne Angabe gilt die Positionsnummer. Erträge mit Minus.
            Mit ↑ und ↓ bringst du die Zeilen in die Reihenfolge der Abrechnung.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1100px] border-collapse text-sm">
              <thead><tr className="text-left text-[12.5px] text-muted">
                <th scope="col" className={zelle}><span className="sr-only">Reihenfolge</span></th>
                <th scope="col" className={zelle}>Bezeichnung</th><th scope="col" className={zelle}>Kostenart</th>
                <th scope="col" className={zelle}>Gesamt (€)</th><th scope="col" className={zelle}>Schlüssel</th><th scope="col" className={zelle}>Zähler</th><th scope="col" className={zelle}>Nenner</th>
                <th scope="col" className={zelle}>Anteil (€)</th><th scope="col" className={zelle}>Umlagefähig</th><th scope="col" className={zelle}>Belegstelle</th>
                <th scope="col" className={zelle}><span className="sr-only">Aktion</span></th>
              </tr></thead>
              <tbody>
                {positionen.map((p, index) => {
                  const nr = index + 1;
                  const berechnet = anteile[index];
                  const schluesselWert = p.direkt ? DIREKT : p.eigenerSchluessel ? EIGENER
                    : schluesselListe.find((s) => gleicherSchluessel(s, p.schluessel)) ?? "";
                  return (
                    <tr key={p.schluesselId} className="border-t border-line-soft">
                      <td className={zelle}><PositionVerschieben name={`Position ${nr}`} index={index} anzahl={positionen.length}
                        verschieben={(delta) => { speichern.reset(); setFehler(""); setPositionen((alt) => verschoben(alt, index, delta)); }} /></td>
                      <td className={zelle}><Eingabe aria-label={`Bezeichnung Position ${nr}`} maxLength={500} value={p.bezeichnung}
                        placeholder={p.kategorie ? kostenartName(p.kategorie) : "laut Abrechnung"}
                        onChange={(e) => bezeichnungAendern(p, e.target.value)} />
                        {istZufuehrung(p.bezeichnung) && berechnet !== null && berechnet > 0 && positionen.length > 1 ? (
                          <span className="mt-1 block text-[11.5px] text-muted">Die Zuführung zur Rücklage ist keine Kostenzeile.
                            <Button groesse="klein" className="mt-1" aria-label={`Position ${nr} als Zuführung übernehmen`}
                              onClick={() => alsZufuehrung(p, berechnet)}>Als Zuführung übernehmen</Button></span>
                        ) : null}</td>
                      <td className={zelle}>
                        <Auswahl aria-label={`Kostenart Position ${nr}`} required value={p.kategorie}
                          onChange={(e) => aendern(p.schluesselId, { kategorie: e.target.value, kategorieErkannt: false, umlagefaehig: umlegbar(e.target.value) })}>
                          <option value="">Bitte wählen</option>
                          {auswahl.map((k) => <option key={k.schluessel} value={k.schluessel}>{k.name}</option>)}
                        </Auswahl>
                        {p.kategorieErkannt ? <span className="block text-[11.5px] text-muted">aus der Bezeichnung erkannt</span> : null}
                      </td>
                      <td className={zelle}><BetragEingabe aria-label={`Gesamt Position ${nr}`} className="w-28" required value={p.gesamt}
                        onChange={(e) => aendern(p.schluesselId, { gesamt: e.target.value })} /></td>
                      <td className={zelle}>
                        <Auswahl aria-label={`Schlüssel Position ${nr}`} className="w-40" value={schluesselWert}
                          onChange={(e) => schluesselWaehlen(p, e.target.value)}>
                          <option value="">Ohne (Anteil eintragen)</option>
                          <option value={DIREKT}>Direkt der Einheit</option>
                          {schluesselListe.map((s) => <option key={s} value={s}>{s}</option>)}
                          <option value={EIGENER}>Anderer …</option>
                        </Auswahl>
                        {p.eigenerSchluessel ? <Eingabe aria-label={`Eigener Schlüssel Position ${nr}`} className="mt-1 w-40" maxLength={500} required
                          value={p.schluessel} placeholder="Name des Schlüssels" onChange={(e) => aendern(p.schluesselId, { schluessel: e.target.value })} /> : null}
                      </td>
                      <td className={zelle}><Eingabe aria-label={`Zähler Position ${nr}`} className="w-20" inputMode="decimal" value={p.zaehler}
                        disabled={p.direkt || !p.schluessel.trim()} onChange={(e) => aendern(p.schluesselId, { zaehler: e.target.value })} /></td>
                      <td className={zelle}><Eingabe aria-label={`Nenner Position ${nr}`} className="w-24" inputMode="decimal" value={p.nenner}
                        disabled={p.direkt || !p.schluessel.trim()} onChange={(e) => aendern(p.schluesselId, { nenner: e.target.value })} /></td>
                      <td className={zelle}><BetragEingabe aria-label={`Anteil Position ${nr}`} className="w-28" value={p.direkt ? "" : p.anteil} disabled={p.direkt}
                        placeholder={berechnet !== null && (p.direkt || !p.anteil.trim()) ? betragAlsText(berechnet) : ""}
                        onChange={(e) => aendern(p.schluesselId, { anteil: e.target.value })} /></td>
                      <td className={`${zelle} text-center`}><input type="checkbox" aria-label={`Umlagefähig Position ${nr}`} checked={p.umlagefaehig}
                        disabled={!!p.kategorie && !umlegbar(p.kategorie)} onChange={(e) => aendern(p.schluesselId, { umlagefaehig: e.target.checked })} /></td>
                      <td className={zelle}><Eingabe aria-label={`Belegstelle Position ${nr}`} className="w-24" maxLength={500} value={p.belegstelle}
                        placeholder={`Pos. ${nr}`} onChange={(e) => aendern(p.schluesselId, { belegstelle: e.target.value })} /></td>
                      <td className={zelle}><Button groesse="klein" variante="leise" aria-label={`Position ${nr} entfernen`} disabled={positionen.length === 1}
                        onClick={() => setPositionen((alt) => alt.filter((x) => x.schluesselId !== p.schluesselId))}>×</Button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Button className="self-start" groesse="klein" onClick={() => { setPositionen((alt) => [...alt, leerePos(naechste)]); setNaechste(naechste + 1); }}>
            Position hinzufügen
          </Button>
        </section>

        <dl className="m-0 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-[auto_auto]" aria-label="Ergebnis für die Einheit">
          <dt className="text-muted">Kosten der Einheit</dt><dd className="m-0"><Betrag wert={kosten} waehrung /></dd>
          <dt className="text-muted">davon umlagefähig</dt><dd className="m-0"><Betrag wert={umlagefaehig} waehrung /></dd>
          {zufuehrungZaehlt ? <><dt className="text-muted">+ Zuführung zur Rücklage</dt><dd className="m-0"><Betrag wert={zufuehrung ?? 0} waehrung /></dd></> : null}
          {vorschuesse !== null ? <><dt className="text-muted">− Hausgeld-Vorschüsse laut Plan</dt><dd className="m-0"><Betrag wert={vorschuesse} waehrung /></dd></> : null}
          <dt className="text-muted">= Abrechnungsspitze</dt>
          <dd className="m-0">{spitze !== null ? spitzeText(spitze) : "Für die Abrechnungsspitze die Hausgeld-Vorschüsse laut Plan eintragen."}</dd>
        </dl>
        {andereSpitze !== null ? <p className="m-0 text-[12.5px] text-muted" role="note">
          Vergleiche mit dem Ergebnis der Verwaltung: {zufuehrungZaehlt ? "Ohne" : "Mit"} Zuführung wäre es {spitzeText(andereSpitze)}.
          Passt das besser, {zufuehrungZaehlt ? "entferne" : "setze"} oben das Häkchen „Zuführung zählt zum Ergebnis“.
        </p> : null}

        {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : null}
        {speichern.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{speichern.error.message}</Hinweis> : null}
        {dokFehler ? <FehlerAnzeige fehler={dokFehler} /> : null}
        <div className="flex justify-end">
          {/* Ohne die Kostenarten sind die Auswahlfelder leer, und der Browser hielte das Speichern an. */}
          <Button type="submit" variante="primaer" disabled={speichern.isPending || kategorien.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}

function jahrVoraus(): number {
  // Vorschlag: das zuletzt abgelaufene Kalenderjahr, die Abrechnung kommt meist im Folgejahr.
  return Number(heute().slice(0, 4)) - 1;
}
