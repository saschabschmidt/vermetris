import { useState } from "react";
import { useKategorien } from "../api/ausgaben";
import { useAufteilungVorschlagen, useGruppe, useGruppeLoeschen, useGruppeSpeichern } from "../api/ausgabengruppen";
import type { Gruppenart, GruppenDaten } from "../api/ausgabengruppen";
import { neueAnlageId, serienkontoWert, TURNUS, useSerienkonten } from "../api/bewirtschaftung";
import type { Schemas } from "../api/client";
import { dateiUrl, useDokumenteAnZielen } from "../api/dokumente";
import type { ZielTyp } from "../api/dokumente";
import { einheitName, useEinheiten, useImmobilien } from "../api/stammdaten";
import { Auswahl, BetragEingabe, Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import BelegAuswahl from "./BelegAuswahl";
import { Serienkonto } from "./Serienkonto";
import { WeitereEinheitenAuswahl } from "./WeitereEinheiten";

const GRUNDLAGEN = [
  ["bescheid", "Bescheid"], ["grundsteuerwertbescheid", "Grundsteuerwertbescheid"],
  ["gleich", "Gleiche Teile"], ["flaeche", "Fläche"], ["mea", "Miteigentumsanteile (MEA)"], ["schaetzung", "Schätzung"],
] as const;
type Grundlage = typeof GRUNDLAGEN[number][0];
type Turnus = Schemas["VorlagengruppeIn"]["turnus"];
type Position = {
  einheit_id: number; modus: "betrag" | "quote"; wert: string; kategorie: string; eigene_kategorie_id: string;
  umlagefaehig: boolean; text: string;
};

function neuePosition(einheit_id: number): Position {
  return { einheit_id, modus: "betrag", wert: "", kategorie: "grundsteuer", eigene_kategorie_id: "", umlagefaehig: true, text: "" };
}

function positionEingabe(p: Position): Schemas["GruppenTeilIn"] {
  return {
    einheit_id: p.einheit_id,
    betrag: p.modus === "betrag" ? parseBetrag(p.wert) : null,
    quote: p.modus === "quote" ? p.wert.trim().replace(",", ".") : null,
    kategorie: p.kategorie,
    eigene_kategorie_id: Number(p.eigene_kategorie_id) || null,
    umlagefaehig: p.umlagefaehig,
    text: p.text.trim() || null,
  };
}

export function AusgabengruppeDialog({ art, id, schliessen, nachAnlage }: {
  art: Gruppenart; id?: number; schliessen: () => void; nachAnlage?: (id: number) => void;
}) {
  const gruppe = useGruppe(art, id);
  const titel = art === "ausgabe"
    ? id ? "Ausgabengruppe bearbeiten" : "Beleg auf Einheiten aufteilen"
    : id ? "Vorlagengruppe bearbeiten" : "Vorlagengruppe anlegen";
  return (
    <Dialog offen breit titel={titel} beiSchliessen={schliessen}>
      {id && gruppe.isPending ? <Laden /> : id && gruppe.isError ? (
        <FehlerAnzeige fehler={gruppe.error} erneut={() => void gruppe.refetch()} />
      ) : gruppe.data?.teile.some((teil) => teil.einheit_id === null) ? (
        <Hinweis>Diese Bankentgeltgruppe wurde je Objekt gebucht. Änderungen beginnen mit einem Storno in den Bankumsätzen.</Hinweis>
      ) : <Gruppenformular art={art} gruppe={gruppe.data} schliessen={schliessen} nachAnlage={nachAnlage} />}
    </Dialog>
  );
}

function Gruppenformular({ art, gruppe, schliessen, nachAnlage }: {
  art: Gruppenart; gruppe?: GruppenDaten; schliessen: () => void; nachAnlage?: (id: number) => void;
}) {
  const einheiten = useEinheiten();
  const objekte = useImmobilien();
  const kategorien = useKategorien();
  const speichern = useGruppeSpeichern();
  const loeschen = useGruppeLoeschen();
  const vorschlag = useAufteilungVorschlagen();
  const ausgabe = gruppe && "datum" in gruppe ? gruppe : undefined;
  const vorlage = gruppe && "turnus" in gruppe ? gruppe : undefined;
  const [anlageId] = useState(() => art === "vorlage" ? neueAnlageId() : undefined);
  const [kontowahl, setKontowahl] = useState<number | null | undefined>(vorlage ? vorlage.bankkonto_id ?? null : undefined);
  const [kopf, setKopf] = useState({
    bezeichnung: gruppe?.bezeichnung ?? "",
    gesamtbetrag: gruppe ? betragAlsText(Number(gruppe.gesamtbetrag)) : "",
    grundlage: (gruppe?.grundlage ?? "bescheid") as Grundlage,
    begruendung: gruppe?.begruendung ?? "",
    lieferant: gruppe?.lieferant ?? "",
    datum: ausgabe?.datum ?? heute(), bezahlt_am: ausgabe?.bezahlt_am ?? "",
    rechnungsnummer: ausgabe?.rechnungsnummer ?? "", beschreibung: ausgabe?.beschreibung ?? "",
    leistung_von: ausgabe?.leistung_von ?? "", leistung_bis: ausgabe?.leistung_bis ?? "",
    turnus: vorlage?.turnus ?? "vierteljaehrlich" as Turnus,
    erster_termin: vorlage?.erster_termin ?? heute(), letzter_termin: vorlage?.letzter_termin ?? "",
  });
  const [dokument, setDokument] = useState(gruppe?.dokument_id ? String(gruppe.dokument_id) : "");
  const [teile, setTeile] = useState<Position[]>(() => (gruppe?.teile ?? []).flatMap((p) => p.einheit_id === null ? [] : [{
    ...neuePosition(p.einheit_id),
    modus: p.quote == null ? "betrag" : "quote",
    wert: p.quote == null ? betragAlsText(Number(p.betrag)) : p.quote.replace(".", ","),
    kategorie: p.kategorie, eigene_kategorie_id: p.eigene_kategorie_id ? String(p.eigene_kategorie_id) : "",
    umlagefaehig: p.umlagefaehig, text: p.text ?? "",
  }]));
  const [bestaetigen, setBestaetigen] = useState(false);
  const ids = teile.map((p) => p.einheit_id);
  const konten = useSerienkonten(ids, undefined, art === "vorlage");
  const bankkontoId = serienkontoWert(konten.konten, kontowahl);
  const gesamt = parseBetrag(kopf.gesamtbetrag);
  const eZuId = new Map(einheiten.data?.map((e) => [e.id, e]));
  const objektIds = [...new Set(ids.map((id) => eZuId.get(id)?.immobilie_id).filter((id) => id !== undefined))];
  const ziele: { typ: ZielTyp; id: number }[] = [
    ...ids.map((id) => ({ id, typ: "einheit" as const })),
    ...objektIds.map((id) => ({ id, typ: "immobilie" as const })),
  ];
  const dokumentabfragen = useDokumenteAnZielen(ziele);
  const dokumente = dokumentabfragen.flatMap((q) => q.data ?? []);
  const gewaehlterBeleg = dokumente.find((d) => String(d.id) === dokument);
  const grundlage = kopf.grundlage;
  const sperren = speichern.isPending || loeschen.isPending || vorschlag.isPending;

  const setze = (id: number, patch: Partial<Position>) => setTeile((alt) => alt.map((p) => p.einheit_id === id ? { ...p, ...patch } : p));
  const auswahl = (neu: number[]) => {
    setKontowahl(undefined);
    setTeile(neu.map((id) => teile.find((p) => p.einheit_id === id) ?? neuePosition(id)));
    if (gewaehlterBeleg && !neu.some((id) => gewaehlerBezug(id))) setDokument("");
  };
  function gewaehlerBezug(id: number) {
    return gewaehlterBeleg?.objekt_typ === "einheit"
      ? id === gewaehlterBeleg.objekt_id : eZuId.get(id)?.immobilie_id === gewaehlterBeleg?.objekt_id;
  }
  const kopfAendern = (patch: Partial<typeof kopf>) => setKopf({ ...kopf, ...patch });
  const gemeinsamerKopf = () => ({
    bezeichnung: kopf.bezeichnung.trim(), gesamtbetrag: gesamt!,
    grundlage, begruendung: kopf.begruendung.trim() || null, dokument_id: Number(dokument) || null,
    lieferant: kopf.lieferant.trim() || null, teile: teile.map(positionEingabe),
  });
  const ok = kopf.bezeichnung.trim() && gesamt && teile.length >= 2 && teile.every((p) => p.wert.trim() && p.kategorie)
    && (grundlage !== "schaetzung" || kopf.begruendung.trim());
  const fehler = speichern.error ?? loeschen.error ?? vorschlag.error;
  const stammfehler = einheiten.error ?? objekte.error ?? kategorien.error ?? dokumentabfragen.find((q) => q.isError)?.error;

  return (
    <form className="flex flex-col gap-4" onSubmit={(e) => {
      e.preventDefault();
      if (!ok || sperren || bestaetigen) return;
      const gemeinsam = gemeinsamerKopf();
      const eingabe = art === "ausgabe" ? {
        art, body: { ...gemeinsam, datum: kopf.datum, bezahlt_am: kopf.bezahlt_am || null,
          rechnungsnummer: kopf.rechnungsnummer.trim() || null, beschreibung: kopf.beschreibung.trim() || null,
          leistung_von: kopf.leistung_von || null, leistung_bis: kopf.leistung_bis || null },
      } as const : {
        art, body: { ...gemeinsam, bankkonto_id: bankkontoId, turnus: kopf.turnus, erster_termin: kopf.erster_termin, letzter_termin: kopf.letzter_termin || null },
      } as const;
      speichern.mutate({ id: gruppe?.id, eingabe, anlageId }, {
        onSuccess: (g) => !gruppe && nachAnlage ? nachAnlage(g.id) : schliessen(),
      });
    }}>
      {stammfehler && <FehlerAnzeige fehler={stammfehler} />}
      <div className="grid gap-3 sm:grid-cols-2">
        <Feld label="Bezeichnung"><Eingabe required value={kopf.bezeichnung} onChange={(e) => kopfAendern({ bezeichnung: e.target.value })} /></Feld>
        <Feld label="Gesamtbetrag (€)"><BetragEingabe required value={kopf.gesamtbetrag} onChange={(e) => kopfAendern({ gesamtbetrag: e.target.value })} /></Feld>
        <Feld label="Grundlage der Aufteilung">
          <Auswahl value={grundlage} onChange={(e) => { vorschlag.reset(); kopfAendern({ grundlage: e.target.value as Grundlage }); }}>
            {GRUNDLAGEN.map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Begründung" hinweis={grundlage === "schaetzung" ? "Pflicht bei Schätzung" : "optional"}>
          <Eingabe value={kopf.begruendung} required={grundlage === "schaetzung"} onChange={(e) => kopfAendern({ begruendung: e.target.value })} />
        </Feld>
        <Feld label="Lieferant" hinweis="optional"><Eingabe value={kopf.lieferant} onChange={(e) => kopfAendern({ lieferant: e.target.value })} /></Feld>
        {art === "ausgabe" ? <>
          <Feld label="Belegdatum"><Eingabe type="date" required value={kopf.datum} onChange={(e) => kopfAendern({ datum: e.target.value })} /></Feld>
          <Feld label="Bezahlt am" hinweis="optional"><Eingabe type="date" value={kopf.bezahlt_am} onChange={(e) => kopfAendern({ bezahlt_am: e.target.value })} /></Feld>
          <Feld label="Belegnummer" hinweis="optional"><Eingabe value={kopf.rechnungsnummer} onChange={(e) => kopfAendern({ rechnungsnummer: e.target.value })} /></Feld>
          <Feld label="Leistung von"><Eingabe type="date" value={kopf.leistung_von} onChange={(e) => kopfAendern({ leistung_von: e.target.value })} /></Feld>
          <Feld label="Leistung bis"><Eingabe type="date" value={kopf.leistung_bis} onChange={(e) => kopfAendern({ leistung_bis: e.target.value })} /></Feld>
          <Feld label="Beschreibung" hinweis="optional"><Eingabe value={kopf.beschreibung} onChange={(e) => kopfAendern({ beschreibung: e.target.value })} /></Feld>
        </> : <>
          <Feld label="Turnus"><Auswahl value={kopf.turnus} onChange={(e) => kopfAendern({ turnus: e.target.value as Turnus })}>
            {TURNUS.map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
          </Auswahl></Feld>
          <Feld label="Erster Termin"><Eingabe type="date" required value={kopf.erster_termin} onChange={(e) => kopfAendern({ erster_termin: e.target.value })} /></Feld>
          <Feld label="Letzter Termin" hinweis="optional"><Eingabe type="date" value={kopf.letzter_termin} onChange={(e) => kopfAendern({ letzter_termin: e.target.value })} /></Feld>
        </>}
      </div>
      {(einheiten.isPending || objekte.isPending) ? <Laden /> : (
        <WeitereEinheitenAuswahl einheiten={einheiten.data ?? []} immobilien={objekte.data ?? []} ausgewaehlt={ids} onChange={auswahl} />
      )}
      {art === "vorlage" && <Serienkonto {...konten} wert={bankkontoId} aendern={setKontowahl} />}
      <BelegAuswahl label="Gemeinsamer Beleg" leer="Ohne Dokument" wert={Number(dokument) || null}
        setzen={(id) => setDokument(id ? String(id) : "")} dokumente={dokumente}
        hinweis={objektIds.length === 1 ? "Optional. Wähle ein Dokument einer beteiligten Einheit oder eines beteiligten Objekts, oder lade es hoch: es wird beim Objekt abgelegt."
          : "Optional. Wähle ein Dokument einer beteiligten Einheit oder eines beteiligten Objekts."}
        ziel={objektIds.length === 1 ? { typ: "immobilie", id: objektIds[0], kategorie: "rechnung" } : null} />
      {dokument && <a className="self-start rounded text-ink underline focus-visible:ring-2 focus-visible:ring-accent"
        href={dateiUrl(Number(dokument))} target="_blank" rel="noreferrer">Beleg öffnen</a>}
      {teile.length > 0 && <p className="m-0 text-muted">Gib Beträge oder Prozentsätze vom Gesamtbetrag an. Maßgeblich ist der Beleg.</p>}
      {(grundlage === "flaeche" || grundlage === "mea" || grundlage === "gleich") && <Button className="self-start" disabled={!gesamt || ids.length < 2 || sperren} onClick={() => {
        if (!gesamt) return;
        vorschlag.mutate({ grundlage, gesamtbetrag: gesamt, einheit_ids: ids }, {
          onSuccess: (werte) => setTeile((aktuell) => aktuell.map((p) => werte[p.einheit_id] == null ? p : ({
            ...p, modus: "betrag", wert: betragAlsText(Number(werte[p.einheit_id])),
          }))),
        });
      }}>Vorschlag für Teilbeträge übernehmen</Button>}
      {teile.map((p) => {
        const einheit = eZuId.get(p.einheit_id);
        const objekt = objekte.data?.find((o) => o.id === einheit?.immobilie_id);
        return (
          <fieldset key={p.einheit_id} className="m-0 grid min-w-0 gap-3 rounded-lg border border-line p-3 sm:grid-cols-2">
            <legend className="px-1 font-semibold">{einheit ? einheitName(einheit) : `Einheit ${p.einheit_id}`}{objekt ? ` · ${objekt.name}` : ""}</legend>
            <Feld label="Aufteilen nach">
              <Auswahl value={p.modus} onChange={(e) => setze(p.einheit_id, { modus: e.target.value as Position["modus"], wert: "" })}>
                <option value="betrag">Festem Betrag</option><option value="quote">Quote</option>
              </Auswahl>
            </Feld>
            <Feld label={p.modus === "betrag" ? "Teilbetrag (€)" : "Quote (%)"}>
              <BetragEingabe required value={p.wert} onChange={(e) => setze(p.einheit_id, { wert: e.target.value })} />
            </Feld>
            <Feld label="Kategorie"><Auswahl value={p.kategorie} onChange={(e) => setze(p.einheit_id, {
              kategorie: e.target.value, eigene_kategorie_id: "",
              umlagefaehig: kategorien.data?.grund.find((k) => k.schluessel === e.target.value)?.umlagefaehig ?? false,
            })}>
              {kategorien.data?.grund.map((k) => <option key={k.schluessel} value={k.schluessel}>{k.name}</option>)}
            </Auswahl></Feld>
            <Feld label="Eigene Kategorie" hinweis="optional"><Auswahl value={p.eigene_kategorie_id} onChange={(e) => setze(p.einheit_id, { eigene_kategorie_id: e.target.value })}>
              <option value="">Ohne eigene Kategorie</option>
              {kategorien.data?.eigene.filter((k) => k.grundkategorie === p.kategorie).map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
            </Auswahl></Feld>
            <Feld label="Positionstext" hinweis="optional"><Eingabe value={p.text} onChange={(e) => setze(p.einheit_id, { text: e.target.value })} /></Feld>
            <label className="flex items-center gap-2"><input type="checkbox" checked={p.umlagefaehig} onChange={(e) => setze(p.einheit_id, { umlagefaehig: e.target.checked })} /> Umlagefähig</label>
          </fieldset>
        );
      })}
      {fehler && <Hinweis art="fehler">{fehler.message}</Hinweis>}
      {bestaetigen && <Hinweis art="warnung">{art === "ausgabe"
        ? "Beim Auflösen werden alle Teilausgaben gelöscht."
        : "Beim Löschen entfallen die künftigen Termine. Bereits erfasste Belege bleiben erhalten."}</Hinweis>}
      <div className="flex flex-wrap justify-end gap-2">
        {gruppe && <Button className="mr-auto" variante="gefahr" disabled={sperren} onClick={() => {
          if (bestaetigen) loeschen.mutate({ art, id: gruppe.id }, { onSuccess: schliessen });
          else setBestaetigen(true);
        }}>{bestaetigen ? "Löschen bestätigen" : art === "ausgabe" ? "Gruppe auflösen" : "Vorlagengruppe löschen"}</Button>}
        <Button variante="leise" onClick={bestaetigen ? () => { setBestaetigen(false); loeschen.reset(); } : schliessen}>Abbrechen</Button>
        {!bestaetigen && <Button type="submit" variante="primaer" disabled={!ok || sperren || kategorien.isPending}>Speichern</Button>}
      </div>
    </form>
  );
}
