// Mietübersicht des Monats (Plan-Schritt 2.3): Soll, Eingang, Offen und Status
// je Vertrag; Zahlungen buchen und korrigieren.
import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import {
  Auswahl,
  Betrag,
  BetragEingabe,
  Button,
  Datum,
  Dialog,
  Eingabe,
  FehlerAnzeige,
  Feld,
  Fortschritt,
  Hinweis,
  Kennzahl,
  Laden,
  Leer,
  Panel,
  Reiterleiste,
  SeitenKopf,
  StatusAnzeige,
  Tabelle,
  formatEUR,
} from "../design";
import type { Spalte, Status } from "../design";
import { useMietuebersicht, useZahlungBuchen, useZahlungStornieren } from "../api/miete";
import type { UebersichtZeile, ZahlungsArt } from "../api/miete";
import { useKautionsanteile } from "../api/mietkonto";
import { parteienTextVertrag, useMieter, useVertraege } from "../api/stammdaten";
import { betragAlsText, betragPflicht, datumPflicht, heute, parseBetrag } from "../lib/zahlen";
import { ZuordnungsDialog } from "../components/Zuordnung";
import type { ZuzuordnendeZahlung } from "../components/Zuordnung";
import { rueckstandTeile } from "../lib/rueckstand";
import { MieteJeMonat, OffeneForderungen } from "../components/charts/Mieteingang";
import MietentwicklungPanel from "../components/charts/Mietentwicklung";

const MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const ARTEN: { wert: ZahlungsArt; text: string }[] = [
  { wert: "miete", text: "Miete" },
  { wert: "kaution", text: "Kaution" },
  { wert: "sonstiges", text: "Sonstiges" },
];

type Filter = "alle" | "offen" | "hinweise";

function useMonat(): [number, number, (jahr: number, monat: number) => void] {
  const [params, setParams] = useSearchParams();
  const jetzt = new Date();
  const jahr = Number(params.get("jahr")) || jetzt.getFullYear();
  const monatRoh = Number(params.get("monat"));
  const monat = monatRoh >= 1 && monatRoh <= 12 ? monatRoh : jetzt.getMonth() + 1;
  const setzen = (j: number, m: number) => {
    const n = new URLSearchParams(params);
    n.set("jahr", String(j));
    n.set("monat", String(m));
    setParams(n, { replace: true });
  };
  return [jahr, monat, setzen];
}

/** Vorschlag für das Buchungsdatum: heute, wenn heute im angezeigten Monat liegt, sonst der Monatserste. */
function datumImMonat(jahr: number, monat: number): string {
  const h = heute();
  const prefix = `${jahr}-${String(monat).padStart(2, "0")}`;
  return h.startsWith(prefix) ? h : `${prefix}-01`;
}

/** Status des Monats; ein Rückstand (Vormonate, Nachzahlungen, Titelkosten) färbt einen bezahlten Monat nicht grün. */
function StatusMitRueckstand({ zeile }: { zeile: UebersichtZeile }) {
  if (zeile.rueckstand_gesamt <= 0) return <StatusAnzeige status={zeile.status as Status} />;
  return (
    <span className="flex flex-col">
      {zeile.status === "bezahlt" ? (
        <StatusAnzeige status="ueberfaellig">Monat bezahlt</StatusAnzeige>
      ) : zeile.status === "ausgeglichen" ? (
        <StatusAnzeige status="ueberfaellig">Monat ausgeglichen</StatusAnzeige>
      ) : (
        <StatusAnzeige status={zeile.status as Status} />
      )}
      {zeile.rueckstand > 0 ? (
        <span className="text-[12px] text-danger">Rückstand seit {zeile.rueckstand_seit ? `${zeile.rueckstand_seit.slice(5, 7)}/${zeile.rueckstand_seit.slice(0, 4)}` : "–"}</span>
      ) : null}
      {zeile.rueckstand_nachzahlungen > 0 ? <span className="text-[12px] text-danger">Nachzahlung offen</span> : null}
      {zeile.rueckstand_titel > 0 ? <span className="text-[12px] text-danger">Titelkosten offen</span> : null}
    </span>
  );
}

function offenKlasse(offen: number | null | undefined): string {
  if (offen === null || offen === undefined || offen === 0) return "text-faint";
  return offen < 0 ? "text-info" : "font-medium text-warn";
}

const REITER = [{ id: "eingang", titel: "Mieteingang" }, { id: "auswertung", titel: "Auswertung" }];

export default function Mietuebersicht() {
  const [jahr, monat, setMonat] = useMonat();
  const abfrage = useMietuebersicht(jahr, monat);
  // Startseite verlinkt mit ?filter=offen|hinweise und ?vertrag=ID
  const [params] = useSearchParams();
  const [ausgewaehltId, setAusgewaehltId] = useState<number | null>(() => Number(params.get("vertrag")) || null);
  // „Erfassen → Mietzahlung“ öffnet den Mieter auch, wenn die Seite schon offen ist
  const wunsch = (useLocation().state as { erfassen?: number } | null)?.erfassen;
  const [erledigt, setErledigt] = useState(wunsch);
  if (wunsch && wunsch !== erledigt) {
    setErledigt(wunsch);
    setAusgewaehltId(Number(params.get("vertrag")) || null);
  }
  const reiter = params.get("reiter") === "auswertung" ? "auswertung" : "eingang";
  const [filter, setFilter] = useState<Filter>(() => {
    const f = params.get("filter");
    return f === "offen" || f === "hinweise" ? f : "alle";
  });

  const vertraege = useVertraege();
  const mieter = useMieter();
  // Parteien am Monatsletzten (Stichtag der angezeigten Übersicht) statt mieter_id
  const stichtag = `${jahr}-${String(monat).padStart(2, "0")}-${String(new Date(jahr, monat, 0).getDate()).padStart(2, "0")}`;
  const mieterText = (z: UebersichtZeile) => {
    const v = vertraege.data?.find((x) => x.id === z.mietvertrag_id);
    return v ? parteienTextVertrag(v, stichtag, mieter.data) : z.mieter;
  };
  const zeilen = useMemo(() => abfrage.data?.zeilen ?? [], [abfrage.data]);
  const sichtbar = useMemo(() => {
    if (filter === "offen") return zeilen.filter((z) => (z.offen ?? 0) > 0 || z.rueckstand_gesamt > 0);
    if (filter === "hinweise") return zeilen.filter((z) => z.hinweise.length > 0);
    return zeilen;
  }, [zeilen, filter]);
  const ausgewaehlt = zeilen.find((z) => z.mietvertrag_id === ausgewaehltId) ?? null;

  const blaettern = (schritt: number) => {
    const d = new Date(jahr, monat - 1 + schritt, 1);
    setMonat(d.getFullYear(), d.getMonth() + 1);
    setAusgewaehltId(null);
  };

  const s = abfrage.data?.summen;
  const quote = s && s.soll > 0 ? Math.min(100, (s.ist / s.soll) * 100) : 0;
  const mitHinweis = zeilen.filter((z) => z.hinweise.length > 0).length;

  const spalten: Spalte<UebersichtZeile>[] = [
    {
      kopf: "Mieter · Objekt",
      breite: "minmax(220px, 2.4fr)",
      zelle: (z) => (
        <button
          type="button"
          onClick={() => setAusgewaehltId(z.mietvertrag_id)}
          aria-pressed={z.mietvertrag_id === ausgewaehltId}
          className="flex w-full flex-col items-start bg-transparent p-0 text-left text-ink"
        >
          <span className="font-semibold">{mieterText(z)}</span>
          <span className="text-[12.5px] text-muted">
            {z.immobilie} · {z.einheit}
          </span>
          {z.gekuendigt_zum ? <span className="text-[12px] text-note">gekündigt zum {z.gekuendigt_zum.split("-").reverse().join(".")}</span> : null}
        </button>
      ),
    },
    { kopf: "Soll", breite: "minmax(92px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.soll} /> },
    { kopf: "Eingegangen", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.ist} /> },
    { kopf: "Offen", breite: "minmax(92px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.offen} className={offenKlasse(z.offen)} /> },
    {
      kopf: "Rückstand",
      breite: "minmax(100px, 1fr)",
      rechts: true,
      zelle: (z) => (
        <span title={rueckstandTeile(z) || undefined}>
          <Betrag wert={z.rueckstand_gesamt} className={z.rueckstand_gesamt > 0 ? "font-medium text-danger" : "text-faint"} />
        </span>
      ),
    },
    { kopf: "Guthaben", breite: "minmax(92px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.guthaben} className={z.guthaben > 0 ? "text-info" : "text-faint"} /> },
    { kopf: "Status", breite: "minmax(170px, 1.4fr)", zelle: (z) => <StatusMitRueckstand zeile={z} /> },
  ];

  return (
    <>
      <SeitenKopf
        titel="Mieten"
        unter={s ? `${s.anzahl_vertraege} Verträge im ${MONATE[monat - 1]} ${jahr}` : `${MONATE[monat - 1]} ${jahr}`}
        aktionen={
          <div className="flex items-center gap-2" role="group" aria-label="Monat wählen">
            <Button groesse="klein" variante="leise" onClick={() => blaettern(-1)} aria-label="Vorheriger Monat">‹</Button>
            <Auswahl aria-label="Monat" value={monat} onChange={(e) => setMonat(jahr, Number(e.target.value))}>
              {MONATE.map((name, i) => (
                <option key={name} value={i + 1}>{name}</option>
              ))}
            </Auswahl>
            <Eingabe
              aria-label="Jahr"
              type="number"
              min={1900}
              max={2200}
              value={jahr}
              onChange={(e) => {
                const j = Number(e.target.value);
                if (j >= 1900 && j <= 2200) setMonat(j, monat);
              }}
              className="w-24"
            />
            <Button groesse="klein" variante="leise" onClick={() => blaettern(1)} aria-label="Nächster Monat">›</Button>
          </div>
        }
      />

      {abfrage.isPending ? (
        <Panel><Laden /></Panel>
      ) : abfrage.isError ? (
        <Panel><FehlerAnzeige fehler={abfrage.error} erneut={() => abfrage.refetch()} /></Panel>
      ) : (
        <>
          <Reiterleiste label="Bereiche der Seite" reiter={REITER} aktiv={reiter} />
          {reiter === "auswertung" ? (
            <>
              <MieteJeMonat monate={12} immobilieId={null} />
              <OffeneForderungen immobilieId={null} nurWennOffen />
              <MietentwicklungPanel immobilieId={null} />
            </>
          ) : (
          <>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(190px,1fr))] gap-3">
            <Kennzahl label={`Soll ${MONATE[monat - 1]}`} wert={formatEUR(s?.soll)} hinweis="ohne Verträge mit Hinweis" />
            <Kennzahl label="Eingegangen" wert={formatEUR(s?.ist)} hinweis={<Fortschritt wert={quote} label={`${Math.round(quote)} Prozent eingegangen`} />} />
            {Boolean(s?.rueckzahlungen) && <Kennzahl label="Mietzufluss nach Rückzahlungen" wert={formatEUR(s?.zufluss)}
              hinweis={`${formatEUR(s?.rueckzahlungen)} zurückgezahlt`} />}
            <Kennzahl label="Offen" wert={formatEUR(s?.offen)} hinweis={`${zeilen.filter((z) => (z.offen ?? 0) > 0).length} Verträge, davon ${s?.anzahl_je_status.ueberfaellig ?? 0} überfällig`} />
            <Kennzahl
              label="Rückstand"
              wert={formatEUR(s?.rueckstand_gesamt)}
              hinweis={`${zeilen.filter((z) => z.rueckstand_gesamt > 0).length} Verträge, fällig und noch offen${
                s && s.rueckstand_gesamt > s.rueckstand ? `; davon Miete aus Vormonaten ${formatEUR(s.rueckstand)}` : ""}`}
            />
            <Kennzahl
              label="Offenes Mietguthaben"
              wert={formatEUR(s?.guthaben)}
              hinweis={`${zeilen.filter((z) => z.guthaben > 0).length} Verträge, nicht verrechnet`}
            />
            <Kennzahl label="Hinweise" wert={String(mitHinweis)} hinweis={mitHinweis ? "bitte prüfen" : "keine"} />
          </div>

            <Panel
              titel="Mieteingang"
              aktionen={
                <div className="flex gap-1" role="group" aria-label="Filter">
                  {(["alle", "offen", "hinweise"] as Filter[]).map((f) => (
                    <Button key={f} groesse="klein" variante={filter === f ? "sekundaer" : "leise"} aria-pressed={filter === f} onClick={() => setFilter(f)}>
                      {f === "alle" ? "Alle" : f === "offen" ? "Offen" : "Mit Hinweis"}
                    </Button>
                  ))}
                </div>
              }
            >
              {zeilen.length === 0 ? (
                <Leer
                  titel="Keine Mietverträge in diesem Monat"
                  aktion={<Link to="/vertraege" className="text-accent-text underline">Mietvertrag anlegen</Link>}
                >
                  Lege einen Mietvertrag mit Kondition an, dann erscheint hier das Soll.
                </Leer>
              ) : (
                <Tabelle
                  spalten={spalten}
                  zeilen={sichtbar}
                  schluessel={(z) => z.mietvertrag_id}
                  hervorgehoben={(z) => z.mietvertrag_id === ausgewaehltId}
                  leer="Keine Verträge für diesen Filter."
                  mindestbreite={640}
                />
              )}
            </Panel>

            {ausgewaehlt ? (
              <VertragDetail key={`${ausgewaehlt.mietvertrag_id}-${jahr}-${monat}`} zeile={ausgewaehlt} jahr={jahr} monat={monat} mieterText={mieterText(ausgewaehlt)} schliessen={() => setAusgewaehltId(null)} />
            ) : null}
          </>
          )}
        </>
      )}
    </>
  );
}

const zahlungsSchema = z.object({
  datum: datumPflicht,
  betrag: betragPflicht.refine((t) => (parseBetrag(t) ?? 0) > 0, "Der Betrag muss größer als 0 sein"),
  art: z.enum(["miete", "kaution", "sonstiges"]),
  kommentar: z.string().max(500, "Höchstens 500 Zeichen"),
  ziel: z.enum(["monat", "vorschlag", "keine"]),
  kautionsanteil: z.string(),
});
type ZahlungsFormular = z.infer<typeof zahlungsSchema>;

/** Fläche am rechten Rand über der Seite; die Tabelle daneben bleibt bedienbar. Esc schließt. */
function Seitenflaeche({ name, schliessen, children }: { name: string; schliessen: () => void; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const vorher = document.activeElement;
    ref.current?.focus({ preventScroll: true });
    return () => {
      // Nur wenn der Fokus mit der Fläche verschwunden ist, nicht beim Wechsel zu einem anderen Mieter.
      if (document.activeElement === document.body && vorher instanceof HTMLElement && vorher.isConnected) vorher.focus({ preventScroll: true });
    };
  }, []);
  return (
    <aside
      ref={ref}
      tabIndex={-1}
      aria-label={`Details zu ${name}`}
      onKeyDown={(e) => { if (e.key === "Escape" && !document.querySelector("dialog[open]")) schliessen(); }}
      className="fixed inset-y-0 right-0 z-30 w-full overflow-y-auto border-l border-line bg-surface shadow-2xl focus:outline-none sm:w-[420px]"
    >
      {children}
    </aside>
  );
}

function VertragDetail({ zeile, jahr, monat, mieterText, schliessen }: { zeile: UebersichtZeile; jahr: number; monat: number; mieterText: string; schliessen: () => void }) {
  const buchen = useZahlungBuchen();
  const loeschen = useZahlungStornieren();
  const [grund, setGrund] = useState("");
  const [zuLoeschen, setZuLoeschen] = useState<number | null>(null);
  const [zuordnen, setZuordnen] = useState<ZuzuordnendeZahlung | null>(null);
  const [gebucht, setGebucht] = useState<string | null>(null);

  // Abgelöste NK-Vorauszahlungen bleiben für Zahlungen bis zum Zugang der Abrechnung buchbar
  const abgeloest = zeile.soll_positionen.filter((p) => p.abgeloest > 0 && p.abgeloest_bis);
  const buchbar = (datum: string) => zeile.soll_positionen.reduce((summe, p) =>
    summe + p.offen + (p.abgeloest_bis && datum && datum <= p.abgeloest_bis ? p.abgeloest : 0), 0);
  const vorschlagFuer = (datum: string) => { const b = buchbar(datum); return b > 0 ? betragAlsText(b) : ""; };
  const startDatum = datumImMonat(jahr, monat);
  const formular = useForm<ZahlungsFormular>({
    resolver: zodResolver(zahlungsSchema),
    defaultValues: { datum: startDatum, betrag: vorschlagFuer(startDatum), art: "miete", kommentar: "", ziel: "monat", kautionsanteil: "" },
  });
  const { register, handleSubmit, formState, reset, watch, setError, setValue } = formular;
  const datumFeld = register("datum");
  const betragFeld = register("betrag");
  const [betragGeaendert, setBetragGeaendert] = useState(false);
  const datum = watch("datum");
  // Kautionsanteile des Vertrags für die Auswahl bei Art „Kaution“
  const anteile = useKautionsanteile(zeile.mietvertrag_id);
  const vertraege = useVertraege();
  const anteilListe = anteile.data?.anteile ?? [];
  const mehrereAnteile = anteilListe.length > 1;
  const art = watch("art");
  const anteilName = (parteiId: number | null | undefined) => {
    const v = vertraege.data?.find((x) => x.id === zeile.mietvertrag_id);
    if (parteiId == null) return "gemeinsam";
    return v?.parteien.find((p) => p.id === parteiId)?.name ?? "gemeinsam";
  };

  const absenden = handleSubmit(async (werte) => {
    setGebucht(null);
    const betrag = parseBetrag(werte.betrag) ?? 0;
    // Dem angezeigten Monat zuordnen: der Server verteilt auf dessen offene Forderungen und
    // berücksichtigt dabei das Zahlungsdatum gegenüber abgelösten NK-Vorauszahlungen
    const imMonat = werte.art === "miete" && werte.ziel === "monat" && zeile.soll_positionen.length > 0;
    const zugeordnet = imMonat ? Math.min(betrag, buchbar(werte.datum)) : 0;
    if (werte.art === "kaution" && mehrereAnteile && !werte.kautionsanteil) {
      setError("kautionsanteil", { message: "Bitte den Kautionsanteil wählen." });
      return;
    }
    await buchen.mutateAsync({
      mietvertrag_id: zeile.mietvertrag_id,
      datum: werte.datum,
      betrag,
      art: werte.art,
      kommentar: werte.kommentar.trim() || null,
      zuordnungen: [],
      mietmonat: imMonat ? `${jahr}-${String(monat).padStart(2, "0")}-01` : null,
      nach_vorschlag_zuordnen: werte.art === "miete" && werte.ziel === "vorschlag",
      kautionsanteil_id: werte.art === "kaution" && werte.kautionsanteil ? Number(werte.kautionsanteil) : null,
    });
    if (werte.art === "miete" && werte.ziel === "vorschlag") {
      setGebucht(`${formatEUR(betrag)} gebucht und nach Vorschlag zugeordnet (im Kommentar genannter Monat, sonst laufender Monat; ein Rest bleibt Guthaben). Einzelheiten im Mietkonto.`);
    } else {
      setGebucht(
        `${formatEUR(betrag)} gebucht${zugeordnet > 0 ? `, ${formatEUR(zugeordnet)} dem ${MONATE[monat - 1]} zugeordnet` : ""}.` +
          (werte.art === "miete" && betrag - zugeordnet > 0.004 ? ` ${formatEUR(betrag - zugeordnet)} sind noch nicht zugeordnet (Mietkonto).` : ""),
      );
    }
    reset({ datum: werte.datum, betrag: "", art: "miete", kommentar: "", ziel: werte.ziel, kautionsanteil: "" });
    setBetragGeaendert(false);
  });

  const zahlung = zeile.zahlungen.find((z) => z.id === zuLoeschen);

  return (
    <Seitenflaeche name={mieterText} schliessen={schliessen}>
    <Panel
      titel={mieterText}
      aktionen={<Button groesse="klein" variante="leise" onClick={schliessen} aria-label="Details schließen">Schließen</Button>}
      className="min-h-full rounded-none! border-0"
    >
      <div className="flex flex-col gap-4 px-4 pb-4">
        <div className="flex flex-col gap-0.5 text-[13px] text-muted">
          <span>{zeile.immobilie} · {zeile.einheit} · <Link to={`/vertraege/${zeile.mietvertrag_id}?reiter=mietkonto`} className="text-accent-text underline">Vertrag und Mietkonto</Link></span>
          <span>
            Vertrag seit <Datum iso={zeile.vertragsbeginn} />
            {zeile.faellig_am ? <> · fällig am <Datum iso={zeile.faellig_am} /></> : null}
            {zeile.vertragsende ? <> bis <Datum iso={zeile.vertragsende} /></> : null}
          </span>
        </div>

        <div className="flex items-center justify-between">
          <StatusMitRueckstand zeile={zeile} />
          {zeile.offen !== null && zeile.offen !== undefined ? (
            <span className="text-sm">Offen <Betrag wert={zeile.offen} waehrung className={offenKlasse(zeile.offen)} /></span>
          ) : null}
        </div>

        {zeile.hinweise.map((h) => (
          <Hinweis key={h} art="info">{h}</Hinweis>
        ))}

        {zeile.soll_positionen.length > 0 ? (
          <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
            {zeile.soll_positionen.map((p) => (
              <div key={p.typ} className="contents">
                <dt className="text-muted">{p.bezeichnung}{p.tage < p.tage_im_monat ? ` (${p.tage}/${p.tage_im_monat} Tage)` : ""}</dt>
                <dd className="m-0 text-right"><Betrag wert={p.betrag} /></dd>
              </div>
            ))}
            <dt className="border-t border-line pt-1 font-semibold">Soll</dt>
            <dd className="m-0 border-t border-line pt-1 text-right font-semibold"><Betrag wert={zeile.soll} /></dd>
          </dl>
        ) : null}

        <section className="flex flex-col gap-2" aria-label="Zahlungen im Monat">
          <h3 className="m-0 text-[13px] font-semibold text-ink">Zahlungen im {MONATE[monat - 1]}</h3>
          {zeile.zahlungen.length === 0 ? (
            <span className="text-sm text-muted">Noch keine Zahlung.</span>
          ) : (
            <ul className="m-0 flex list-none flex-col p-0">
              {zeile.zahlungen.map((z) => (
                <li key={z.id} className="flex items-center justify-between gap-2 border-b border-line-soft py-1.5 text-sm">
                  <span className="flex flex-col">
                    <span>
                      <Datum iso={z.datum} />
                      {z.art !== "miete" ? <span className="ml-2 text-[12.5px] text-note">{z.art === "kaution" ? "Kaution" : "Sonstiges"}</span> : null}
                    </span>
                    {z.kommentar ? <span className="text-[12.5px] text-muted">{z.kommentar}</span> : null}
                    {z.rest > 0 ? <span className="text-[12.5px] text-note">{formatEUR(z.rest)} nicht zugeordnet</span> : null}
                  </span>
                  <span className="flex items-center gap-2">
                    {z.rest > 0 ? (
                      <Button groesse="klein" onClick={() => setZuordnen({ id: z.id, datum: z.datum, betrag: z.betrag, rest: z.rest, mietvertrag_id: zeile.mietvertrag_id, kommentar: z.kommentar })}>
                        zuordnen
                      </Button>
                    ) : null}
                    <Betrag wert={z.betrag} />
                    <Button groesse="klein" variante="leise" aria-label={`Zahlung vom ${z.datum} stornieren`} onClick={() => setZuLoeschen(z.id)}>×</Button>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <form onSubmit={absenden} className="flex flex-col gap-3 border-t border-line pt-4" aria-label="Zahlung buchen" noValidate>
          <h3 className="m-0 text-[13px] font-semibold text-ink">Zahlung buchen</h3>
          <div className="grid grid-cols-2 gap-3">
            <Feld label="Datum" fehler={formState.errors.datum?.message}>
              <Eingabe type="date" {...datumFeld} aria-invalid={!!formState.errors.datum} onChange={(e) => {
                void datumFeld.onChange(e);
                if (!betragGeaendert) setValue("betrag", vorschlagFuer(e.target.value));
              }} />
            </Feld>
            <Feld label="Betrag (€)" fehler={formState.errors.betrag?.message}>
              <BetragEingabe placeholder="0,00" {...betragFeld} aria-invalid={!!formState.errors.betrag} onChange={(e) => {
                setBetragGeaendert(true);
                void betragFeld.onChange(e);
              }} />
            </Feld>
            <Feld label="Art">
              <Auswahl {...register("art")}>
                {ARTEN.map((a) => (
                  <option key={a.wert} value={a.wert}>{a.text}</option>
                ))}
              </Auswahl>
            </Feld>
            {art === "kaution" && mehrereAnteile ? (
              <Feld label="Kautionsanteil" fehler={formState.errors.kautionsanteil?.message} hinweis="bei mehreren Anteilen Pflicht">
                <Auswahl {...register("kautionsanteil")} aria-invalid={!!formState.errors.kautionsanteil}>
                  <option value="">Bitte wählen</option>
                  {anteilListe.map((a) => (
                    <option key={a.id} value={a.id}>{anteilName(a.partei_id)} · {a.betrag != null ? formatEUR(a.betrag) : "–"}</option>
                  ))}
                </Auswahl>
              </Feld>
            ) : null}
            <Feld label="Kommentar" fehler={formState.errors.kommentar?.message}>
              <Eingabe placeholder="optional" {...register("kommentar")} />
            </Feld>
          </div>
          <Feld label="Zuordnung" hinweis="gilt nur für Mietzahlungen">
            <Auswahl {...register("ziel")}>
              <option value="monat">Offene Beträge des {MONATE[monat - 1]}</option>
              <option value="vorschlag">Nach Vorschlag: im Kommentar genannter Monat, sonst laufender Monat</option>
              <option value="keine">Nicht zuordnen (später im Mietkonto)</option>
            </Auswahl>
          </Feld>
          {art === "miete" && abgeloest.length ? (
            datum && datum <= abgeloest[0].abgeloest_bis! ? (
              <Hinweis art="info">
                Die NK-Vorauszahlung dieses Monats ist durch eine Betriebskostenabrechnung abgelöst. Eine Zahlung bis zum Zugang der
                Abrechnung (<Datum iso={abgeloest[0].abgeloest_bis!} />) zählt trotzdem als Vorauszahlung und wird voll diesem Monat zugeordnet.
              </Hinweis>
            ) : (
              <Hinweis art="warnung">
                Die NK-Vorauszahlung dieses Monats ist durch eine Betriebskostenabrechnung abgelöst (Zugang <Datum iso={abgeloest[0].abgeloest_bis!} />).
                Eine spätere Zahlung deckt hier nur die übrigen Beträge. Den Rest bitte an der Abrechnung über „Ausgleich erfassen“ der Nachzahlung zuordnen.
              </Hinweis>
            )
          ) : null}
          {zeile.rueckstand > 0 ? (
            <Hinweis art="warnung" titel="Ältere Forderungen sind offen">
              Aus {zeile.rueckstand_monate === 1 ? "1 früheren Monat" : `${zeile.rueckstand_monate} früheren Monaten`} sind{" "}
              {formatEUR(zeile.rueckstand)} offen. Nennt der Mieter keinen Monat, wird eine Zahlung gesetzlich vorrangig auf ältere fällige
              Forderungen angerechnet (§ 366 Abs. 2 BGB, hier vereinfacht: älteste zuerst). Dafür „Nach Vorschlag“ wählen.
            </Hinweis>
          ) : null}
          {zeile.rueckstand_nachzahlungen > 0 || zeile.rueckstand_titel > 0 ? (
            <Hinweis art="warnung" titel="Weitere Forderungen sind offen">
              {[zeile.rueckstand_nachzahlungen > 0 ? `Nachzahlung aus Betriebskostenabrechnung ${formatEUR(zeile.rueckstand_nachzahlungen)}` : null,
                zeile.rueckstand_titel > 0 ? `Zinsen und Kosten aus Titeln ${formatEUR(zeile.rueckstand_titel)}` : null].filter(Boolean).join(", ")}.
              {" "}Zahlungen darauf ordnet man nicht hier zu: Nachzahlungen an der Abrechnung über „Ausgleich erfassen“, Titelkosten über den Mahnvorgang.
            </Hinweis>
          ) : null}
          {buchen.isError ? <Hinweis art="fehler" titel="Buchen nicht möglich">{buchen.error.message}</Hinweis> : null}
          {gebucht ? <Hinweis art="erfolg">{gebucht}</Hinweis> : null}
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>
            {formState.isSubmitting ? "Wird gebucht …" : "Zahlung buchen"}
          </Button>
        </form>
      </div>

      {zuordnen ? <ZuordnungsDialog zahlung={zuordnen} schliessen={() => setZuordnen(null)} /> : null}
      <Dialog
        offen={zuLoeschen !== null}
        titel="Zahlung stornieren?"
        beiSchliessen={() => { setZuLoeschen(null); setGrund(""); }}
        aktionen={
          <>
            <Button variante="leise" onClick={() => { setZuLoeschen(null); setGrund(""); }}>Abbrechen</Button>
            <Button
              variante="gefahr"
              disabled={loeschen.isPending || grund.trim().length < 5}
              onClick={async () => {
                if (zuLoeschen === null) return;
                try {
                  await loeschen.mutateAsync({ zahlungId: zuLoeschen, grund: grund.trim() });
                  setZuLoeschen(null);
                  setGrund("");
                } catch {
                  // Fehler wird im Dialog angezeigt
                }
              }}
            >
              Stornieren
            </Button>
          </>
        }
      >
        {zahlung ? (
          <>Die Zahlung vom <Datum iso={zahlung.datum} /> über <Betrag wert={zahlung.betrag} waehrung /> wird mit ihren Zuordnungen entfernt. Ein unveränderlicher Nachweis bleibt im Korrekturprotokoll.</>
        ) : null}
        <div className="mt-3">
          <Feld label="Grund" hinweis="mindestens 5 Zeichen, z. B. doppelt gebucht">
            <Eingabe value={grund} onChange={(e) => setGrund(e.target.value)} />
          </Feld>
        </div>
        {loeschen.isError ? <div className="mt-3"><Hinweis art="fehler">{loeschen.error.message}</Hinweis></div> : null}
      </Dialog>
    </Panel>
    </Seitenflaeche>
  );
}
