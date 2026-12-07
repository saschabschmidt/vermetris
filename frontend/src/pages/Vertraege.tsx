// Verträge: Liste mit aktueller Kondition (Plan-Schritt 2.4).
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Betrag, Button, Datum, FehlerAnzeige, Laden, Leer, Panel, SeitenKopf, StatusAnzeige, Tabelle } from "../design";
import type { Spalte } from "../design";
import { einheitName, parteienTextVertrag, useEinheiten, useImmobilien, useMieter, useVertraege, useVertragsueberschneidungen } from "../api/stammdaten";
import type { Mietvertrag } from "../api/stammdaten";
import { heute } from "../lib/zahlen";
import { IndexFaelligBereich, VerbraucherpreisindexBereich } from "../components/Indexmiete";

type Zeile = Mietvertrag & { mieterText: string; objektText: string; einheitText: string; aktiv: boolean; kuenftig: boolean };

export default function Vertraege() {
  const navigate = useNavigate();
  const vertraege = useVertraege();
  const ueberschneidungen = useVertragsueberschneidungen();
  const mieter = useMieter();
  const einheiten = useEinheiten();
  const immobilien = useImmobilien();
  const [nurAktive, setNurAktive] = useState(true);

  const zeilen = useMemo<Zeile[]>(() => {
    const h = heute();
    return (vertraege.data ?? [])
      .map((v) => {
        const e = einheiten.data?.find((x) => x.id === v.einheit_id);
        const i = immobilien.data?.find((x) => x.id === e?.immobilie_id);
        return {
          ...v,
          mieterText: parteienTextVertrag(v, h, mieter.data),
          objektText: i?.name ?? "–",
          einheitText: v.einheit_ids.map((id) => einheitName(einheiten.data?.find((x) => x.id === id))).join(" + ") || einheitName(e),
          aktiv: v.startdatum <= h && (!v.enddatum || v.enddatum >= h),
          kuenftig: v.startdatum > h,
        };
      })
      .sort((a, b) => a.objektText.localeCompare(b.objektText, "de") || a.mieterText.localeCompare(b.mieterText, "de"));
  }, [vertraege.data, mieter.data, einheiten.data, immobilien.data]);

  const sichtbar = nurAktive ? zeilen.filter((z) => z.aktiv || z.kuenftig) : zeilen;

  const spalten: Spalte<Zeile>[] = [
    {
      kopf: "Mieter · Objekt",
      breite: "minmax(240px, 2.4fr)",
      zelle: (z) => (
        <Link to={`/vertraege/${z.id}`} className="flex flex-col text-ink no-underline hover:underline">
          <span className="font-semibold">{z.mieterText}</span>
          <span className="text-[12.5px] text-muted">{z.objektText} · {z.einheitText}</span>
        </Link>
      ),
    },
    { kopf: "Beginn", breite: "minmax(100px, 1fr)", zelle: (z) => <Datum iso={z.startdatum} /> },
    { kopf: "Ende", breite: "minmax(100px, 1fr)", zelle: (z) => (z.enddatum ? <Datum iso={z.enddatum} /> : <span className="text-muted">unbefristet</span>) },
    { kopf: "Kaution", breite: "minmax(100px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.kaution} /> },
    {
      kopf: "Status",
      breite: "minmax(150px, 1.2fr)",
      zelle: (z) =>
        z.aktiv && z.kuendigung_zum ? <StatusAnzeige status="teilweise">gekündigt zum {z.kuendigung_zum.split("-").reverse().join(".")}</StatusAnzeige>
        : z.aktiv ? <StatusAnzeige status="bezahlt">aktiv</StatusAnzeige> : z.kuenftig ? <StatusAnzeige status="ueberzahlt">beginnt später</StatusAnzeige> : <span className="text-[13px] text-muted">beendet</span>,
    },
  ];

  const laedt = vertraege.isPending || mieter.isPending || einheiten.isPending || immobilien.isPending;
  const fehler = vertraege.error ?? mieter.error ?? einheiten.error ?? immobilien.error;

  return (
    <>
      <SeitenKopf
        titel="Verträge"
        unter={vertraege.data ? `${zeilen.filter((z) => z.aktiv).length} aktive von ${zeilen.length}` : undefined}
        aktionen={<Button variante="primaer" onClick={() => navigate("/vertraege/neu")}>Mietvertrag anlegen</Button>}
      />
      {ueberschneidungen.isError ? (
        <FehlerAnzeige
          titel="Vertragsüberschneidungen konnten nicht geladen werden"
          fehler={ueberschneidungen.error}
          erneut={() => void ueberschneidungen.refetch()}
        />
      ) : null}
      {ueberschneidungen.data?.length ? (
        <section aria-labelledby="vertragsueberschneidungen" className="rounded-xl border border-line bg-raised px-4 py-3 text-sm text-ink">
          <h2 id="vertragsueberschneidungen" className="m-0 text-[15px] font-semibold text-warn">Vertragsüberschneidungen prüfen</h2>
          <ul className="mb-0 mt-2 grid gap-2 pl-5">
            {ueberschneidungen.data.map((konflikt) => (
              <li key={`${konflikt.einheit_id}-${konflikt.vertrag_ids.join("-")}`}>
                <strong>{konflikt.einheit_bezeichnung}</strong>
                {" · "}
                {konflikt.bis === null ? <>ab <Datum iso={konflikt.von} /> (unbefristet)</>
                  : konflikt.bis === konflikt.von ? <Datum iso={konflikt.von} />
                  : <><Datum iso={konflikt.von} /> bis <Datum iso={konflikt.bis} /></>}
                <span className="ml-2 inline-flex flex-wrap gap-x-3">
                  {konflikt.vertrag_ids.map((id) => (
                    <Link key={id} to={`/vertraege/${id}`} className="rounded text-accent-text underline focus-visible:ring-2 focus-visible:ring-accent">
                      Vertrag #{id}
                    </Link>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <Panel
        aktionen={
          <div className="flex gap-1" role="group" aria-label="Filter">
            <Button groesse="klein" variante={nurAktive ? "sekundaer" : "leise"} aria-pressed={nurAktive} onClick={() => setNurAktive(true)}>Aktive und künftige</Button>
            <Button groesse="klein" variante={!nurAktive ? "sekundaer" : "leise"} aria-pressed={!nurAktive} onClick={() => setNurAktive(false)}>Alle</Button>
          </div>
        }
      >
        {laedt ? (
          <Laden />
        ) : fehler ? (
          <FehlerAnzeige fehler={fehler} erneut={() => void Promise.all([vertraege.refetch(), mieter.refetch(), einheiten.refetch(), immobilien.refetch()])} />
        ) : zeilen.length === 0 ? (
          <Leer titel="Noch keine Mietverträge" aktion={<Button variante="primaer" onClick={() => navigate("/vertraege/neu")}>Ersten Mietvertrag anlegen</Button>}>
            Voraussetzung ist ein Objekt mit mindestens einer Einheit.
          </Leer>
        ) : (
          <Tabelle spalten={spalten} zeilen={sichtbar} schluessel={(z) => z.id} leer="Keine aktiven Verträge." mindestbreite={720} />
        )}
      </Panel>
      <IndexFaelligBereich />
      <VerbraucherpreisindexBereich />
    </>
  );
}
