import { useState } from "react";
import type { FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiFehler } from "../api/client";
import type { Schemas } from "../api/client";
import { dateiUrl } from "../api/dokumente";
import { ARTEN, auszahlungenNeu } from "../api/finanzierung";
import { aenderungenSchluessel, mitOriginalbelegErneutVorlegen, objektaenderungBestaetigen, objektaenderungWiderrufen, originalbelegUrl, useObjektaenderung, useObjektaenderungen } from "../api/objektaenderungen";
import type { ObjektAenderung } from "../api/objektaenderungen";
import { bankberichtUrl, BUNDESLAENDER, useImmobilien } from "../api/stammdaten";
import { useZugriff } from "../auth/kontext";
import { OriginalbelegFreigabeFelder } from "../components/OriginalbelegFreigabe";
import { originalbelegFreigabe } from "../lib/auszahlungen";
import { Auswahl, Button, Dialog, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf, Tabelle, formatDatum, formatEUR, formatZeitpunkt } from "../design";
import NichtGefunden from "./NichtGefunden";

const link = "text-accent-text underline focus-visible:ring-2 focus-visible:ring-accent";
const seitengroesse = 50;
const status = { offen: "Unbestätigt", wirksam: "Wirksam", veraltet: "Veraltet", widerrufen: "Widerrufen" };
const namen: Record<string, string> = {
  name: "Objektname", adresse: "Adresse", bundesland: "Bundesland", flurstueck: "Flurstück",
  kreditgeber: "Kreditgeber", ursprungsbetrag: "Ursprungsbetrag", restschuld: "Restschuld", zinssatz: "Zinssatz p. a.",
  laufzeit_beginn: "Laufzeitbeginn", laufzeitende: "Laufzeitende", end_zinsbindung: "Zinsbindung bis", grundschuld: "Grundschuld", tilgungsmodalitaet: "Tilgungsmodalität",
  art: "Darlehensart", rate: "Rate", anfaengliche_tilgung: "Anfängliche Tilgung", tilgungsfreie_monate: "Tilgungsfreie Monate",
  zinsmethode: "Zinsmethode", zinsbelastung: "Zinsen abgerechnet", ratentag: "Ratentag", erste_rate_am: "Erste Rate am", einheit_ids: "Finanzierte Einheiten", erwerb_id: "Erwerbsbezug",
  abgeloest_am: "Ablösedatum", zinsperioden: "Zinsperioden", auszahlungen: "Auszahlungen",
};
type Ansicht = "offen" | "eigene" | "alle";
type Aktion = { art: "bestaetigen"; version: string; personId: number; name: string } | { art: "widerrufen" };

function aenderungsart(a: ObjektAenderung) {
  if (a.ziel_typ === "stammdaten") return "Objektstammdaten";
  if (a.ziel_typ === "darlehen_anlegen") return "Gemeinsames Darlehen anlegen";
  if ("abgeloest_am" in a.vorschlag) return "Gemeinsames Darlehen ablösen";
  if ("auszahlungen" in a.vorschlag) return "einheit_ids" in a.vorschlag
    ? "Einheiten und Auszahlungen des Altdarlehens eintragen" : "Auszahlungen des Darlehens ändern";
  if ("erwerb_id" in a.vorschlag) return "Erwerbsbezug des Darlehens ändern";
  return "Gemeinsame Darlehenskonditionen";
}

function feldwert(feld: string, wert: unknown, begrenzteAuszahlungssicht: boolean) {
  if (wert == null || wert === "") return "–";
  if (feld === "zinsperioden" && Array.isArray(wert)) {
    const perioden = wert as Schemas["DarlehensZinsperiodeVorschlag"][];
    if (!perioden.length) return "Keine Zinsperioden";
    return <ul className="m-0 list-disc space-y-1 pl-4">{perioden.map((p) => <li key={p.id ?? p.beginn}>
      {formatDatum(p.beginn)} bis {formatDatum(p.ende)} · {String(p.zinssatz).replace(".", ",")} % · Rate {formatEUR(p.rate == null ? null : Number(p.rate))}
    </li>)}</ul>;
  }
  if (feld === "auszahlungen" && Array.isArray(wert)) {
    const zeilen = wert as Schemas["DarlehensAuszahlungVorschlag"][];
    if (!zeilen.length) return begrenzteAuszahlungssicht ? "Keine Tranchen in deinem Lesebereich" : "Keine Tranchen erfasst";
    return <ul className="m-0 list-disc space-y-1 pl-4">{zeilen.map((z, i) => <li key={z.id ?? `${z.datum}-${i}`}>
      {formatDatum(z.datum)} · {formatEUR(z.betrag)}{z.notiz ? ` · ${z.notiz}` : ""}
    </li>)}</ul>;
  }
  if (Array.isArray(wert)) return wert.join(", ") || "–";
  if (["ursprungsbetrag", "restschuld", "rate", "grundschuld"].includes(feld)) return formatEUR(Number(wert));
  if (["zinssatz", "anfaengliche_tilgung"].includes(feld)) return `${String(wert).replace(".", ",")} %`;
  if (["laufzeit_beginn", "laufzeitende", "end_zinsbindung", "erste_rate_am", "abgeloest_am"].includes(feld)) return formatDatum(String(wert));
  if (feld === "art") return ARTEN.find(([id]) => id === wert)?.[1] ?? String(wert);
  if (feld === "bundesland") return BUNDESLAENDER.find(([id]) => id === wert)?.[1] ?? String(wert);
  return String(wert);
}

function Aenderungsliste({ ansicht }: { ansicht: Ansicht }) {
  const { istAdmin } = useZugriff();
  const [seite, setSeite] = useState(0);
  const objekte = useImmobilien();
  const liste = useObjektaenderungen({ offen: ansicht !== "alle", nur_eigene_bestaetigungen: ansicht === "eigene",
    skip: seite * seitengroesse, limit: seitengroesse + 1 });
  return <Panel>
    {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => void liste.refetch()} /> : <>
      <Tabelle zeilen={liste.data.slice(0, seitengroesse)} schluessel={(a) => a.id} leer={ansicht === "eigene"
        ? "Keine offenen Bestätigungen für dein Konto." : "Keine Änderungen in dieser Ansicht."} spalten={[
        { kopf: "Änderung", breite: "minmax(200px, 1.3fr)", zelle: (a) => <Link className={link} to={`/aenderungen/${a.id}`}>{aenderungsart(a)} #{a.id}</Link> },
        { kopf: "Objekt", breite: "minmax(130px, 1fr)", zelle: (a) => objekte.data?.find((o) => o.id === a.immobilie_id)?.name ?? (a.immobilie_id ? `Objekt #${a.immobilie_id}` : "–") },
        { kopf: "Status", breite: "minmax(170px, 1fr)", zelle: (a) => <>{status[a.status]}
          {istAdmin && a.erforderliche_bestaetigungen != null && <div className="text-xs text-muted">{a.bestaetigt ?? 0} von {a.erforderliche_bestaetigungen} bestätigt</div>}
          {!istAdmin && a.eigene_offene_bestaetigungen.length > 0 && <div className="text-xs text-muted">Deine Bestätigung steht aus</div>}
        </> },
        { kopf: "Erfasst am", breite: "155px", zelle: (a) => formatZeitpunkt(a.erfasst_am) },
      ]} />
      {(seite > 0 || liste.data.length > seitengroesse) && <div className="flex items-center justify-end gap-2 p-3">
        <Button disabled={seite === 0} onClick={() => setSeite(seite - 1)}>Neuere</Button>
        <span className="text-sm text-muted">Seite {seite + 1}</span>
        <Button disabled={liste.data.length <= seitengroesse} onClick={() => setSeite(seite + 1)}>Ältere</Button>
      </div>}
    </>}
  </Panel>;
}

export function Aenderungen() {
  const { istAdmin } = useZugriff();
  const [params, setzen] = useSearchParams();
  const ansicht: Ansicht = params.get("ansicht") === "alle" ? "alle"
    : params.get("ansicht") === "eigene" && !istAdmin ? "eigene" : "offen";
  return <>
    <SeitenKopf titel="Änderungen" unter="Vorschläge für Objektstammdaten und gemeinsame Darlehen" />
    <div className="max-w-xs"><Feld label="Ansicht"><Auswahl value={ansicht} onChange={(e) => setzen({ ansicht: e.target.value })}>
      <option value="offen">Offene Änderungen</option>
      {!istAdmin && <option value="eigene">Meine offenen Bestätigungen</option>}
      <option value="alle">Alle Änderungen</option>
    </Auswahl></Feld></div>
    <Aenderungsliste key={ansicht} ansicht={ansicht} />
  </>;
}

function AenderungPruefen({ a }: { a: ObjektAenderung }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { istAdmin } = useZugriff();
  const objekte = useImmobilien();
  const [aktion, setAktion] = useState<Aktion>();
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState<Error>();
  const [wiedervorlage, setWiedervorlage] = useState(false);
  const [meldung, setMeldung] = useState("");
  const bisher = (a.bisher ?? {}) as Record<string, unknown>;
  const vorschlag = Object.entries(a.vorschlag).filter(([feld]) => Object.hasOwn(namen, feld));
  const begrenzteAuszahlungssicht = !istAdmin && "auszahlungen" in a.vorschlag && "einheit_ids" in a.vorschlag;
  const beleg = a.beleg_id === null ? null
    : a.originalbeleg && !istAdmin ? originalbelegUrl(a.id, a.version) : dateiUrl(a.beleg_id);
  const erneutPruefen = fehler instanceof ApiFehler && [403, 404, 409].includes(fehler.status);
  const objektname = objekte.data?.find((o) => o.id === a.immobilie_id)?.name ?? (a.immobilie_id ? `Objekt #${a.immobilie_id}` : "");

  async function ausfuehren() {
    if (!aktion || laedt || erneutPruefen) return;
    setLaedt(true);
    setFehler(undefined);
    try {
      if (aktion.art === "bestaetigen") {
        const stand = await objektaenderungBestaetigen(a.id, { version: aktion.version, eigentuemer_id: aktion.personId });
        setMeldung(stand.status === "wirksam" ? "Die Änderung ist wirksam." : "Deine Bestätigung wurde gespeichert.");
        if (stand.status === "wirksam") {
          if ("auszahlungen" in stand.vorschlag) auszahlungenNeu(qc);
          for (const key of ["immobilien", "eigener-bestand", "darlehen", "eigene-finanzierung", "darlehensplan", "zinsperioden", "portfolio-kpis", "mietuebersicht"]) {
            void qc.invalidateQueries({ queryKey: [key] });
          }
        }
      } else {
        await objektaenderungWiderrufen(a.id);
        if ("auszahlungen" in a.vorschlag) auszahlungenNeu(qc);
        setMeldung("Der Vorschlag wurde widerrufen.");
      }
      setAktion(undefined);
      await qc.invalidateQueries({ queryKey: aenderungenSchluessel });
    } catch (error) {
      setFehler(error instanceof Error ? error : new Error("Die Aktion konnte nicht gespeichert werden."));
    } finally {
      setLaedt(false);
    }
  }

  function dialogOeffnen(naechsteAktion: Aktion) {
    setMeldung("");
    setFehler(undefined);
    setAktion(naechsteAktion);
  }

  async function erneutVorlegen(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (laedt || !a.wiedervorlage_personen?.length) return;
    setLaedt(true);
    setFehler(undefined);
    try {
      const neu = await mitOriginalbelegErneutVorlegen(a.id, {
        version: a.version,
        originalbeleg: originalbelegFreigabe(new FormData(e.currentTarget), a.wiedervorlage_personen),
      });
      auszahlungenNeu(qc);
      setWiedervorlage(false);
      navigate(`/aenderungen/${neu.id}`);
    } catch (error) {
      setFehler(error instanceof Error ? error : new Error("Der Vorschlag konnte nicht erneut vorgelegt werden."));
    } finally {
      setLaedt(false);
    }
  }

  return <>
    <SeitenKopf titel={`Änderung #${a.id}`} unter={[aenderungsart(a), objektname, a.darlehen_id ? `Darlehen #${a.darlehen_id}` : ""].filter(Boolean).join(" · ")}
      zurueck={<Link to="/aenderungen" className={link}>Zu den Änderungen</Link>} />
    {meldung && <Hinweis art="erfolg">{meldung}</Hinweis>}
    <Panel titel={status[a.status]}>
      <div className="grid gap-3 px-4 pb-4 text-sm">
        <div className="flex flex-wrap gap-x-4 gap-y-2 text-muted">
          <span>Erfasst am {formatZeitpunkt(a.erfasst_am)}</span>
          <span>Version <code className="break-all">{a.version}</code></span>
          {istAdmin && a.erforderliche_bestaetigungen != null && <span>{a.bestaetigt ?? 0} von {a.erforderliche_bestaetigungen} bestätigt</span>}
        </div>
        {a.status === "offen" && <p className="m-0">Der bisherige Stand gilt bis zur letzten erforderlichen Bestätigung.</p>}
        {begrenzteAuszahlungssicht && <p className="m-0">Die Tabelle zeigt nur Tranchen in deinem Lesebereich. Maßgeblich für die Bestätigung ist der freigegebene Beleg.</p>}
        <div className="flex flex-wrap gap-4">
          {a.immobilie_id != null && <Link to={`/objekte/${a.immobilie_id}`} className={link}>Objekt öffnen</Link>}
          {beleg && <a href={beleg} target="_blank" rel="noreferrer" className={link}>Beleg öffnen</a>}
          {a.immobilie_id != null && <a href={bankberichtUrl(a.immobilie_id)} target="_blank" rel="noreferrer" className={link}>Objektbericht als PDF</a>}
        </div>
        {a.status === "offen" && <div className="flex flex-wrap gap-2">
          {!istAdmin && beleg && a.eigene_bestaetigende_personen?.map((person) => <Button key={person.id} variante="primaer" disabled={laedt}
            onClick={() => dialogOeffnen({ art: "bestaetigen", personId: person.id, name: person.name, version: a.version })}>
            Für {person.name} bestätigen
          </Button>)}
          {istAdmin && beleg && !!a.wiedervorlage_personen?.length && <Button disabled={laedt} onClick={() => {
            setFehler(undefined);
            setWiedervorlage(true);
          }}>Mit Originalbeleg erneut vorlegen</Button>}
          {a.darf_widerrufen && <Button variante="gefahr" disabled={laedt} onClick={() => dialogOeffnen({ art: "widerrufen" })}>Vorschlag widerrufen</Button>}
        </div>}
      </div>
    </Panel>
    {wiedervorlage && !!a.wiedervorlage_personen?.length && <Dialog offen titel="Mit Originalbeleg erneut vorlegen"
      beiSchliessen={() => setWiedervorlage(false)} schliessenGesperrt={laedt}
      aktionen={<>
        <Button variante="leise" disabled={laedt} onClick={() => setWiedervorlage(false)}>Abbrechen</Button>
        <Button type="submit" form="originalbeleg-wiedervorlage" variante="primaer" disabled={laedt}>Neue Version vorlegen</Button>
      </>}>
      <form id="originalbeleg-wiedervorlage" onSubmit={(e) => void erneutVorlegen(e)} className="grid gap-3 text-sm">
        <p className="m-0">Der neue Vorschlag übernimmt die erfassten Einheiten und Auszahlungen. Die bisherige Version endet. Alle betroffenen Personen bestätigen erneut.</p>
        {beleg && <a href={beleg} target="_blank" rel="noreferrer" className={link}>Originalbeleg prüfen</a>}
        <OriginalbelegFreigabeFelder personen={a.wiedervorlage_personen} />
        {fehler && <Hinweis art="fehler">{fehler.message}</Hinweis>}
      </form>
    </Dialog>}
    <Panel titel="Bisheriger Stand und Vorschlag">
      <Tabelle mindestbreite={620} zeilen={vorschlag} schluessel={([feld]) => feld} spalten={[
        { kopf: "Feld", breite: "minmax(140px, 1fr)", zelle: ([feld]) => namen[feld] },
        { kopf: "Bisher", breite: "minmax(180px, 1.2fr)", zelle: ([feld]) => feldwert(feld, bisher[feld], begrenzteAuszahlungssicht) },
        { kopf: "Vorgeschlagen", breite: "minmax(180px, 1.2fr)", zelle: ([feld, wert]) => feldwert(feld, wert, begrenzteAuszahlungssicht) },
      ]} />
    </Panel>
    {aktion && <Dialog offen titel={aktion.art === "bestaetigen" ? "Änderung bestätigen" : "Vorschlag widerrufen"}
      beiSchliessen={() => setAktion(undefined)} schliessenGesperrt={laedt} aktionen={<>
        <Button variante="leise" disabled={laedt} onClick={() => setAktion(undefined)}>Abbrechen</Button>
        {erneutPruefen ? <Button onClick={() => { setAktion(undefined); void qc.invalidateQueries({ queryKey: aenderungenSchluessel }); }}>Vorschlag neu laden</Button>
          : <Button variante="primaer" disabled={laedt} onClick={() => void ausfuehren()}>{aktion.art === "bestaetigen" ? "Version bestätigen" : "Widerrufen"}</Button>}
      </>}>
      <div className="grid gap-3">
        {aktion.art === "bestaetigen" ? <>
          <p className="m-0">Bestätige für <strong>{aktion.name}</strong> die Fassung <code className="break-all">{aktion.version}</code>. Prüfe vorher den Vorschlag und seinen Beleg.</p>
          {beleg && <a href={beleg} target="_blank" rel="noreferrer" className={link}>Beleg öffnen</a>}
        </> : <p className="m-0">Der Vorschlag #{a.id} wird zurückgezogen. Der bisherige Stand gilt weiter.</p>}
        {fehler && <Hinweis art="fehler">{fehler.message}</Hinweis>}
      </div>
    </Dialog>}
  </>;
}

export function Aenderungsdetail() {
  const id = Number(useParams().id);
  const detail = useObjektaenderung(id);
  if (!Number.isSafeInteger(id) || id <= 0 || (detail.error instanceof ApiFehler && detail.error.status === 404)) return <NichtGefunden />;
  if (detail.isPending) return <Laden />;
  if (detail.isError) return <FehlerAnzeige fehler={detail.error} erneut={() => void detail.refetch()} />;
  return <AenderungPruefen key={detail.data.id} a={detail.data} />;
}
