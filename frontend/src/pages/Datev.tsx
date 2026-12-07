import { useState } from "react";
import { Link } from "react-router-dom";
import { useBankkonten } from "../api/bank";
import { datevHerunterladen, useDatevVorschau } from "../api/datev";
import type { DatevPosten, DatevPrueffall } from "../api/datev";
import { ApiFehler } from "../api/client";
import { Auswahl, Betrag, Button, Datum, Eingabe, Feld, FehlerAnzeige, Hinweis, Kennzahl, Laden, Leer, Panel, SeitenKopf, Tabelle } from "../design";
import type { Spalte } from "../design";

type Profil = {
  beraternummer: string;
  mandantennummer: string;
  sachkontenlaenge: number;
  bankkonto: string;
  gegenkonten: Record<string, string>;
};

const LEER: Profil = { beraternummer: "", mandantennummer: "", sachkontenlaenge: 4, bankkonto: "", gegenkonten: {} };
const BEISPIEL: Profil = {
  beraternummer: "9999999", mandantennummer: "99999", sachkontenlaenge: 4,
  bankkonto: "1800", gegenkonten: { miete: "8001", betriebskosten: "8002", "ausgabe:instandhaltung": "5001" },
};
const ZEILEN_JE_SEITE = 12;
const MONATSFORMAT = new Intl.DateTimeFormat("de-DE", { month: "long", timeZone: "UTC" });
const MONATE = Array.from({ length: 12 }, (_, i) => ({
  nummer: String(i + 1).padStart(2, "0"),
  name: MONATSFORMAT.format(new Date(Date.UTC(2026, i, 1))),
}));
const JAHRE = Array.from({ length: 100 }, (_, i) => 2099 - i);

function letzterMonat() {
  const heute = new Date();
  const monat = new Date(heute.getFullYear(), heute.getMonth() - 1, 1);
  return [monat.getFullYear(), String(monat.getMonth() + 1).padStart(2, "0")].join("-");
}

function DatevTabelle<T extends { referenz: string }>({ zeilen, spalten }: { zeilen: T[]; spalten: Spalte<T>[] }) {
  const [seite, setSeite] = useState(0);
  const anfang = seite * ZEILEN_JE_SEITE;
  const ende = Math.min(anfang + ZEILEN_JE_SEITE, zeilen.length);
  return <>
    <Tabelle zeilen={zeilen.slice(anfang, ende)} spalten={spalten} schluessel={(z) => z.referenz} mindestbreite={590} />
    {zeilen.length > ZEILEN_JE_SEITE ? (
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs text-muted">
        <span>{anfang + 1}–{ende} von {zeilen.length}</span>
        <div className="flex gap-2">
          <Button variante="leise" groesse="klein" disabled={!seite} onClick={() => setSeite(seite - 1)}>Zurück</Button>
          <Button variante="leise" groesse="klein" disabled={ende === zeilen.length} onClick={() => setSeite(seite + 1)}>Weiter</Button>
        </div>
      </div>
    ) : null}
  </>;
}

const pruefspalten: Spalte<DatevPrueffall>[] = [
  { kopf: "Bankdatum", breite: "112px", zelle: (z) => <Datum iso={z.datum} /> },
  { kopf: "Prüfgrund", breite: "minmax(200px, 1fr)", zelle: (z) => z.grund },
  { kopf: "Bezug", breite: "100px", zelle: (z) => <span className="font-mono text-xs">{z.referenz}</span> },
  { kopf: "Betrag", breite: "120px", rechts: true, zelle: (z) => <Betrag wert={z.betrag === null ? null : Number(z.betrag)} waehrung /> },
];

function kontonummer(wert: string, laenge: number) {
  return /^[0-9]+$/.test(wert) && Number(wert) > 0 && wert.length <= laenge;
}

export default function Datev() {
  const konten = useBankkonten();
  const [beispiel, setBeispiel] = useState(false);
  const [bankkonto, setBankkonto] = useState<number | null>(null);
  const [monat, setMonat] = useState(letzterMonat);
  const [beispielMonat, setBeispielMonat] = useState("2026-10");
  const [profile, setProfile] = useState<Record<string, Profil>>({});
  const [bestaetigterStand, setBestaetigterStand] = useState("");
  const [laedt, setLaedt] = useState(false);
  const [dateifehler, setDateifehler] = useState<{ stand: string; meldung: string }>();

  const gewaehlt = konten.data?.find((k) => k.id === bankkonto) ?? konten.data?.find((k) => k.aktiv) ?? konten.data?.[0];
  const bankkontoId = gewaehlt?.id ?? null;
  const schluessel = beispiel ? "beispiel" : String(bankkontoId);
  const auswahlMonat = beispiel ? beispielMonat : monat;
  const monatAendern = beispiel ? setBeispielMonat : setMonat;
  const [buchungsjahr, monatsnummer] = auswahlMonat.split("-");
  const profil = profile[schluessel] ?? (beispiel ? BEISPIEL : LEER);
  const aendern = (p: Partial<Profil>) => setProfile((alt) => ({ ...alt, [schluessel]: { ...(alt[schluessel] ?? profil), ...p } }));

  const vorschau = useDatevVorschau(bankkontoId, auswahlMonat, beispiel);
  const daten = vorschau.data;
  const gruppen = Object.entries(daten?.gruppen ?? {});
  const pruefen = Boolean(daten?.prueffaelle.length);
  const bestaetigt = bestaetigterStand === daten?.stand;
  const bankGueltig = kontonummer(profil.bankkonto, profil.sachkontenlaenge);
  const fehlerGegenkonto = (gruppe: string) => {
    const konto = profil.gegenkonten[gruppe];
    if (!konto) return "Gegenkonto fehlt";
    if (!kontonummer(konto, profil.sachkontenlaenge + 1)) return "Kontonummer prüfen";
    if (Number(konto) === Number(profil.bankkonto)) return "Entspricht dem Bank-Sachkonto";
  };
  const offeneKonten = gruppen.filter(([g]) => fehlerGegenkonto(g)).length;
  const kopfGueltig = /^[0-9]{4,7}$/.test(profil.beraternummer) && Number(profil.beraternummer) >= 1001
    && /^[0-9]{1,5}$/.test(profil.mandantennummer) && Number(profil.mandantennummer) >= 1;
  const bereit = Boolean(daten?.posten.length) && bankGueltig && kopfGueltig && !offeneKonten && (!pruefen || bestaetigt);

  async function download() {
    if (!daten || !bereit) return;
    setLaedt(true);
    setDateifehler(undefined);
    try {
      await datevHerunterladen({
        bankkonto_id: beispiel ? null : bankkontoId,
        monat: daten.von,
        stand: daten.stand,
        auslassungen_bestaetigt: bestaetigt,
        profil: {
          ...profil,
          beraternummer: Number(profil.beraternummer),
          mandantennummer: Number(profil.mandantennummer),
          gegenkonten: Object.fromEntries(gruppen.map(([g]) => [g, profil.gegenkonten[g]])),
        },
      });
    } catch (e) {
      if (e instanceof ApiFehler && e.status === 409) void vorschau.refetch();
      setDateifehler({ stand: daten.stand, meldung: e instanceof Error ? e.message : "Download fehlgeschlagen." });
    } finally {
      setLaedt(false);
    }
  }

  const postenSpalten: Spalte<DatevPosten>[] = [
    { kopf: "Bankdatum", breite: "108px", zelle: (z) => <Datum iso={z.datum} /> },
    { kopf: "Buchungstext / Beleg", breite: "minmax(180px, 1fr)", zelle: (z) => (
      <span className="flex flex-col gap-0.5">{z.text}<span className="font-mono text-xs text-muted">{z.referenz}</span></span>
    ) },
    { kopf: "Soll / Haben", breite: "98px", zelle: (z) => Number(z.betrag) > 0 ? "Soll" : "Haben" },
    { kopf: "Gegenkonto", breite: "94px", zelle: (z) => <span className="font-mono">{profil.gegenkonten[z.gruppe] || "–"}</span> },
    { kopf: "Bankbewegung", breite: "112px", rechts: true, zelle: (z) => <Betrag wert={Number(z.betrag)} waehrung /> },
  ];

  return <>
    <SeitenKopf titel="DATEV-Buchungsstapel" unter="Bestätigte Bankzuordnungen für die Stapelverarbeitung in DATEV Rechnungswesen."
      zurueck={<Link to="/bank" className="text-sm text-muted hover:text-accent-text">← Bankumsätze</Link>}
      aktionen={<Button variante="leise" onClick={() => setBeispiel(!beispiel)}>
        {beispiel ? "Eigene Bankdaten" : "Beispielstapel ansehen"}
      </Button>}
    />
    {beispiel ? <Hinweis titel="Beispiel mit synthetischen Daten">Beträge, Mandatsnummern und Konten dienen zur Vorführung.</Hinweis> : null}
    {!beispiel && konten.isError ? <FehlerAnzeige fehler={konten.error} erneut={() => konten.refetch()} /> : null}
    <Panel titel="Zeitraum und Quelle">
      <div className="grid gap-3 px-4 pb-4 sm:grid-cols-[minmax(0,2fr)_minmax(120px,1fr)_minmax(90px,0.65fr)]">
        {beispiel ? <Feld label="Bankkonto"><Eingabe value="TEST-Mietkonto" readOnly /></Feld> : (
          <Feld label="Bankkonto">
            <Auswahl value={bankkontoId ?? ""} onChange={(e) => setBankkonto(Number(e.target.value))} disabled={!konten.data?.length}>
              {!konten.data?.length ? <option value="">Kein Bankkonto verfügbar</option> : null}
              {konten.data?.map((k) => <option key={k.id} value={k.id}>{k.name}{k.aktiv ? "" : " (inaktiv)"}</option>)}
            </Auswahl>
          </Feld>
        )}
        <Feld label="Buchungsmonat">
          <Auswahl value={monatsnummer} onChange={(e) => monatAendern(buchungsjahr + "-" + e.target.value)}>
            {MONATE.map((m) => <option key={m.nummer} value={m.nummer}>{m.name}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Buchungsjahr">
          <Auswahl value={buchungsjahr} onChange={(e) => monatAendern(e.target.value + "-" + monatsnummer)}>
            {JAHRE.map((jahr) => <option key={jahr} value={jahr}>{jahr}</option>)}
          </Auswahl>
        </Feld>
      </div>
    </Panel>

    {vorschau.isLoading ? <Panel><Laden /></Panel> : vorschau.isError ? (
      <Panel><FehlerAnzeige fehler={vorschau.error} erneut={() => vorschau.refetch()} /></Panel>
    ) : daten ? <>
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Kennzahl label="Buchungszeilen" wert={daten.posten.length} hinweis={`${daten.bankbewegungen} Bankbewegungen im Monat`} />
        <Kennzahl label="Eingänge im Stapel" wert={<Betrag wert={Number(daten.eingaenge)} waehrung />} />
        <Kennzahl label="Ausgänge im Stapel" wert={<Betrag wert={Number(daten.ausgaenge)} waehrung />} />
        <Kennzahl label="EUR-Bankumsätze netto" wert={<Betrag wert={Number(daten.bank_summe)} waehrung />}
          hinweis={pruefen ? <>Ausgelassene Anteile netto <Betrag wert={Number(daten.ausgelassen)} waehrung /></> : "Alle Bankanteile im Stapel"} />
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="grid min-w-0 gap-4">
          <Panel titel="Vorschau der Buchungen">
            {daten.posten.length ? (
              <DatevTabelle key={daten.stand} zeilen={daten.posten} spalten={postenSpalten} />
            ) : <Leer titel="Keine exportierbaren Buchungen">Wähle einen anderen Monat oder ordne die Umsätze unter Bankumsätze zu.</Leer>}
          </Panel>
          {pruefen ? <Panel titel="Ausgelassene Bankanteile">
            <p className="m-0 px-4 pb-3 text-sm text-muted">Diese Beträge fehlen im Stapel. Prüfe die Gründe vor dem Download.</p>
            <DatevTabelle key={daten.stand} zeilen={daten.prueffaelle} spalten={pruefspalten} />
            {daten.posten.length ? <label className="flex items-start gap-2 px-4 py-3 text-sm">
              <input type="checkbox" className="mt-0.5" checked={bestaetigt} onChange={(e) => setBestaetigterStand(e.target.checked ? daten.stand : "")} />
              Ich habe die Auslassungen geprüft.
            </label> : null}
          </Panel> : null}
        </div>
        {daten.posten.length ? <Panel titel="Mandat und Konten">
          <form className="grid gap-3 px-4 pb-4" onSubmit={(e) => { e.preventDefault(); void download(); }}>
            <div className="grid grid-cols-2 gap-2">
              <Feld label="Beraternummer">
                <Eingabe inputMode="numeric" maxLength={7} value={profil.beraternummer} onChange={(e) => aendern({ beraternummer: e.target.value })} />
              </Feld>
              <Feld label="Mandantennummer">
                <Eingabe inputMode="numeric" maxLength={5} value={profil.mandantennummer} onChange={(e) => aendern({ mandantennummer: e.target.value })} />
              </Feld>
              <Feld label="Sachkontenlänge">
                <Auswahl value={profil.sachkontenlaenge} onChange={(e) => aendern({ sachkontenlaenge: Number(e.target.value) })}>
                  {[4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n}-stellig</option>)}
                </Auswahl>
              </Feld>
              <Feld label="Bank-Sachkonto">
                <Eingabe inputMode="numeric" maxLength={8} value={profil.bankkonto} onChange={(e) => aendern({ bankkonto: e.target.value })} />
              </Feld>
            </div>
            <fieldset className="m-0 grid min-w-0 gap-2 border-0 border-t border-line px-0 pb-0 pt-2">
              <legend className="pr-2 text-[13px] font-semibold">Gegenkonten</legend>
              {gruppen.map(([gruppe, label]) => {
                const wert = profil.gegenkonten[gruppe] ?? "";
                const fehler = wert ? fehlerGegenkonto(gruppe) : undefined;
                return <Feld key={gruppe} label={label} fehler={fehler}>
                  <Eingabe className="font-mono" inputMode="numeric" maxLength={9} value={wert} aria-invalid={Boolean(fehler)}
                    onChange={(e) => aendern({ gegenkonten: { ...profil.gegenkonten, [gruppe]: e.target.value } })} />
                </Feld>;
              })}
            </fieldset>
            <Button type="submit" variante="primaer" disabled={!bereit || laedt}>{laedt ? "Datei wird erstellt …" : "DATEV-Datei herunterladen"}</Button>
            {!kopfGueltig || !bankGueltig ? (
              <p className="m-0 text-xs text-muted">Mandatsdaten und Bank-Sachkonto für den Download ergänzen.</p>
            ) : null}
            {offeneKonten ? (
              <p className="m-0 text-xs text-muted">{offeneKonten === 1 ? "1 Gegenkonto fehlt oder ist ungültig." : `${offeneKonten} Gegenkonten fehlen oder sind ungültig.`}</p>
            ) : null}
            {dateifehler && dateifehler.stand === daten.stand ? <Hinweis art="fehler">{dateifehler.meldung}</Hinweis> : null}
            <p className="m-0 text-xs text-muted">Kalenderjahr · EUR. Jeder Download enthält den angezeigten Monatsstapel. Vor einem erneuten Import auf Doppelbuchungen prüfen.</p>
          </form>
        </Panel> : null}
      </div>
    </> : !beispiel && !konten.isPending && !konten.data?.length ? (
      <Panel><Leer titel="Noch kein Bankkonto">Importiere zuerst einen Kontoauszug oder öffne den Beispielstapel.</Leer></Panel>
    ) : null}
  </>;
}
