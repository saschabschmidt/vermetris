// Einheiten mit Objekt, Mieter, Status und Miete des Monats: Miete wird je Einheit fällig,
// deshalb stehen in Übersicht und Navigation die Einheiten vorn. Objekte bleiben in der Datenstruktur.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Betrag, Eingabe, StatusAnzeige, Tabelle } from "../design";
import type { Spalte } from "../design";
import { useBeendeteSalden, useMietuebersicht } from "../api/miete";
import { offeneEingabenText, useOffeneEingaben } from "../api/offeneEingaben";
import { useEinheitenKpis } from "../api/portfolio";
import { LtvLegende, LtvWert } from "./LtvWert";
import { aktiverVertragFuer, einheitName, parteienTextVertrag, useEinheiten, useImmobilien, useMieter, useVertraege } from "../api/stammdaten";
import { rueckstandTeile } from "../lib/rueckstand";
import { heute } from "../lib/zahlen";

type Zeile = {
  id: number;
  einheit: string;
  objektId: number;
  objekt: string;
  adresse: string;
  flaeche: number | null;
  vertragId: number | null;
  mieter: string;
  status: "frei" | "vermietet" | "gekuendigt";
  gekuendigtZum: string | null;
  mitVertragVon: string | null;
  soll: number | null;
  offen: number | null;
  rueckstand: number;  // Gesamtrückstand: Miete aus Vormonaten, Nachzahlungen, Titelkosten
  rueckstandTeile: string;
  guthaben: number;  // offenes Mietguthaben (nicht verrechnete Überzahlungen)
  vormieter: { mieter: string; ende: string; rueckstand: number; guthaben: number }[];  // beendete Verträge mit Saldo
  restschuld: number | null;
  ltv: number | null;
  ltvQuelle: string | null;
  ltvDetails: Record<string, unknown> | null;
  anteilig: boolean;
  finanzHinweise: string[];
  offeneEingaben: number;
};

const reihenfolge = new Intl.Collator("de-DE", { numeric: true });

function datumText(iso: string): string {
  return iso.split("-").reverse().join(".");
}

// Beendete Verträge mit offenem Saldo anzeigen: abschaltbar, z. B. wenn die Historie nicht
// vollständig nachgepflegt ist; im Browser gemerkt.
const BEENDETE_KEY = "vermetris.einheiten.beendeteSalden";

function beendeteLesen(): boolean {
  try {
    return window.localStorage.getItem(BEENDETE_KEY) !== "aus";
  } catch {
    return true;
  }
}

function beendeteSpeichern(an: boolean): void {
  try {
    window.localStorage.setItem(BEENDETE_KEY, an ? "an" : "aus");
  } catch {
    // Speicher nicht verfügbar: gilt nur für diese Sitzung
  }
}

function Vormieter({ z }: { z: Zeile }) {
  return (
    <>
      {z.vormieter.map((s, i) => (
        <span key={i} className="flex flex-col items-end text-[11.5px]" title={`Beendeter Vertrag: ${s.mieter}, bis ${datumText(s.ende)}`}>
          {s.rueckstand > 0 ? <span className="text-danger">Vormieter (bis {datumText(s.ende).slice(3)}): Rückstand <Betrag wert={s.rueckstand} /></span> : null}
          {s.guthaben > 0 ? <span className="text-info">Vormieter (bis {datumText(s.ende).slice(3)}): Guthaben <Betrag wert={s.guthaben} /></span> : null}
        </span>
      ))}
    </>
  );
}

export function EinheitenTabelle({ kompakt = false }: { kompakt?: boolean }) {
  const jetzt = new Date();
  const uebersicht = useMietuebersicht(jetzt.getFullYear(), jetzt.getMonth() + 1);
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const vertraege = useVertraege();
  const mieter = useMieter();
  const finanz = useEinheitenKpis();
  const eingaben = useOffeneEingaben();
  const [suche, setSuche] = useState("");
  const [beendeteZeigen, setBeendeteZeigen] = useState(beendeteLesen);
  const salden = useBeendeteSalden(beendeteZeigen);

  const zeilen = useMemo<Zeile[]>(() => {
    const h = heute();
    return (einheiten.data ?? []).map((e): Zeile => {
      const objekt = immobilien.data?.find((i) => i.id === e.immobilie_id);
      const v = aktiverVertragFuer(e.id, vertraege.data, h);
      const haupt = v && v.einheit_id === e.id;
      const u = v ? uebersicht.data?.zeilen.find((z) => z.mietvertrag_id === v.id) : undefined;
      const f = finanz.data?.find((x) => x.einheit_id === e.id);
      const hauptEinheit = v && !haupt ? einheitName(einheiten.data?.find((x) => x.id === v.einheit_id)) : null;
      return {
        id: e.id,
        einheit: einheitName(e),
        objektId: e.immobilie_id,
        objekt: objekt?.name ?? "–",
        adresse: objekt?.adresse ?? "",
        flaeche: e.flaeche ?? null,
        vertragId: v?.id ?? null,
        mieter: v ? parteienTextVertrag(v, h, mieter.data) : "",
        status: !v ? "frei" : v.kuendigung_zum ? "gekuendigt" : "vermietet",
        gekuendigtZum: v?.kuendigung_zum ?? null,
        mitVertragVon: hauptEinheit,
        soll: haupt && u ? u.soll ?? null : null,
        offen: haupt && u ? u.offen ?? null : null,
        rueckstand: haupt && u ? u.rueckstand_gesamt : 0,
        rueckstandTeile: haupt && u ? rueckstandTeile(u) : "",
        guthaben: haupt && u ? u.guthaben : 0,
        vormieter: beendeteZeigen
          ? (salden.data ?? []).filter((s) => s.einheit_ids[0] === e.id)
            .map((s) => ({ mieter: s.mieter, ende: s.vertragsende, rueckstand: s.rueckstand, guthaben: s.guthaben }))
          : [],
        restschuld: f ? f.restschuld ?? null : null,
        ltv: f ? f.ltv ?? null : null,
        ltvQuelle: f?.ltv_quelle ?? null,
        ltvDetails: (f?.ltv_details as Record<string, unknown> | null) ?? null,
        anteilig: f?.anteilig ?? false,
        finanzHinweise: f?.hinweise ?? [],
        offeneEingaben: eingaben.data?.find((x) => x.einheit_id === e.id)?.anzahl ?? 0,
      };
    }).sort((a, b) => reihenfolge.compare(a.einheit, b.einheit) || reihenfolge.compare(a.objekt, b.objekt));
  }, [einheiten.data, immobilien.data, vertraege.data, mieter.data, uebersicht.data, finanz.data, eingaben.data, salden.data, beendeteZeigen]);

  const sichtbar = suche.trim()
    ? zeilen.filter((z) => `${z.einheit} ${z.objekt} ${z.adresse} ${z.mieter}`.toLowerCase().includes(suche.trim().toLowerCase()))
    : zeilen;

  const alleSpalten: Spalte<Zeile>[] = [
    {
      kopf: "Einheit · Objekt",
      breite: "minmax(200px, 2fr)",
      zelle: (z) => (
        <div className="flex flex-col items-start">
          <Link to={`/einheiten/${z.id}`} className="font-semibold text-ink no-underline hover:underline">{z.einheit}</Link>
          <span className="text-[12.5px] text-muted">
            <Link to={`/objekte/${z.objektId}`} className="text-muted no-underline hover:underline">{z.objekt}</Link>
            {z.flaeche ? ` · ${String(z.flaeche).replace(".", ",")} m²` : ""}
          </span>
          {z.offeneEingaben > 0 ? (
            <Link to={`/einheiten/${z.id}#block-offen-titel`} className="text-[12px] text-warn no-underline hover:underline"
              aria-label={`${z.einheit}: ${offeneEingabenText(z.offeneEingaben)}`}>{offeneEingabenText(z.offeneEingaben)}</Link>
          ) : null}
        </div>
      ),
    },
    {
      kopf: "Mieter",
      breite: "minmax(160px, 1.6fr)",
      zelle: (z) => (z.vertragId ? (
        <span className="flex flex-col">
          <Link to={`/vertraege/${z.vertragId}`} className="text-ink hover:underline">{z.mieter}</Link>
          {z.mitVertragVon ? <span className="text-[12px] text-muted">im Vertrag von {z.mitVertragVon}</span> : null}
        </span>
      ) : <span className="text-muted">–</span>),
    },
    {
      kopf: "Status",
      breite: "minmax(150px, 1.3fr)",
      zelle: (z) => z.status === "frei" ? <span className="text-[13px] text-muted">frei</span>
        : z.status === "gekuendigt" ? <StatusAnzeige status="teilweise">gekündigt zum {datumText(z.gekuendigtZum!)}</StatusAnzeige>
        : <StatusAnzeige status="bezahlt">vermietet</StatusAnzeige>,
    },
    { kopf: "Soll Monat", breite: "minmax(92px, 1fr)", rechts: true, zelle: (z) => (z.soll === null ? <span className="text-faint">–</span> : <Betrag wert={z.soll} />) },
    { kopf: "Offen", breite: "minmax(92px, 1fr)", rechts: true, zelle: (z) => (z.offen === null ? <span className="text-faint">–</span> : <Betrag wert={z.offen} className={z.offen > 0 ? "font-medium text-warn" : "text-faint"} />) },
    {
      kopf: "Rückstand / Guthaben",
      breite: "minmax(110px, 1fr)",
      rechts: true,
      zelle: (z) => (
        <span className="flex flex-col items-end">
          <span title={z.rueckstandTeile || undefined}>
            <Betrag wert={z.rueckstand} className={z.rueckstand > 0 ? "font-medium text-danger" : "text-faint"} />
          </span>
          {z.guthaben > 0 ? <span className="text-[11.5px] text-info" title="Offenes Mietguthaben (nicht verrechnete Überzahlungen)">Guthaben <Betrag wert={z.guthaben} /></span> : null}
          <Vormieter z={z} />
        </span>
      ),
    },
    {
      kopf: "Restschuld",
      breite: "minmax(110px, 1.1fr)",
      rechts: true,
      zelle: (z) => (
        <span className="flex flex-col items-end" title={z.finanzHinweise.join(" ") || undefined}>
          <Betrag wert={z.restschuld} className={z.restschuld ? undefined : "text-faint"} />
          {z.anteilig ? <span className="text-[11.5px] text-muted">anteilig (Vorschlag)</span> : null}
        </span>
      ),
    },
    { kopf: "LTV", breite: "minmax(90px, 0.9fr)", rechts: true, zelle: (z) => <LtvWert ltv={z.ltv} quelle={z.ltvQuelle} details={z.ltvDetails} /> },
  ];
  // Kompakt (Übersicht): ohne Mieterspalte, Offen und Rückstand in einer Spalte, Status verlinkt den Vertrag –
  // passt so ohne seitliches Scrollen neben die rechte Spalte.
  const kompaktSpalten: Spalte<Zeile>[] = [
    alleSpalten[0],
    {
      kopf: "Status",
      breite: "minmax(130px, 1.2fr)",
      zelle: (z) => {
        const status = alleSpalten[2].zelle(z);
        return z.vertragId ? <Link to={`/vertraege/${z.vertragId}`} className="no-underline hover:underline" title={`Vertrag: ${z.mieter}`}>{status}</Link> : status;
      },
    },
    alleSpalten[3],
    {
      kopf: "Offen",
      breite: "minmax(96px, 1fr)",
      rechts: true,
      zelle: (z) => (
        <span className="flex flex-col items-end">
          {z.offen === null ? <span className="text-faint">–</span> : <Betrag wert={z.offen} className={z.offen > 0 ? "font-medium text-warn" : "text-faint"} />}
          {z.rueckstand > 0 ? <span className="text-[11.5px] text-danger" title={z.rueckstandTeile || undefined}>Rückstand <Betrag wert={z.rueckstand} /></span> : null}
          {z.guthaben > 0 ? <span className="text-[11.5px] text-info" title="Offenes Mietguthaben (nicht verrechnete Überzahlungen)">Guthaben <Betrag wert={z.guthaben} /></span> : null}
          <Vormieter z={z} />
        </span>
      ),
    },
    alleSpalten[6],
    alleSpalten[7],
  ];
  const spalten = kompakt ? kompaktSpalten : alleSpalten;

  return (
    <div className="flex flex-col gap-2">
      {kompakt ? null : (
        <div className="px-4">
          <Eingabe aria-label="Einheiten durchsuchen" placeholder="Einheit, Adresse, Objekt oder Mieter" value={suche} onChange={(e) => setSuche(e.target.value)} className="w-full max-w-sm" />
        </div>
      )}
      <Tabelle spalten={spalten} zeilen={sichtbar} schluessel={(z) => z.id} leer="Keine Einheiten." mindestbreite={kompakt ? 680 : 980} />
      <label className="flex items-center gap-2 px-4 text-[12.5px] text-muted">
        <input type="checkbox" checked={beendeteZeigen}
          onChange={(e) => { setBeendeteZeigen(e.target.checked); beendeteSpeichern(e.target.checked); }} />
        Offene Salden beendeter Verträge anzeigen
        {beendeteZeigen && salden.data?.length ? ` (${salden.data.length})` : ""}
      </label>
      <LtvLegende />
    </div>
  );
}
