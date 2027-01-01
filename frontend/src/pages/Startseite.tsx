// Startseite: Portfolio auf einen Blick. Jeder Wert führt zur Detailseite.
import { useMemo } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Betrag, Block, BlockAnordnenKnopf, BlockListe, BlockSeite, FehlerAnzeige, Fortschritt, Laden, Leer, NurImReiter, Panel, SeitenKopf, StatusAnzeige, formatDatum, formatEUR } from "../design";
import type { Status } from "../design";
import { useFristwarnungen, useRueckstandswarnungen } from "../api/mahnwesen";
import { MahnfristWarnung } from "../components/Mahnfristen";
import { mahndetailPfad } from "../lib/mahnwesen";
import { useMietuebersicht } from "../api/miete";
import type { UebersichtZeile } from "../api/miete";
import { usePortfolioKpis } from "../api/portfolio";
import { aktiverVertragFuer, erwerbName, parteienTextVertrag, useEinheiten, useErwerbe, useImmobilien, useMieter, useVertraege } from "../api/stammdaten";
import { heute } from "../lib/zahlen";
import { BewirtschaftungPortfolio } from "../components/Bewirtschaftung";
import { RuecklagenUebersicht } from "../components/Ruecklagen";
import { useEigentuemer } from "../api/eigentum";
import { useRuecklagen } from "../api/ruecklagen";
import { RenditePortfolio } from "../components/Rendite";
import { EigentuemerAuswertungBereich } from "../components/EigentuemerAuswertung";
import { EigentuemerAbrechnungBereich } from "../components/EigentuemerAbrechnung";
import { IndexFaelligBereich } from "../components/Indexmiete";
import { UebergabeFristenBereich } from "../components/Uebergaben";
import { SicherungHinweis } from "../components/SicherungHinweis";
import { useKennzahlEinstellungen, useSicherung } from "../api/einstellungen";
import { LtvWert } from "../components/LtvWert";
import Ueberschuss from "../components/charts/Ueberschuss";
import { START_REITER } from "../components/seitenReiter";

const MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];

/** Kennzahl als Link zur Detailseite. */
function KachelLink({ zu, label, wert, hinweis }: { zu: string; label: string; wert: ReactNode; hinweis?: ReactNode }) {
  return (
    <Link
      to={zu}
      className="flex flex-col gap-1 rounded-xl border border-line bg-surface px-4 py-3.5 text-ink no-underline transition hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <span className="text-[12.5px] text-muted">{label}</span>
      <span className="font-mono text-xl font-semibold tabular-nums">{wert}</span>
      {hinweis ? <span className="text-[12.5px] text-muted">{hinweis}</span> : null}
    </Link>
  );
}

/** „heute“, „gestern“, „vor 3 Tagen“ für einen Zeitpunkt aus der API (Ortszeit ohne Zone). */
function vorTagen(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const tag = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const [j, m, t] = iso.slice(0, 10).split("-").map(Number);
  const tage = Math.round((tag(new Date()) - Date.UTC(j, m - 1, t)) / 86400000);
  return tage <= 0 ? "heute" : tage === 1 ? "gestern" : `vor ${tage} Tagen`;
}

/** Kennzahl Datensicherung: letzte erfolgreiche Sicherung und Prüfung. */
function SicherungKachel() {
  const st = useSicherung();
  const d = st.data;
  if (!d) return null;
  const eingerichtet = d.passwort_vorhanden && d.ziele.some((z) => z.aktiv && z.verbunden_am);
  const letzte = vorTagen(d.letzte_erfolgreiche);
  const pruefung = vorTagen(d.letzte_pruefung);
  return (
    <KachelLink
      zu="/einstellungen?reiter=sicherung"
      label="Datensicherung"
      wert={!eingerichtet ? "fehlt" : letzte ?? "noch keine"}
      hinweis={!eingerichtet ? "nicht eingerichtet" : `geprüft ${pruefung ?? "noch nie"}${d.einstellung.aktiv ? "" : " · Zeitplan aus"}`}
    />
  );
}

type ObjektZeile = { id: number; einheiten: number; vermietet: number };

export default function Startseite() {
  const jetzt = new Date();
  const jahr = jetzt.getFullYear();
  const monat = jetzt.getMonth() + 1;
  const monatsQuery = `jahr=${jahr}&monat=${monat}`;

  const uebersicht = useMietuebersicht(jahr, monat);
  const mahnfristen = useFristwarnungen();
  const rueckstaende = useRueckstandswarnungen();
  const kpis = usePortfolioKpis();
  const kennzahlEinstellungen = useKennzahlEinstellungen();
  const immobilien = useImmobilien();
  const erwerbe = useErwerbe();
  const ruecklagen = useRuecklagen();
  const einheiten = useEinheiten();
  const vertraege = useVertraege();

  const objekte = useMemo<ObjektZeile[]>(() => {
    const h = heute();
    return (immobilien.data ?? []).map((i) => {
      const eigene = (einheiten.data ?? []).filter((e) => e.immobilie_id === i.id);
      return { id: i.id, einheiten: eigene.length, vermietet: eigene.filter((e) => aktiverVertragFuer(e.id, vertraege.data, h)).length };
    });
  }, [immobilien.data, einheiten.data, vertraege.data]);

  const mieter = useMieter();
  // Parteien am Monatsletzten (Stichtag der angezeigten Übersicht) statt mieter_id
  const stichtag = `${jahr}-${String(monat).padStart(2, "0")}-${String(new Date(jahr, monat, 0).getDate()).padStart(2, "0")}`;
  const mieterText = (z: UebersichtZeile) => {
    const v = vertraege.data?.find((x) => x.id === z.mietvertrag_id);
    return v ? parteienTextVertrag(v, stichtag, mieter.data) : z.mieter;
  };
  const offenePosten = useMemo<UebersichtZeile[]>(
    () =>
      (uebersicht.data?.zeilen ?? [])
        .filter((z) => (z.offen ?? 0) > 0 || z.status === "kondition_fehlt" || z.unzugeordnet > 0)
        .sort((a, b) => (b.offen ?? 0) - (a.offen ?? 0)),
    [uebersicht.data],
  );

  const eigentuemer = useEigentuemer();
  const laedt = uebersicht.isPending || kpis.isPending || immobilien.isPending || einheiten.isPending || vertraege.isPending;
  const fehler = uebersicht.error ?? kpis.error ?? immobilien.error ?? einheiten.error ?? vertraege.error;

  if (laedt) return <Panel><Laden /></Panel>;
  if (fehler) {
    return (
      <Panel>
        <FehlerAnzeige
          fehler={fehler}
          erneut={() => void Promise.all([uebersicht.refetch(), kpis.refetch(), immobilien.refetch(), einheiten.refetch(), vertraege.refetch()])}
        />
      </Panel>
    );
  }

  if (objekte.length === 0) {
    return (
      <>
        <SeitenKopf titel="Willkommen bei Vermetris" />
        <Panel>
          <Leer titel="Noch keine Objekte" aktion={<Link to="/objekte" className="inline-flex h-10 items-center rounded-lg bg-accent px-4 text-sm font-semibold text-accent-ink no-underline hover:brightness-95">Erstes Objekt anlegen</Link>}>
            Lege ein Objekt mit seinen Einheiten an, dann einen Mietvertrag. Hier siehst du danach Mieteingang, offene Beträge und Finanzierung auf einen Blick.
          </Leer>
        </Panel>
      </>
    );
  }

  const s = uebersicht.data!.summen;
  const p = kpis.data!.portfolio;
  const quote = s.soll > 0 ? Math.min(100, (s.ist / s.soll) * 100) : 0;
  const anzahlOffen = (s.anzahl_je_status.offen ?? 0) + (s.anzahl_je_status.teilweise ?? 0) + (s.anzahl_je_status.ueberfaellig ?? 0);
  const mitHinweis = uebersicht.data!.zeilen.filter((z) => z.hinweise.length > 0).length;
  const offeneErwerbe = (erwerbe.data ?? []).filter((e) => e.offene_punkte?.length);
  const warnungen = mahnfristen.data ?? [];
  const verzug = rueckstaende.data ?? [];
  const hinweisAnzahl = mitHinweis + offeneErwerbe.length + warnungen.length + verzug.length;
  const hinweisText = [
    mitHinweis > 0 ? `${mitHinweis} Mietverträge` : "",
    offeneErwerbe.length > 0 ? `${offeneErwerbe.length} Erwerbe` : "",
    warnungen.length > 0 ? `${warnungen.length} Mahnvorgänge` : "",
    verzug.length > 0 ? `${verzug.length} Mietrückstände` : "",
  ].filter(Boolean).join(" · ");
  const einheitenGesamt = objekte.reduce((n, o) => n + o.einheiten, 0);
  const vermietetGesamt = objekte.reduce((n, o) => n + o.vermietet, 0);

  return (
    <BlockSeite seite="startseite">
      <SeitenKopf
        titel="Übersicht"
        unter={`${MONATE[monat - 1]} ${jahr} · Stand ${formatDatum(heute())} · ${objekte.length} Objekte, ${vermietetGesamt} von ${einheitenGesamt} Einheiten vermietet`}
        aktionen={<BlockAnordnenKnopf />}
      />
      <BlockListe reiter={START_REITER}>
      <Block id="kacheln" titel="Kennzahlen" frei>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(190px,1fr))] gap-3">
        <KachelLink
          zu={`/mieten?${monatsQuery}`}
          label={`Mieteingang ${MONATE[monat - 1]}`}
          wert={formatEUR(s.ist)}
          hinweis={
            <span className="flex flex-col gap-1.5">
              <span>von {formatEUR(s.soll)} Soll · {Math.round(quote)} %</span>
              <Fortschritt wert={quote} label={`${Math.round(quote)} Prozent eingegangen`} />
            </span>
          }
        />
        <KachelLink zu={`/mieten?${monatsQuery}&filter=offen`} label="Offen" wert={formatEUR(s.offen)} hinweis={`${anzahlOffen} ${anzahlOffen === 1 ? "Vertrag" : "Verträge"}`} />
        <KachelLink zu={`/mieten?${monatsQuery}`} label="Offenes Mietguthaben" wert={formatEUR(s.guthaben)} hinweis="nicht verrechnete Überzahlungen" />
        <KachelLink zu={warnungen.length ? "#mahnfrist-hinweise" : verzug.length ? "#rueckstand-hinweise" : offeneErwerbe.length ? "#erwerb-hinweise" : `/mieten?${monatsQuery}&filter=hinweise`}
          label="Hinweise" wert={String(hinweisAnzahl)}
          hinweis={hinweisText || "alles vollständig"} />
        <KachelLink zu="/finanzierung" label="Restschuld" wert={formatEUR(p.restschuld)} hinweis={`Ursprünglich ${formatEUR(p.summe_ursprungsdarlehen)}`} />
        <KachelLink zu="/finanzierung" label="Beleihung (LTV)" wert={<LtvWert ltv={p.ltv} quelle={p.ltv_quelle} />}
          hinweis={`auf ${formatEUR(p.ltv_basis_summe)} Wertbasis LTV · Wertbasis: ${kennzahlEinstellungen.data?.ltv_wertbasis === "ertragswert" ? "Ertragswert" : "Bewertung/Kaufpreis"}`} />
        <SicherungKachel />
      </div>
      {mahnfristen.isError && <FehlerAnzeige fehler={mahnfristen.error} titel="Mahnfristen konnten nicht geladen werden" />}
      {warnungen.length > 0 && <details id="mahnfrist-hinweise" open className="mt-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
        <summary className="cursor-pointer font-semibold">Mahnvorgänge mit Fristwarnung</summary>
        <ul className="mb-0 grid gap-2 pl-5">
          {warnungen.map(v => <li key={v.id}>
            <Link to={mahndetailPfad(v.id)} className="text-accent-text underline">{v.bezeichnung}</Link>
            {v.fristen && <MahnfristWarnung fristen={v.fristen} />}
          </li>)}
        </ul>
      </details>}
      {rueckstaende.isError && <FehlerAnzeige fehler={rueckstaende.error} titel="Mietrückstände konnten nicht geprüft werden" />}
      {verzug.length > 0 && <details id="rueckstand-hinweise" open className="mt-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
        <summary className="cursor-pointer font-semibold">Mietrückstände</summary>
        <ul className="mb-0 grid gap-2 pl-5">
          {verzug.map(w => {
            const v = vertraege.data?.find((x) => x.id === w.mietvertrag_id);
            return <li key={w.mietvertrag_id}>
              <Link to={`/vertraege/${w.mietvertrag_id}?reiter=mietkonto`} className="text-accent-text underline">
                {v ? parteienTextVertrag(v, heute(), mieter.data) : `Vertrag ${w.mietvertrag_id}`}
              </Link>
              {" · "}{w.stand === "erreicht"
                ? <>Kündigungsschwelle (§ 543 BGB) erreicht am {formatDatum(w.erreicht_am!)}, Rückstand {formatEUR(Number(w.rueckstand))}</>
                : <>Rückstand {formatEUR(Number(w.rueckstand))} erreicht eine Monatsmiete</>}
            </li>;
          })}
        </ul>
      </details>}
      {offeneErwerbe.length > 0 && <details id="erwerb-hinweise" open className="mt-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm">
        <summary className="cursor-pointer font-semibold">Erwerbe mit offenen Punkten</summary>
        <ul className="mb-0 list-disc pl-5">
          {offeneErwerbe.map((e) => <li key={e.id}>
            <Link to={`/erwerbe/${e.id}/assistent`} className="text-accent-text underline">{erwerbName(e)}</Link>
          </li>)}
        </ul>
        {mitHinweis > 0 && <Link to={`/mieten?${monatsQuery}&filter=hinweise`} className="mt-2 inline-block text-accent-text underline">Zu den Miethinweisen</Link>}
      </details>}
      </Block>

      <NurImReiter id="aktuell">
        <SicherungHinweis />
        <IndexFaelligBereich />
        <UebergabeFristenBereich />
      </NurImReiter>

      <Block id="ueberschuss" titel="Einnahmen, Ausgaben und Überschuss"><Ueberschuss umfang={{ ebene: "portfolio" }} /></Block>
      <Block id="offene-posten" titel={`Offene Posten ${MONATE[monat - 1]}`}>
        <Panel titel={`Offene Posten ${MONATE[monat - 1]}`}>
          {offenePosten.length === 0 ? (
            <p className="m-0 px-4 pb-4 text-sm text-muted">Alle Mieten dieses Monats sind eingegangen.</p>
          ) : (
            <ul className="m-0 list-none p-0" aria-label="Offene Posten">
              {offenePosten.slice(0, 8).map((z) => (
                <li key={z.mietvertrag_id} className="border-t border-line-soft">
                  <Link
                    to={`/mieten?${monatsQuery}&vertrag=${z.mietvertrag_id}`}
                    className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm text-ink no-underline hover:bg-raised"
                  >
                    <span className="flex min-w-0 flex-col">
                      <span className="font-semibold">{mieterText(z)}</span>
                      <span className="truncate text-[12.5px] text-muted">{z.immobilie} · {z.einheit}</span>
                    </span>
                    <span className="flex shrink-0 flex-col items-end gap-0.5">
                      {z.offen !== null && z.offen !== undefined ? <Betrag wert={z.offen} className="font-medium text-warn" /> : null}
                      <StatusAnzeige status={z.status as Status} />
                    </span>
                  </Link>
                </li>
              ))}
              {offenePosten.length > 8 ? (
                <li className="border-t border-line-soft px-4 py-2.5 text-[13px]">
                  <Link to={`/mieten?${monatsQuery}&filter=offen`} className="text-accent-text underline">Alle {offenePosten.length} offenen Posten</Link>
                </li>
              ) : null}
            </ul>
          )}
        </Panel>
      </Block>

      <Block id="bewirtschaftung" titel="Bewirtschaftung"><BewirtschaftungPortfolio /></Block>
      {ruecklagen.data?.length ? <Block id="ruecklagen" titel="Rücklagen"><RuecklagenUebersicht ruecklagen={ruecklagen.data} /></Block> : null}
      <Block id="rendite" titel="Rendite"><RenditePortfolio /></Block>
      {eigentuemer.data?.length ? <Block id="eigentuemer-abrechnung" titel="Abrechnung je Eigentümer (Leistungszeitraum)"><EigentuemerAbrechnungBereich /></Block> : null}
      {eigentuemer.data?.length ? <Block id="eigentuemer-auswertung" titel="Je Eigentümer"><EigentuemerAuswertungBereich /></Block> : null}
      </BlockListe>
    </BlockSeite>
  );
}
