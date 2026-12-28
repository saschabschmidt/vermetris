import { Link, useLocation } from "react-router-dom";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ausgleichText, saldoText, umfangText, useBetriebskosten, useBetriebskostenAendern, useBetriebskostenVorauszahlungsvorschlag } from "../api/betriebskosten";
import type { AusgleichIn, BetriebskostenAbrechnung, BetriebskostenFassung, FassungIn } from "../api/betriebskosten";
import { dateiUrl, useDokumente } from "../api/dokumente";
import BelegAuswahl from "./BelegAuswahl";
import BerechnungsDialog, { BerechnungErgebnis } from "./BetriebskostenErstellen";
import { useEigentuemer } from "../api/eigentum";
import { useMietkonto } from "../api/mietkonto";
import { einheitName, useKonditionen, useZahlungenDesVertrags } from "../api/stammdaten";
import type { Einheit, Mietvertrag } from "../api/stammdaten";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Laden, Panel, formatEUR } from "../design";
import { vorauszahlungAusSumme, vorauszahlungsRahmen, weitereAlsAenderung } from "../lib/vorauszahlung";
import type { WeitereKosten } from "../lib/vorauszahlung";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import VorauszahlungVorschlag, { DirekteKosten } from "./VorauszahlungVorschlag";

const rollen = {
  anschreiben_id: "Anschreiben",
  abrechnung_dokument_id: "Abrechnung",
  heizkosten_id: "Heizkostenabrechnung",
  zugangsnachweis_id: "Zugangsnachweis",
  glasfaser_beleg_id: "Glasfaserbeleg",
} as const;
type BelegRolle = keyof typeof rollen;
const belegRollen = Object.keys(rollen) as BelegRolle[];
const glasfaserRolle = "glasfaser_beleg_id";
const glasfaserDatumsfelder = { errichtet_am: "Anlage errichtet am", erhebung_von: "Erhebung ab", erhebung_bis: "Erhebung bis" } as const;
const glasfaserPrueffelder = { schon_umgelegt: "Umlage für dieselbe Maßnahme", modernisierungserhoehung: "Modernisierungsmieterhöhung für dieselbe Maßnahme", freie_anbieterwahl: "Freie Anbieterwahl" } as const;
const periodenFelder = {
  abrechnungsdatum: "Ausgestellt am", versandt_am: "Versandt am", zugegangen_am: "Zugegangen am", faellig_am: "Fällig am",
  nutzung_von: "Nutzung von", nutzung_bis: "Nutzung bis",
} as const;

function FassungFormular({ vertrag, einheiten, a, schliessen, korrektur = false, nachSpeichern }: {
  vertrag: Mietvertrag; einheiten: Einheit[]; a?: BetriebskostenAbrechnung; schliessen: () => void;
  /** Korrektur nach nachgebuchten Vorauszahlungen: Betrag aus dem Mietkonto, Grund vorbelegt. */
  korrektur?: boolean; nachSpeichern?: (neu: BetriebskostenAbrechnung) => void;
}) {
  const vorher = a?.fassungen.at(-1);
  const berechnet = Boolean(vorher?.berechnung);
  const eigentuemer = useEigentuemer();
  const dateien = useDokumente("mietvertrag", vertrag.id);
  const speichern = useBetriebskostenAendern();
  const [belege, setBelege] = useState<Partial<Record<BelegRolle, number | null>>>(() =>
    Object.fromEntries(belegRollen.map((rolle) => [rolle, vorher?.[rolle] ?? null])));
  const [glasfaser, setGlasfaser] = useState(!!vorher?.glasfaser);
  const [eingabefehler, setEingabefehler] = useState("");
  const jahr = Number(heute().slice(0, 4)) - 1;
  const [zeitraum, setZeitraum] = useState({
    von: a?.von ?? `${jahr}-01-01`, bis: a?.bis ?? `${jahr}-12-31`,
    nutzung_von: vorher?.nutzung_von ?? "", nutzung_bis: vorher?.nutzung_bis ?? "",
    abrechnungsdatum: vorher?.abrechnungsdatum ?? "",
  });
  const [umfang, setUmfang] = useState<BetriebskostenAbrechnung["umfang"]>(a?.umfang ?? "gesamt");
  const [kostenText, setKostenText] = useState(betragAlsText(vorher?.kosten));
  const [vorauszahlungenManuell, setVorauszahlungenManuell] = useState<string | null>(
    vorher && !korrektur ? betragAlsText(vorher.vorauszahlungen) : null,
  );
  const vorschlag = useBetriebskostenVorauszahlungsvorschlag(vertrag.id, {
    von: zeitraum.von, bis: zeitraum.bis, umfang,
    nutzung_von: zeitraum.nutzung_von || undefined, nutzung_bis: zeitraum.nutzung_bis || undefined,
    abrechnungsdatum: zeitraum.abrechnungsdatum || undefined,
  }, !berechnet);
  const mietkontoBetrag = vorschlag.data?.betrag;
  const vorauszahlungenText = vorauszahlungenManuell ?? betragAlsText(mietkontoBetrag);
  const kosten = parseBetrag(kostenText);
  const vorauszahlungen = parseBetrag(vorauszahlungenText);
  const alteFassungOhneSummen = vorher && (vorher.kosten == null || vorher.vorauszahlungen == null);
  const alterSaldo = alteFassungOhneSummen
    && kostenText === betragAlsText(vorher.kosten) && vorauszahlungenText === betragAlsText(vorher.vorauszahlungen)
    ? vorher.saldo : null;
  const saldo = kosten !== null && kosten >= 0 && vorauszahlungen !== null && vorauszahlungen >= 0
    ? (Math.round(kosten * 100) - Math.round(vorauszahlungen * 100)) / 100 : alterSaldo;
  const einheitIds = vertrag.einheit_ids.length ? vertrag.einheit_ids : [vertrag.einheit_id];
  // Neue Vorauszahlung: Vorschlag aus dem Kostenanteil, nur wenn die Abrechnung alle Kosten umfasst
  const [vorschuss, setVorschuss] = useState({
    betrag: betragAlsText(vorher?.vorschuss_neu), ab: vorher?.vorschuss_ab ?? "", grund: vorher?.vorschuss_grund ?? "",
  });
  const [weitereKosten, setWeitereKosten] = useState<WeitereKosten[]>([]);
  const konditionen = useKonditionen(vertrag.id);
  const abrechnungen = useBetriebskosten(vertrag.id);
  const mietbeginn = vertrag.startdatum > zeitraum.von ? vertrag.startdatum : zeitraum.von;
  const mietende = vertrag.enddatum && vertrag.enddatum < zeitraum.bis ? vertrag.enddatum : zeitraum.bis;
  const anpassung = !berechnet && umfang === "gesamt" && kosten !== null && zeitraum.von && zeitraum.bis
    && (vertrag.nebenkosten_art ?? "vorauszahlung") === "vorauszahlung"
    ? vorauszahlungAusSumme(kosten, zeitraum.von, zeitraum.nutzung_von || mietbeginn, zeitraum.nutzung_bis || mietende,
      weitereAlsAenderung(weitereKosten)) : null;
  const rahmen = anpassung && konditionen.data && abrechnungen.data
    ? vorauszahlungsRahmen(vertrag, konditionen.data, abrechnungen.data, { id: a?.id, bis: zeitraum.bis }, heute()) : null;
  const anpassungOffen = anpassung && rahmen && !rahmen.entfaellt && rahmen.bisher !== anpassung.vorschlag;
  const datumSetzen = (feld: keyof typeof zeitraum, datum: string) => setZeitraum((alt) => ({ ...alt, [feld]: datum }));

  function absenden(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const wert = (feld: string) => String(form.get(feld) ?? "").trim();
    const text = (feld: string) => wert(feld) || null;
    const geld = (feld: string) => parseBetrag(wert(feld));
    const jaNein = (feld: string) => wert(feld) ? wert(feld) === "ja" : null;
    const geldzusaetze = ["vorschuss_neu", "betrag_jahr", "betrag_gesamt"];
    if ((!berechnet && saldo === null)
      || geldzusaetze.some((feld) => wert(feld) && (geld(feld) === null || geld(feld)! < 0))) {
      setEingabefehler("Bitte Kostenanteil, angerechnete Vorauszahlungen und weitere Beträge prüfen.");
      return;
    }
    const fassung: FassungIn = {
      ...belege,
      glasfaser_beleg_id: glasfaser ? belege[glasfaserRolle] : null,
      glasfaser: glasfaser ? {
        errichtet_am: text("errichtet_am"), erhebung_von: text("erhebung_von"), erhebung_bis: text("erhebung_bis"),
        schon_umgelegt: jaNein("schon_umgelegt"), modernisierungserhoehung: jaNein("modernisierungserhoehung"),
        freie_anbieterwahl: jaNein("freie_anbieterwahl"), betrag_jahr: geld("betrag_jahr"),
        betrag_gesamt: geld("betrag_gesamt"), nachweis: text("nachweis"),
      } : null,
      saldo: alterSaldo ?? undefined,
      kosten, vorauszahlungen,
      ...Object.fromEntries(Object.keys(periodenFelder).map((feld) => [feld, text(feld)])),
      nur_zahlungshistorie: form.has("nur_zahlungshistorie"),
      fehlende_belege: text("fehlende_belege"), pruefvermerk: text("pruefvermerk"),
      verspaetungsgrund: text("verspaetungsgrund"), korrekturgrund: text("korrekturgrund"),
      vermieter_id: Number(wert("vermieter_id")) || null, eigentumsuebergang: text("eigentumsuebergang"),
      vorschuss_neu: geld("vorschuss_neu"), vorschuss_ab: text("vorschuss_ab"), vorschuss_grund: text("vorschuss_grund"),
    };
    if (berechnet && vorher) {
      Object.assign(fassung, {
        saldo: vorher.saldo, kosten: vorher.kosten, vorauszahlungen: vorher.vorauszahlungen,
        nutzung_von: vorher.nutzung_von, nutzung_bis: vorher.nutzung_bis, abrechnungsdatum: vorher.abrechnungsdatum,
        vorschuss_neu: vorher.vorschuss_neu, vorschuss_ab: vorher.vorschuss_ab, vorschuss_grund: vorher.vorschuss_grund,
        pruefvermerk: fassung.pruefvermerk || vorher.pruefvermerk,
      });
    }
    setEingabefehler("");
    speichern.mutate(a ? { art: "fassung", id: a.id, body: fassung } : {
      art: "anlegen", vertragId: vertrag.id, body: { von: wert("von"), bis: wert("bis"), umfang,
        einheit_id: Number(wert("einheit_id")) || null, fassung },
    }, { onSuccess: (neu) => (nachSpeichern ? nachSpeichern(neu as BetriebskostenAbrechnung) : schliessen()) });
  }

  return (
    <Dialog offen titel={berechnet ? "Versand und Zugang erfassen" : korrektur ? "Abrechnung korrigieren" : a ? "Neue Abrechnungsfassung" : "Vorhandene Abrechnung erfassen"} beiSchliessen={schliessen} schliessenGesperrt={speichern.isPending}>
      <form className="flex flex-col gap-4" onSubmit={absenden}>
        {!a ? <div className="grid gap-2 sm:grid-cols-2">
          <Feld label="Abrechnungszeitraum von"><Eingabe name="von" type="date" required value={zeitraum.von} onChange={(e) => datumSetzen("von", e.target.value)} /></Feld>
          <Feld label="Abrechnungszeitraum bis"><Eingabe name="bis" type="date" required value={zeitraum.bis} onChange={(e) => datumSetzen("bis", e.target.value)} /></Feld>
          <Feld label="Kostenumfang">
            <Auswahl value={umfang} onChange={(e) => setUmfang(e.target.value as typeof umfang)}>
              {Object.entries(umfangText).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </Auswahl>
          </Feld>
          {einheitIds.length > 1 ? <Feld label="Einheit für die finanzielle Zuordnung">
            <Auswahl name="einheit_id" required defaultValue="">
              <option value="">Bitte wählen</option>
              {einheitIds.map((id) => <option key={id} value={id}>{einheitName(einheiten.find((einheit) => einheit.id === id))}</option>)}
            </Auswahl>
          </Feld> : null}
        </div> : <Feld label="Grund der neuen Fassung"><Eingabe name="korrekturgrund" required maxLength={2000}
          defaultValue={korrektur ? "Nachträglich gebuchte Vorauszahlungen eingerechnet." : undefined} /></Feld>}
        {korrektur ? <Hinweis art="info">Die angerechneten Vorauszahlungen sind mit dem Betrag aus dem Mietkonto vorbelegt.
          Prüfe ihn gegen die Abrechnung. Beim Speichern wird die neue Fassung gleich ins Mietkonto übernommen.</Hinweis> : null}
        <div className="grid gap-2 sm:grid-cols-2">
          {!berechnet && <>
            <Feld label="Kostenanteil laut Abrechnung (€)">
              <BetragEingabe name="kosten" required={!alteFassungOhneSummen} value={kostenText} onChange={(e) => setKostenText(e.target.value)} />
            </Feld>
            <Feld label="Angerechnete Vorauszahlungen (€)" hinweis="Bei Abweichungen den Betrag aus der Abrechnung eintragen.">
              <BetragEingabe name="vorauszahlungen" required={!alteFassungOhneSummen} value={vorauszahlungenText}
                onChange={(e) => setVorauszahlungenManuell(e.target.value)} />
            </Feld>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted sm:col-span-2" aria-live="polite">
              {vorschlag.isFetching && <span>Vorauszahlungen werden geladen …</span>}
              {mietkontoBetrag != null && <span>Dem Zeitraum zugeordnete Vorauszahlungen im Mietkonto <Betrag wert={mietkontoBetrag} waehrung /></span>}
              {mietkontoBetrag != null && vorauszahlungenManuell !== null && vorauszahlungen !== mietkontoBetrag &&
                <Button groesse="klein" variante="leise" onClick={() => setVorauszahlungenManuell(null)}>Betrag aus Mietkonto übernehmen</Button>}
              {vorschlag.isError && <span>Vorschlag aus dem Mietkonto nicht verfügbar. Bitte den Betrag laut Abrechnung eintragen.</span>}
              {vorschlag.data?.hinweis && <span>{vorschlag.data.hinweis}{mietkontoBetrag == null && " Bitte den Betrag laut Abrechnung eintragen."}</span>}
            </div>
            <output className="rounded-md border border-line px-3 py-2 text-sm font-medium sm:col-span-2" aria-label="Berechneter Saldo">
              {saldo === null ? "Der Saldo erscheint nach Eingabe beider Beträge."
                : <>{alterSaldo !== null ? "Bisheriger Originalsaldo · " : ""}{saldoText(saldo)} <Betrag wert={Math.abs(saldo)} waehrung /></>}
            </output>
          </>}
          {Object.entries(periodenFelder).filter(([feld]) => !berechnet || ["versandt_am", "zugegangen_am", "faellig_am"].includes(feld)).map(([feld, label]) =>
            <Feld key={feld} label={label}>
              {feld === "abrechnungsdatum" || feld === "nutzung_von" || feld === "nutzung_bis"
                ? <Eingabe name={feld} type="date" value={zeitraum[feld]} onChange={(e) => datumSetzen(feld, e.target.value)} />
                : <Eingabe name={feld} type="date" defaultValue={vorher?.[feld as keyof typeof periodenFelder] ?? ""} />}
            </Feld>)}
        </div>
        <fieldset className="m-0 grid gap-2 rounded-md border border-line p-3 sm:grid-cols-2">
          <legend>Unterlagen</legend>
          {dateien.isError ? <Hinweis art="fehler">{dateien.error.message}</Hinweis> : null}
          {belegRollen.filter((rolle) => berechnet ? rolle === "zugangsnachweis_id" : rolle !== glasfaserRolle).map((rolle) => <BelegAuswahl key={rolle} label={rollen[rolle]} wert={belege[rolle]}
            setzen={(id) => setBelege((auswahl) => ({ ...auswahl, [rolle]: id }))}
            dokumente={dateien.data ?? []} ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "betriebskosten" }} />)}
        </fieldset>
        {!berechnet && <details open={vorher?.vorschuss_neu != null} className="rounded-md border border-line p-3">
          <summary className="cursor-pointer text-sm font-medium">Anpassung der Vorauszahlung
            {anpassungOffen ? <span className="font-normal text-muted"> · Vorschlag {formatEUR(anpassung.vorschlag)} je Monat</span> : null}</summary>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {anpassung && rahmen ? <div className="sm:col-span-2"><VorauszahlungVorschlag vorschlag={anpassung} rahmen={rahmen}
              uebernommen={vorschuss.ab && parseBetrag(vorschuss.betrag) === anpassung.vorschlag ? vorschuss.ab : null}
              grundVeraltet={vorschuss.grund !== anpassung.grund} knopf="Vorschlag übernehmen"
              uebernehmen={() => setVorschuss({ betrag: betragAlsText(anpassung.vorschlag), ab: rahmen.ab, grund: anpassung.grund })}
              zuruecknehmen={() => setVorschuss({ betrag: "", ab: "", grund: "" })}>
              <DirekteKosten weitere={weitereKosten} setWeitere={setWeitereKosten} />
              <p className="m-0 text-[12.5px] text-muted">Grundlage ist der Kostenanteil laut Abrechnung (§ 560 Abs. 4 BGB). Die Anpassung musst du dem Mieter in Textform erklären;
                hinterlege das Schreiben oben als Anschreiben.</p>
            </VorauszahlungVorschlag></div> : null}
            <Feld label="Neue monatliche Vorauszahlung (€)"><BetragEingabe name="vorschuss_neu" value={vorschuss.betrag} onChange={(e) => setVorschuss({ ...vorschuss, betrag: e.target.value })} /></Feld>
            <Feld label="Neue Vorauszahlung ab"><Eingabe name="vorschuss_ab" type="date" value={vorschuss.ab} onChange={(e) => setVorschuss({ ...vorschuss, ab: e.target.value })} /></Feld>
            <Feld label="Grundlage der Anpassung"><Eingabe name="vorschuss_grund" maxLength={2000} value={vorschuss.grund} onChange={(e) => setVorschuss({ ...vorschuss, grund: e.target.value })} /></Feld>
          </div>
        </details>}
        <details open={!!(a?.zustaendigkeit?.klaerung || vorher?.pruefvermerk || vorher?.fehlende_belege || vorher?.verspaetungsgrund || vorher?.vermieter_id || vorher?.eigentumsuebergang)} className="rounded-md border border-line p-3">
          <summary className="cursor-pointer text-sm font-medium">Prüfvermerke und Eigentumswechsel</summary>
          {!berechnet && <label className="my-2 flex items-center gap-2">
            <input type="checkbox" name="nur_zahlungshistorie" defaultChecked={vorher?.nur_zahlungshistorie ?? false} />
            Belegte historische Zahlung erfassen, ohne offene Nachforderung
          </label>}
          {a?.zustaendigkeit?.klaerung ? <div className="mt-2"><Hinweis art="warnung">{a.zustaendigkeit.klaerung}</Hinweis></div> : null}
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {!berechnet && <Feld label="Grund für fehlende Altunterlagen"><Eingabe name="fehlende_belege" maxLength={2000} defaultValue={vorher?.fehlende_belege ?? ""} /></Feld>}
            <Feld label="Geprüfte Ausnahme bei verspätetem Zugang"><Eingabe name="verspaetungsgrund" maxLength={2000} defaultValue={vorher?.verspaetungsgrund ?? ""} /></Feld>
            <Feld label="Zuständiger Vermieter" hinweis="Nur nötig, wenn er sich nicht aus den Eigentumsdaten ergibt.">
              <Auswahl name="vermieter_id" defaultValue={vorher?.vermieter_id ?? ""}>
                <option value="">Laut Eigentumsdaten</option>
                {(eigentuemer.data ?? []).map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
              </Auswahl>
            </Feld>
            <Feld label="Eigentumsübergang am" hinweis="Nur nötig, wenn das Grundbuch später geändert wurde als bei den Eigentumsdaten erfasst."><Eingabe name="eigentumsuebergang" type="date" defaultValue={vorher?.eigentumsuebergang ?? ""} /></Feld>
            <div className="sm:col-span-2"><Feld label="Prüfvermerk" hinweis="Zum Beispiel zur Ablösung offener Vorauszahlungen, zum zuständigen Vermieter, zu Glasfaser oder zu Heiz- und CO₂-Kosten.">
              <Eingabe name="pruefvermerk" maxLength={2000} defaultValue={vorher?.pruefvermerk ?? ""} />
            </Feld></div>
          </div>
        </details>
        {!berechnet && <details open={!!vorher?.glasfaser} className="rounded-md border border-line p-3">
          <summary className="cursor-pointer text-sm font-medium">Glasfaserbereitstellungsentgelt am Beleg prüfen</summary>
          <label className="my-2 flex items-center gap-2">
            <input type="checkbox" checked={glasfaser} onChange={(e) => setGlasfaser(e.target.checked)} />
            Die Abrechnung enthält ein Glasfaserbereitstellungsentgelt
          </label>
          {glasfaser ? <div className="grid gap-2 sm:grid-cols-2">
            <BelegAuswahl label={rollen[glasfaserRolle]} wert={belege[glasfaserRolle]} dokumente={dateien.data ?? []}
              ziel={{ typ: "mietvertrag", id: vertrag.id, kategorie: "betriebskosten" }} setzen={(id) => setBelege((auswahl) => ({ ...auswahl, [glasfaserRolle]: id }))} />
            {Object.entries(glasfaserDatumsfelder).map(([feld, label]) => <Feld key={feld} label={label}>
              <Eingabe name={feld} type="date" defaultValue={vorher?.glasfaser?.[feld as keyof typeof glasfaserDatumsfelder] ?? ""} />
            </Feld>)}
            <Feld label="Jahresbetrag je Wohnung (€)"><BetragEingabe name="betrag_jahr" defaultValue={betragAlsText(vorher?.glasfaser?.betrag_jahr == null ? null : Number(vorher.glasfaser.betrag_jahr))} /></Feld>
            <Feld label="Gesamtbetrag je Wohnung (€)"><BetragEingabe name="betrag_gesamt" defaultValue={betragAlsText(vorher?.glasfaser?.betrag_gesamt == null ? null : Number(vorher.glasfaser.betrag_gesamt))} /></Feld>
            {Object.entries(glasfaserPrueffelder).map(([feld, label]) => {
              const bekannt = vorher?.glasfaser?.[feld as keyof typeof glasfaserPrueffelder];
              return <Feld key={feld} label={label}><Auswahl name={feld} defaultValue={bekannt == null ? "" : bekannt ? "ja" : "nein"}>
                <option value="">Offen</option><option value="ja">Ja</option><option value="nein">Nein</option>
              </Auswahl></Feld>;
            })}
            <Feld label="Belegte Angaben zur Maßnahme"><Eingabe name="nachweis" maxLength={2000} defaultValue={vorher?.glasfaser?.nachweis ?? ""} /></Feld>
          </div> : null}
        </details>}
        {eingabefehler || speichern.isError ? <Hinweis art="fehler">{eingabefehler || speichern.error?.message}</Hinweis> : null}
        <div className="flex justify-end gap-2"><Button onClick={schliessen} disabled={speichern.isPending}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={speichern.isPending}>Fassung speichern</Button></div>
      </form>
    </Dialog>
  );
}

function UebernahmeDialog({ a, schliessen, vermieterEintragen }: {
  a: BetriebskostenAbrechnung; schliessen: () => void; vermieterEintragen: () => void;
}) {
  const buchen = useBetriebskostenAendern();
  const fassung = a.fassungen.at(-1)!;
  const zustaendigkeit = a.zustaendigkeit;
  const [betraege, setBetraege] = useState(() => Object.fromEntries(a.abloesbar.map((f) => [f.id, a.umfang === "gesamt" ? betragAlsText(f.betrag) : ""])));
  const fehler = a.abloesbar.some((f) => {
    const wert = parseBetrag(betraege[f.id]);
    return wert === null ? !!betraege[f.id].trim() : wert < 0 || wert > f.betrag;
  });
  return (
    <Dialog offen titel="Abrechnung ins Mietkonto übernehmen" beiSchliessen={schliessen} schliessenGesperrt={buchen.isPending}>
      <form className="flex flex-col gap-3" onSubmit={(e) => {
        e.preventDefault();
        if (fehler) return;
        const abloesungen = a.abloesbar.flatMap((f) => {
          const betrag = parseBetrag(betraege[f.id]) ?? 0;
          return betrag ? [{ forderung_id: f.id, betrag }] : [];
        });
        buchen.mutate({ art: "uebernehmen", id: a.id, body: { fassung_id: fassung.id, abloesungen } }, { onSuccess: schliessen });
      }}>
        <p className="m-0 text-sm">Fassung {fassung.nummer} · {saldoText(fassung.saldo)} <Betrag wert={Math.abs(fassung.saldo)} waehrung /></p>
        {fassung.nur_zahlungshistorie ? <Hinweis art="warnung">Es können nur belegte Zahlungseingänge gebucht werden. Es entsteht kein offener Nachforderungsposten.</Hinweis> : null}
        {zustaendigkeit?.klaerung ? <Hinweis art="warnung" titel="Wer rechnet ab?">
          {zustaendigkeit.klaerung}
          <span className="mt-2 block"><Button groesse="klein" onClick={vermieterEintragen}>Vermieter eintragen</Button></span>
        </Hinweis> : zustaendigkeit?.vermieter.length ? <p className="m-0 text-sm">
          Zuständiger Vermieter: {zustaendigkeit.vermieter.join(" und ")}
        </p> : null}
        {zustaendigkeit?.hinweis && !zustaendigkeit.klaerung ? <Hinweis>{zustaendigkeit.hinweis}</Hinweis> : null}
        {a.abloesbar.length > 0 ? <>
          <p className="m-0 text-sm">Prüfe die offenen Vorauszahlungen, die diese Abrechnung ablöst. Teilbeträge brauchen einen Prüfvermerk in der Fassung.</p>
          <div className="grid max-h-60 gap-2 overflow-auto sm:grid-cols-2">
            {a.abloesbar.map((f) => <Feld key={f.id} label={`Ablösen ${f.von} bis ${f.bis}`} hinweis={`Offen ${betragAlsText(f.betrag)} €`}>
              <BetragEingabe value={betraege[f.id]} onChange={(e) => setBetraege({ ...betraege, [f.id]: e.target.value })} />
            </Feld>)}
          </div>
        </> : null}
        {buchen.isError ? <Hinweis art="fehler">{buchen.error.message}</Hinweis> : null}
        <Button className="self-end" type="submit" variante="primaer" disabled={fehler || buchen.isPending || !!zustaendigkeit?.klaerung}>Im Mietkonto übernehmen</Button>
      </form>
    </Dialog>
  );
}

function AusgleichDialog({ a, schliessen }: { a: BetriebskostenAbrechnung; schliessen: () => void }) {
  const buchen = useBetriebskostenAendern();
  const konto = useMietkonto(a.mietvertrag_id);
  const zahlungen = useZahlungenDesVertrags(a.mietvertrag_id);
  const dateien = useDokumente("mietvertrag", a.mietvertrag_id);
  const historisch = a.fassungen.find((f) => f.id === a.wirksame_fassung_id)?.nur_zahlungshistorie === true;
  const [art, setArt] = useState<AusgleichIn["art"]>(a.eingang_buchbar > 0 ? "nachzahlung" : "erstattung");
  const maximum = art === "nachzahlung" ? a.eingang_buchbar : Math.abs(a.offen ?? 0);
  const [datum, setDatum] = useState(heute());
  const [zahlung, setZahlung] = useState<number | null>(null);
  const [beleg, setBeleg] = useState<number | null>(null);
  const [betrag, setBetrag] = useState(historisch ? "" : betragAlsText(maximum));
  const anzurechnen = parseBetrag(betrag) ?? 0;
  const mietzahlungen = (konto.data?.zahlungen ?? []).filter((z) =>
    z.mietvertrag_id === a.mietvertrag_id && z.rest > 0 && z.art === "miete");
  const sonstigeZahlungen = (zahlungen.data ?? []).filter((z) => z.art === "sonstiges" && z.status === "bezahlt"
    && z.betrag > 0 && z.betrag <= a.eingang_buchbar).map((z) => ({ ...z, rest: z.betrag }));
  const vorhandeneZahlungen = [...mietzahlungen, ...sonstigeZahlungen];
  return (
    <Dialog offen titel="Abrechnung ausgleichen" beiSchliessen={schliessen} schliessenGesperrt={buchen.isPending}>
      <form className="flex flex-col gap-3" onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        buchen.mutate({ art: "ausgleich", id: a.id, body: {
          art, datum, betrag: anzurechnen, zahlung_id: zahlung, beleg_id: beleg,
          notiz: String(form.get("notiz") ?? "").trim() || null,
          gegen_forderung_id: Number(form.get("forderung")) || null,
          aufrechnungslage_am: String(form.get("aufrechnungslage_am") ?? "") || null,
        } }, { onSuccess: schliessen });
      }}>
        {art !== "nachzahlung" ? <Feld label="Art des Ausgleichs"><Auswahl value={art} onChange={(e) => setArt(e.target.value as AusgleichIn["art"])}>
          <option value="erstattung">Guthaben auszahlen</option><option value="aufrechnung">Guthaben aufrechnen</option>
        </Auswahl></Feld> : <Feld label="Vorhandene Zahlung verwenden">
          <Auswahl value={zahlung ?? ""} onChange={(e) => {
            const z = vorhandeneZahlungen.find((p) => p.id === Number(e.target.value));
            setZahlung(z?.id ?? null);
            if (z) { setDatum(z.datum); setBetrag(betragAlsText(Math.min(z.rest, a.eingang_buchbar))); }
          }}>
            <option value="">Neue Nachzahlung buchen</option>
            {vorhandeneZahlungen.map((z) => <option key={z.id} value={z.id}>{z.datum} · {betragAlsText(z.rest)} € verfügbar</option>)}
          </Auswahl>
        </Feld>}
        <Feld label={art === "aufrechnung" ? "Wirksame Aufrechnung am" : "Tatsächliches Zahlungsdatum"}>
          <Eingabe type="date" max={heute()} value={datum} required readOnly={zahlung !== null} onChange={(e) => setDatum(e.target.value)} />
        </Feld>
        <Feld label="Betrag (€)"><BetragEingabe required value={betrag} onChange={(e) => setBetrag(e.target.value)} /></Feld>
        {art === "aufrechnung" ? <>
          <Feld label="Gegenforderung"><Auswahl name="forderung" required defaultValue="">
            <option value="">Bitte wählen</option>
            {(konto.data?.forderungen ?? []).filter((f) => f.offen > 0 && f.typ !== "anfangssaldo")
              .map((f) => <option key={f.id} value={f.id}>{f.bezeichnung} · {f.monat} · {betragAlsText(f.offen)} € offen</option>)}
          </Auswahl></Feld>
          <Feld label="Aufrechnungslage seit"><Eingabe name="aufrechnungslage_am" type="date" max={datum} /></Feld>
        </> : null}
        <BelegAuswahl label={art === "aufrechnung" ? "Nachweis der Aufrechnung" : "Zahlungsbeleg"} wert={beleg} setzen={setBeleg}
          dokumente={dateien.data ?? []} ziel={{ typ: "mietvertrag", id: a.mietvertrag_id, kategorie: "betriebskosten" }} />
        <Feld label={art === "aufrechnung" ? "Geprüfte Grundlage" : "Buchungsnotiz"}>
          <Eingabe name="notiz" required={art === "aufrechnung"} maxLength={2000} />
        </Feld>
        {buchen.isError ? <Hinweis art="fehler">{buchen.error.message}</Hinweis> : null}
        <Button className="self-end" type="submit" variante="primaer" disabled={buchen.isPending || anzurechnen <= 0 || anzurechnen > maximum || (art === "aufrechnung" && !beleg) || (historisch && art === "nachzahlung" && !beleg && !zahlung)}>
          {zahlung ? "Zahlung zuordnen" : "Ausgleich buchen"}
        </Button>
      </form>
    </Dialog>
  );
}

function BelegLinks({ fassung }: { fassung: BetriebskostenFassung }) {
  return <div className="flex flex-wrap gap-x-3 gap-y-1">
    {belegRollen.map((rolle) => {
      const id = fassung[rolle];
      return id ? <a key={rolle} href={dateiUrl(id)} target="_blank" rel="noreferrer" className="text-accent-text underline">{rollen[rolle]}</a> : null;
    })}
  </div>;
}

function AbrechnungsZeile({ a, vertrag, einheiten }: { a: BetriebskostenAbrechnung; vertrag: Mietvertrag; einheiten: Einheit[] }) {
  const [dialog, setDialog] = useState<"berechnen" | "fassung" | "korrektur" | "uebernehmen" | "ausgleich" | "vorauszahlung" | number | null>(null);
  const aendern = useBetriebskostenAendern();
  const { hash } = useLocation();
  const anker = `betriebskosten-${a.id}`;
  useEffect(() => {
    if (hash === `#${anker}`) document.getElementById(anker)?.scrollIntoView({ block: "nearest" });
  }, [anker, hash]);
  const titeltilgung = a.titeltilgungen.reduce((summe, t) => summe + t.betrag, 0);
  const letzte = a.fassungen.at(-1)!;
  const wirksam = a.fassungen.find((f) => f.id === a.wirksame_fassung_id);
  const schliessen = () => { setDialog(null); aendern.reset(); };

  return (
    <article id={anker} className="flex flex-col gap-2 rounded-lg border border-line p-3 text-sm">
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <h3 className="m-0 font-semibold"><Datum iso={a.von} /> bis <Datum iso={a.bis} /> · {umfangText[a.umfang]}</h3>
          <span className="text-muted">Zugangsfrist <Datum iso={a.frist_am} />{a.einwendungsfrist_am ? <> · Einwendungsfrist <Datum iso={a.einwendungsfrist_am} /></> : null}</span>
          {a.offen !== null ? <span className={a.offen !== 0 ? "font-medium" : "text-muted"}>{wirksam?.nur_zahlungshistorie && a.offen === 0 ? "Zahlungshistorie" : saldoText(a.offen)}{a.offen !== 0 ? <> offen <Betrag wert={Math.abs(a.offen)} waehrung /></> : null}
            {a.offen === 0 && !wirksam?.nur_zahlungshistorie && titeltilgung > 0 &&
              <> · davon <Betrag wert={titeltilgung} waehrung /> über Mahnvorgang</>}</span>
            : <span className="text-muted">Entwurf · {saldoText(letzte.saldo)} <Betrag wert={Math.abs(letzte.saldo)} waehrung /></span>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button groesse="klein" onClick={() => setDialog("fassung")}>{letzte.berechnung ? "Versand und Zugang erfassen" : "Neue Fassung"}</Button>
          {letzte.berechnung && <Button groesse="klein" onClick={() => setDialog("berechnen")}>Neu berechnen</Button>}
          {!letzte.uebernommen_am ? <Button groesse="klein" variante="primaer" onClick={() => setDialog("uebernehmen")}>Fassung übernehmen</Button> : null}
          {a.offen || a.eingang_buchbar > 0 ? <Button groesse="klein" variante="primaer" onClick={() => setDialog("ausgleich")}>
            {wirksam?.nur_zahlungshistorie && a.offen === 0 ? "Historische Zahlung erfassen" : "Ausgleich erfassen"}
          </Button> : null}
          {wirksam?.vorschuss_neu != null && !wirksam.kondition_id ? <Button groesse="klein" onClick={() => setDialog("vorauszahlung")}>Vorauszahlung übernehmen</Button> : null}
        </div>
      </header>
      {a.hinweise.map((hinweis) => <Hinweis key={hinweis} art="warnung">{hinweis}</Hinweis>)}
      {a.saldo_veraltet ? (
        <Hinweis art="warnung">
          Betriebskostenabrechnung {a.saldo_veraltet.jahr}: Seit der Übernahme wurden Vorauszahlungen von {formatEUR(a.saldo_veraltet.betrag)} nachträglich zugeordnet – Saldo veraltet.{" "}
          {letzte.berechnung ? <Button groesse="klein" variante="leise" onClick={() => setDialog("berechnen")}>Neu berechnen</Button>
            : <Button groesse="klein" variante="leise" onClick={() => setDialog("korrektur")}>Korrigieren</Button>}
        </Hinweis>
      ) : null}
      {wirksam?.kondition_id ? <span>Vorauszahlung <Betrag wert={wirksam.vorschuss_neu} waehrung /> ab <Datum iso={wirksam.vorschuss_ab} /> übernommen</span> : null}
      <details>
        <summary className="cursor-pointer">Fassungen und Belege ({a.fassungen.length})</summary>
        <ul className="m-0 list-none p-0">
          {[...a.fassungen].reverse().map((f) => <li key={f.id} className="flex flex-col gap-1 border-t border-line-soft py-1">
            <span>Fassung {f.nummer} · {f.id === wirksam?.id ? "wirksam" : f.uebernommen_am ? "ersetzt" : "Entwurf"}
              {" · "}{saldoText(f.saldo)} <Betrag wert={Math.abs(f.saldo)} waehrung />{f.korrekturgrund ? ` · ${f.korrekturgrund}` : ""}</span>
            {f.zugegangen_am || f.faellig_am ? <span className="text-muted">{f.zugegangen_am ? <>Zugang <Datum iso={f.zugegangen_am} /> </> : null}
              {f.faellig_am ? <>Fälligkeit <Datum iso={f.faellig_am} /></> : null}</span> : null}
            <BelegLinks fassung={f} />
            {f.berechnung && <details>
              <summary>Berechnungsgrundlagen</summary>
              <BerechnungErgebnis ergebnis={f.berechnung.ergebnis} />
              <p>Umlagegrundlage: {f.berechnung.eingabe.umlagegrundlage}</p>
              {f.berechnung.eingabe.waerme_pruefung && <p>Heizkostenprüfung: {f.berechnung.eingabe.waerme_pruefung}</p>}
              <p>Abgleich der Vorauszahlungen: {f.berechnung.eingabe.zahlungsabgleich}</p>
            </details>}
          </li>)}
        </ul>
      </details>
      {a.ausgleiche.length > 0 || a.titeltilgungen.length > 0 ? <details open>
        <summary className="cursor-pointer">Ausgleiche ({a.ausgleiche.length})</summary>
        <ul className="m-0 list-none p-0">
          {a.ausgleiche.map((z) => <li key={z.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft py-1">
            <span><Datum iso={z.datum} /> · {ausgleichText[z.art] ?? z.art} <Betrag wert={z.betrag} waehrung />
              {z.storniert_am ? ` · storniert: ${z.storno_grund}` : ""}</span>
            {z.beleg_id ? <a href={dateiUrl(z.beleg_id)} target="_blank" rel="noreferrer" className="text-accent-text underline">Beleg</a> : null}
            {!z.storniert_am ? <Button groesse="klein" variante="leise" onClick={() => setDialog(z.id)}>Stornieren</Button> : null}
          </li>)}
        </ul>
        <ul className="m-0 list-none p-0">
          {a.titeltilgungen.map(t => <li key={t.vorgang_id} className="border-t border-line-soft py-1">
            Über Mahnvorgang <Link className="text-accent-text underline" to={`/mahnwesen/vorgaenge/${t.vorgang_id}`}>„{t.bezeichnung}“</Link> getilgt:{" "}
            <Betrag wert={t.betrag} waehrung /> (zuletzt am <Datum iso={t.zuletzt_am} />)
          </li>)}
        </ul>
      </details> : null}
      {dialog === "berechnen" && <BerechnungsDialog a={a} vertrag={vertrag} einheiten={einheiten} schliessen={schliessen} />}
      {dialog === "fassung" ? <FassungFormular vertrag={vertrag} einheiten={einheiten} a={a} schliessen={schliessen} /> : null}
      {dialog === "korrektur" ? <FassungFormular vertrag={vertrag} einheiten={einheiten} a={a} schliessen={schliessen}
        korrektur nachSpeichern={(neu) => {
          // Korrektur in einem Schritt: neue Fassung gleich übernehmen und dabei – wie die
          // Vorbelegung des Übernahmedialogs – alle offenen Vorauszahlungen ablösen. Nur bei
          // Teilumfang oder Fehler bleibt der Dialog zur Auswahl.
          const fassung = neu.fassungen.at(-1)!;
          if (neu.umfang !== "gesamt") { setDialog("uebernehmen"); return; }
          setDialog(null);
          aendern.reset();
          aendern.mutate({ art: "uebernehmen", id: neu.id, body: {
            fassung_id: fassung.id, abloesungen: neu.abloesbar.map((f) => ({ forderung_id: f.id, betrag: f.betrag })),
          } }, { onError: () => setDialog("uebernehmen") });
        }} /> : null}
      {/* Nach einer Korrektur erst öffnen, wenn die neue Fassung geladen ist */}
      {dialog === "uebernehmen" && !letzte.uebernommen_am ? <UebernahmeDialog key={letzte.id} a={a} schliessen={schliessen}
        vermieterEintragen={() => setDialog("fassung")} /> : null}
      {dialog === "ausgleich" ? <AusgleichDialog a={a} schliessen={schliessen} /> : null}
      {dialog === "vorauszahlung" && wirksam ? <Dialog offen titel="Vorauszahlung übernehmen" beiSchliessen={schliessen} schliessenGesperrt={aendern.isPending}>
        <p className="text-sm">Neue monatliche Vorauszahlung <Betrag wert={wirksam.vorschuss_neu} waehrung /> ab <Datum iso={wirksam.vorschuss_ab} />.</p>
        {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
        <Button variante="primaer" disabled={aendern.isPending} onClick={() => aendern.mutate({
          art: "vorauszahlung", id: a.id, body: { fassung_id: wirksam.id },
        }, { onSuccess: schliessen })}>Als Kondition speichern</Button>
      </Dialog> : null}
      {typeof dialog === "number" ? <Dialog offen titel="Ausgleich stornieren" beiSchliessen={schliessen} schliessenGesperrt={aendern.isPending}>
        <form className="flex flex-col gap-3" onSubmit={(e) => {
          e.preventDefault();
          const grund = String(new FormData(e.currentTarget).get("grund") ?? "").trim();
          aendern.mutate({ art: "storno", id: dialog, body: { grund } }, { onSuccess: schliessen });
        }}>
          <Feld label="Stornogrund"><Eingabe name="grund" minLength={5} required maxLength={2000} /></Feld>
          {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
          <Button type="submit" className="self-end" disabled={aendern.isPending}>Ausgleich stornieren</Button>
        </form>
      </Dialog> : null}
    </article>
  );
}

export function BetriebskostenBereich({ vertrag, einheiten }: { vertrag: Mietvertrag; einheiten: Einheit[] }) {
  const abrechnungen = useBetriebskosten(vertrag.id);
  const [neu, setNeu] = useState<"erfassen" | "erstellen" | null>(null);
  return (
    <Panel titel="Betriebskostenabrechnungen" aktionen={<div className="flex flex-wrap gap-2">
      <Button groesse="klein" onClick={() => setNeu("erfassen")}>Abrechnung erfassen</Button>
      {(vertrag.nebenkosten_art ?? "vorauszahlung") === "vorauszahlung" && <Button groesse="klein" onClick={() => setNeu("erstellen")}>Abrechnung erstellen</Button>}
    </div>}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        {abrechnungen.isPending ? <Laden /> : null}
        {abrechnungen.isError ? <Hinweis art="fehler">{abrechnungen.error.message}</Hinweis> : null}
        {abrechnungen.data?.length === 0 ? <p className="m-0 text-sm text-muted">Für diesen Vertrag ist noch keine Abrechnung erfasst.</p> : null}
        {abrechnungen.data?.map((a) => <AbrechnungsZeile key={a.id} a={a} vertrag={vertrag} einheiten={einheiten} />)}
      </div>
      {neu === "erfassen" && <FassungFormular vertrag={vertrag} einheiten={einheiten} schliessen={() => setNeu(null)} />}
      {neu === "erstellen" && <BerechnungsDialog vertrag={vertrag} einheiten={einheiten} schliessen={() => setNeu(null)} />}
    </Panel>
  );
}
