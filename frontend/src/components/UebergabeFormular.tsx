// Übergabeprotokoll vorbereiten und die Angaben vom Papier nachtragen.
import { useState } from "react";
import type { ReactNode } from "react";
import { useDokumente } from "../api/dokumente";
import { RAUM_STATUS, UEBERGABE_ART, UNTERSCHRIFT, VORSCHADEN, WAENDE, useScanSetzen, useUebergabeSpeichern } from "../api/uebergaben";
import type { Raum, Uebergabe, UebergabeIn, UebergabeInhalt } from "../api/uebergaben";
import { Auswahl, Button, Dialog, Eingabe, Feld, Hinweis, formatDatum } from "../design";
import BelegAuswahl from "./BelegAuswahl";

const textfeld = "w-full rounded-md border border-line bg-surface px-2.5 py-1.5 font-sans text-sm text-ink focus:outline-none focus:ring-2 focus:ring-accent";
const KEIN_WANDZUSTAND = ["balkon", "loggia", "terrasse", "dachgarten", "keller", "abstellraum_ausserhalb", "dachboden", "garage", "stellplatz"];

type Listen = Pick<UebergabeInhalt, "raeume" | "schluessel" | "zaehler" | "offene_punkte">;

function Abschnitt({ titel, hinweis, children }: { titel: string; hinweis?: string; children: ReactNode }) {
  return (
    <section aria-label={titel} className="flex flex-col gap-2 border-t border-line pt-3">
      <h3 className="m-0 text-[13px] font-semibold">{titel}</h3>
      {hinweis ? <p className="m-0 text-[12.5px] text-muted">{hinweis}</p> : null}
      {children}
    </section>
  );
}

/** Scan eines alten Protokolls. Er wird sofort hinterlegt, damit er beim Abschließen schon zählt. */
function AltesProtokoll({ uebergabe: u }: { uebergabe: Uebergabe }) {
  const dokumente = useDokumente("mietvertrag", u.mietvertrag_id);
  const scan = useScanSetzen(u.id);
  const [wert, setWert] = useState(u.protokoll_dokument_id);
  return (
    <>
      <BelegAuswahl label="Altes Protokoll" wert={wert} setzen={(id) => scan.mutate(id, { onSuccess: (neu) => setWert(neu.protokoll_dokument_id) })}
        disabled={scan.isPending} dokumente={(dokumente.data ?? []).filter((d) => d.kategorie === "protokoll")} leer="Noch nicht hinterlegt"
        ziel={{ typ: "mietvertrag", id: u.mietvertrag_id, kategorie: "protokoll" }} />
      {scan.isError ? <Hinweis art="fehler">{scan.error.message}</Hinweis> : null}
    </>
  );
}

const Haken = ({ label, wert, setzen }: { label: string; wert: boolean; setzen: (wert: boolean) => void }) => (
  <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={wert} onChange={(e) => setzen(e.target.checked)} /> {label}</label>
);

function Frueher({ text, am }: { text: string | undefined; am: string | undefined }) {
  return text ? <span className="text-[12.5px] text-muted">Beim Einzug{am ? ` am ${formatDatum(am)}` : ""}: {text}</span> : null;
}

const Entfernen = ({ name, beiKlick }: { name: string; beiKlick: () => void }) =>
  <Button type="button" groesse="klein" variante="leise" aria-label={`${name || "Zeile"} entfernen`} onClick={beiKlick}>Entfernen</Button>;

export function UebergabeFormular({ uebergabe: u, schliessen }: { uebergabe: Uebergabe; schliessen: () => void }) {
  const speichern = useUebergabeSpeichern(u.id);
  const [kopf, setKopf] = useState<Omit<UebergabeIn, "inhalt">>({
    termin_am: u.termin_am, termin_uhrzeit: u.termin_uhrzeit, uebergeben_am: u.uebergeben_am, unterschrift: u.unterschrift,
    unterschrift_notiz: u.unterschrift_notiz, notiz: u.notiz,
  });
  const [inhalt, setInhalt] = useState<UebergabeInhalt>(u.inhalt);
  const [mieter, setMieter] = useState(u.inhalt.mieter.join("\n"));
  const [zeugen, setZeugen] = useState(u.inhalt.zeugen.join("\n"));
  const auszug = u.art === "auszug";
  const frueher = u.vergleich;
  const mehrere = u.einheiten.length > 1;

  const text = (feld: "mietsache" | "mietvertrag" | "zurueckgelassen" | "einbauten" | "schluesselrueckgabe" | "vermieter" | "vertretung" | "anwesende" | "neue_anschrift" | "abweichende_ansichten") =>
    ({ value: inhalt[feld], onChange: (e: { target: { value: string } }) => setInhalt((i) => ({ ...i, [feld]: e.target.value })) });
  const aendern = <K extends keyof Listen>(liste: K, id: string, werte: Partial<Listen[K][number]>) =>
    setInhalt((i) => ({ ...i, [liste]: i[liste].map((z) => (z.id === id ? { ...z, ...werte } : z)) }));
  const entfernen = (liste: keyof Listen, id: string) =>
    setInhalt((i) => ({ ...i, [liste]: (i[liste] as { id: string }[]).filter((z) => z.id !== id) }));
  const dazu = <K extends keyof Listen>(liste: K, zeile: Listen[K][number]) =>
    setInhalt((i) => ({ ...i, [liste]: [...i[liste], zeile] }));

  /** Nächste freie Kennung, z. B. „r7“. Auch eben entfernte zählen mit, sonst bekäme ein neuer Raum deren Fotos. */
  const kennung = (liste: keyof Listen, kuerzel: string) =>
    `${kuerzel}${Math.max(0, ...[...u.inhalt[liste], ...inhalt[liste]].map((z) => Number(z.id.slice(kuerzel.length)) || 0)) + 1}`;

  const absenden = async (abschliessen: boolean) => {
    const namen = (wert: string) => wert.split("\n").map((n) => n.trim()).filter(Boolean);
    const body = { ...kopf, inhalt: { ...inhalt, mieter: namen(mieter), zeugen: namen(zeugen) } };
    try {
      await speichern.mutateAsync({ body, abschliessen });
      schliessen();
    } catch {
      // Meldung erscheint unten; beim Abschließen sind die Angaben dann trotzdem gespeichert
    }
  };

  /** Zeilen je Einheit, mit eigenem Knopf zum Ergänzen. */
  const jeEinheit = <Z extends { id: string; einheit_id: number }>(zeilen: Z[], zeigen: (z: Z) => ReactNode, knopf: string, neu: (einheitId: number) => void) =>
    u.einheiten.map((e) => (
      <div key={e.id} className="flex flex-col gap-2">
        {mehrere ? <span className="text-[12.5px] font-semibold text-muted">{e.name}</span> : null}
        {zeilen.filter((z) => z.einheit_id === e.id).map(zeigen)}
        <span><Button type="button" groesse="klein" onClick={() => neu(e.id)}>{knopf}{mehrere ? ` (${e.name})` : ""}</Button></span>
      </div>
    ));

  const raumZeile = (r: Raum) => (
    <div key={r.id} role="group" aria-label={r.name || "Neuer Raum"} className="flex flex-col gap-2 rounded-lg border border-line-soft p-3">
      <div className="flex flex-wrap items-end gap-2">
        <Feld label="Raum"><Eingabe required maxLength={200} value={r.name} onChange={(e) => aendern("raeume", r.id, { name: e.target.value })} className="w-44" /></Feld>
        <Feld label="Besichtigung">
          <Auswahl value={r.status} onChange={(e) => aendern("raeume", r.id, { status: e.target.value as Raum["status"] })}>
            {Object.entries(RAUM_STATUS).filter(([wert]) => u.nachgetragen || wert !== "nicht_erwaehnt").map(([wert, titel]) => <option key={wert} value={wert}>{titel}</option>)}
          </Auswahl>
        </Feld>
        {KEIN_WANDZUSTAND.includes(r.nutzung ?? "") ? null : (
          <Feld label="Wände">
            <Auswahl value={r.waende ?? ""} onChange={(e) => aendern("raeume", r.id, { waende: (e.target.value || null) as Raum["waende"] })}>
              <option value="">keine Angabe</option>
              {Object.entries(WAENDE).filter(([wert]) => wert !== "renovierungsbeduerftig" || r.waende === wert).map(([wert, titel]) => <option key={wert} value={wert}>{titel}</option>)}
            </Auswahl>
          </Feld>
        )}
        {frueher?.vorschaeden.includes(r.id) ? (
          <Feld label="Schaden vom Einzug">
            <Auswahl value={r.vorschaden ?? ""} onChange={(e) => aendern("raeume", r.id, { vorschaden: (e.target.value || null) as Raum["vorschaden"] })}>
              <option value="">keine Angabe</option>
              {Object.entries(VORSCHADEN).map(([wert, titel]) => <option key={wert} value={wert}>{titel}</option>)}
            </Auswahl>
          </Feld>
        ) : null}
        {u.nachgetragen ? null : <span className="pb-2"><Haken label="nur teilweise besichtigt" wert={r.teilweise} setzen={(teilweise) => aendern("raeume", r.id, { teilweise })} /></span>}
        <span className="ml-auto"><Entfernen name={r.name} beiKlick={() => entfernen("raeume", r.id)} /></span>
      </div>
      <Frueher text={frueher?.raeume[r.id]} am={frueher?.uebergeben_am} />
      <div className="grid gap-2 md:grid-cols-[2fr_1fr]">
        <Feld label="Was ist aufgefallen?">
          <textarea className={textfeld} rows={2} maxLength={2000} value={r.feststellung} onChange={(e) => aendern("raeume", r.id, {
            feststellung: e.target.value, ...((r.status === "offen" || r.status === "nicht_erwaehnt") && e.target.value.trim() ? { status: "feststellung" as const } : {}),
          })} />
        </Feld>
        {u.nachgetragen ? null : (
          <Feld label="Stichworte für den Ausdruck">
            <textarea className={textfeld} rows={2} maxLength={2000} value={r.pruefen} onChange={(e) => aendern("raeume", r.id, { pruefen: e.target.value })} />
          </Feld>
        )}
      </div>
    </div>
  );

  const neuerPunkt = (vereinbarung: boolean) => dazu("offene_punkte", { id: kennung("offene_punkte", "p"), was: "", wer: "", bis: null, vereinbarung });
  const punktZeile = (p: UebergabeInhalt["offene_punkte"][number]) => (
    <div key={p.id} role="group" aria-label={p.was || "Neuer Punkt"} className="flex flex-wrap items-end gap-2">
      <Feld label="Was"><Eingabe required maxLength={500} value={p.was} onChange={(e) => aendern("offene_punkte", p.id, { was: e.target.value })} className="w-80 max-w-full" /></Feld>
      {p.vereinbarung || p.wer ? <Feld label="Wer"><Eingabe maxLength={200} value={p.wer} onChange={(e) => aendern("offene_punkte", p.id, { wer: e.target.value })} className="w-40" /></Feld> : null}
      {p.vereinbarung || p.bis ? <Feld label="Bis"><Eingabe type="date" value={p.bis ?? ""} onChange={(e) => aendern("offene_punkte", p.id, { bis: e.target.value || null })} /></Feld> : null}
      <span className="ml-auto"><Entfernen name={p.was} beiKlick={() => entfernen("offene_punkte", p.id)} /></span>
    </div>
  );

  return (
    <Dialog offen sehrBreit titel={`Übergabeprotokoll zum ${UEBERGABE_ART[u.art]}`} beiSchliessen={schliessen} schliessenGesperrt={speichern.isPending}>
      <form className="flex flex-col gap-4" onSubmit={(e) => {
        e.preventDefault();
        void absenden((e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "abschliessen");
      }}>
        <p className="m-0 text-[13px] text-muted">
          {u.nachgetragen
            ? "Lade das alte Protokoll hoch und übertrage, was beim Auszug daneben stehen soll: Zustand der Räume und Zahl der Schlüssel. Zählerstände trägst du für die Unterlagen ein. Vermetris liest den Scan nicht aus. Räume ohne Eintrag gelten als „nicht erwähnt“."
            : "Vor dem Termin: Räume, Schlüssel und Zähler anpassen, speichern und ausdrucken. Danach: die Angaben vom Papier hier nachtragen."}
        </p>
        {u.nachgetragen ? <AltesProtokoll uebergabe={u} /> : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <Feld label="Mietsache"><textarea className={textfeld} required rows={2} maxLength={2000} {...text("mietsache")} /></Feld>
          <Feld label="Mieter" hinweis="Eine Person je Zeile; jede bekommt eine Unterschriftszeile">
            <textarea className={textfeld} rows={2} value={mieter} onChange={(e) => setMieter(e.target.value)} />
          </Feld>
          <Feld label="Mietvertrag" hinweis="Datum des Vertrags und Mietbeginn"><Eingabe maxLength={200} {...text("mietvertrag")} /></Feld>
          <Feld label="Vermieter mit Anschrift"><textarea className={textfeld} rows={3} maxLength={2000} {...text("vermieter")} /></Feld>
          <Feld label="Weitere Anwesende" hinweis="auch wer für den Mieter mit Vollmacht kommt"><textarea className={textfeld} rows={3} maxLength={2000} {...text("anwesende")} /></Feld>
          <Feld label="In Vertretung des Vermieters" hinweis="Nur wenn jemand die Übergabe für dich macht. Die Unterschrift gilt dann für dich; gib eine schriftliche Vollmacht mit.">
            <Eingabe maxLength={200} {...text("vertretung")} />
          </Feld>
          <Feld label="Zeugen" hinweis="Freiwillig, eine Person je Zeile. Am besten jemand, der weder Mieter noch Vermieter ist; Vertragsparteien können im Prozess nicht Zeuge sein.">
            <textarea className={textfeld} rows={2} value={zeugen} onChange={(e) => setZeugen(e.target.value)} />
          </Feld>
        </div>
        <div className="flex flex-wrap gap-3">
          <Feld label={auszug ? "Rückgabetag" : "Schlüssel übergeben am"}
            hinweis={auszug ? "Tag, an dem du Wohnung und Schlüssel zurückbekommst; Beginn der sechs Monate nach § 548 BGB" : undefined}>
            <Eingabe type="date" value={kopf.uebergeben_am ?? ""} onChange={(e) => setKopf({ ...kopf, uebergeben_am: e.target.value || null })} />
          </Feld>
          {auszug ? <Feld label="Schlüsselrückgabe" hinweis="Wie und an wen, z. B. Briefkasten"><Eingabe maxLength={200} className="w-64" {...text("schluesselrueckgabe")} /></Feld> : null}
          <Feld label="Begehung am" hinweis={u.nachgetragen ? undefined : "Leer, wenn am selben Tag"}><Eingabe type="date" value={kopf.termin_am ?? ""} onChange={(e) => setKopf({ ...kopf, termin_am: e.target.value || null })} /></Feld>
          <Feld label="Uhrzeit"><Eingabe type="time" value={kopf.termin_uhrzeit ?? ""} onChange={(e) => setKopf({ ...kopf, termin_uhrzeit: e.target.value || null })} /></Feld>
        </div>

        <Abschnitt titel="Räume" hinweis={u.nachgetragen ? "Übertrage den Wortlaut des alten Protokolls und benenne die Räume so wie dort."
          : "Halte fest, was zu sehen ist, mit Ort und Größe, z. B. „Kratzer im Laminat vor dem Fenster, etwa 40 cm“, aber nicht, wer dafür aufkommt. Jeder Raum braucht eine Angabe, auch „nicht besichtigt“."}>
          {jeEinheit(inhalt.raeume, raumZeile, "Raum hinzufügen", (einheit_id) => dazu("raeume", {
            id: kennung("raeume", "r"), einheit_id, name: "", nutzung: null, pruefen: "Wände, Decke, Boden, Tür", status: u.nachgetragen ? "nicht_erwaehnt" : "offen", teilweise: false, vorschaden: null, waende: null, feststellung: "",
          }))}
        </Abschnitt>

        {auszug ? (
          <Abschnitt titel="Räumung" hinweis="Zurückgelassene Sachen gehören weiter dem Mieter. Halte fest, was geblieben ist, mit Menge und Raum.">
            <div className="flex flex-wrap gap-3">
              <Feld label="Geräumt">
                <Auswahl value={inhalt.raeumung ?? ""} onChange={(e) => setInhalt((i) => ({ ...i, raeumung: (e.target.value || null) as UebergabeInhalt["raeumung"] }))}>
                  <option value="">keine Angabe</option><option value="vollstaendig">vollständig geräumt</option><option value="nicht_vollstaendig">nicht vollständig geräumt</option>
                </Auswahl>
              </Feld>
              <Feld label="Reinigung">
                <Auswahl value={inhalt.reinigung ?? ""} onChange={(e) => setInhalt((i) => ({ ...i, reinigung: (e.target.value || null) as UebergabeInhalt["reinigung"] }))}>
                  <option value="">keine Angabe</option><option value="besenrein">besenrein</option><option value="nicht_besenrein">nicht besenrein</option>
                </Auswahl>
              </Feld>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Feld label="Zurückgelassene Sachen und Müll"><textarea className={textfeld} rows={2} maxLength={2000} {...text("zurueckgelassen")} /></Feld>
              <Feld label="Einbauten und Veränderungen des Mieters"><textarea className={textfeld} rows={2} maxLength={2000} {...text("einbauten")} /></Feld>
            </div>
          </Abschnitt>
        ) : null}

        <Abschnitt titel="Schlüssel">
          {jeEinheit(inhalt.schluessel, (s) => (
            <div key={s.id} role="group" aria-label={s.bezeichnung || "Neuer Schlüssel"} className="flex flex-wrap items-end gap-2">
              <Feld label="Schlüssel"><Eingabe required maxLength={200} value={s.bezeichnung} onChange={(e) => aendern("schluessel", s.id, { bezeichnung: e.target.value })} className="w-52" /></Feld>
              <Feld label={auszug ? "Zurück" : "Anzahl"}>
                <Eingabe type="number" min={0} max={99} value={s.anzahl ?? ""} className="w-20"
                  onChange={(e) => aendern("schluessel", s.id, { anzahl: e.target.value === "" ? null : Number(e.target.value) })} />
              </Feld>
              <Feld label="Anmerkung"><Eingabe maxLength={200} value={s.bemerkung} onChange={(e) => aendern("schluessel", s.id, { bemerkung: e.target.value })} className="w-64" /></Feld>
              <Frueher text={frueher?.schluessel[s.id]} am={undefined} />
              <span className="ml-auto"><Entfernen name={s.bezeichnung} beiKlick={() => entfernen("schluessel", s.id)} /></span>
            </div>
          ), "Schlüssel hinzufügen", (einheit_id) => dazu("schluessel", { id: kennung("schluessel", "s"), einheit_id, bezeichnung: "", anzahl: null, bemerkung: "" }))}
          {auszug ? <Haken label="Nach Angabe des Mieters gibt es keine weiteren Schlüssel und keine Nachschlüssel" wert={inhalt.keine_weiteren_schluessel}
            setzen={(keine_weiteren_schluessel) => setInhalt((i) => ({ ...i, keine_weiteren_schluessel }))} /> : null}
        </Abschnitt>

        <Abschnitt titel="Zählerstände" hinweis="Welche Zähler es gibt, hinterlegst du auf der Seite der Einheit unter „Zähler“. Stimmt beim Termin eine Nummer nicht mehr, ändere sie hier; beim Abschließen übernimmt Vermetris sie in die Liste.">
          {jeEinheit(inhalt.zaehler, (z) => (
            <div key={z.id} role="group" aria-label={z.bezeichnung || "Neuer Zähler"} className="flex flex-wrap items-end gap-2">
              <Feld label="Zähler"><Eingabe required maxLength={200} value={z.bezeichnung} onChange={(e) => aendern("zaehler", z.id, { bezeichnung: e.target.value })} className="w-36" /></Feld>
              <Feld label="Nummer"><Eingabe maxLength={200} value={z.nummer} onChange={(e) => aendern("zaehler", z.id, { nummer: e.target.value })} className="w-36" /></Feld>
              <Feld label="Ort"><Eingabe maxLength={200} value={z.ort} onChange={(e) => aendern("zaehler", z.id, { ort: e.target.value })} className="w-28" /></Feld>
              <Feld label="Stand"><Eingabe inputMode="decimal" maxLength={30} value={z.stand} onChange={(e) => aendern("zaehler", z.id, { stand: e.target.value })} className="w-28" /></Feld>
              <Feld label="Einheit"><Eingabe maxLength={20} value={z.masseinheit} onChange={(e) => aendern("zaehler", z.id, { masseinheit: e.target.value })} className="w-20" /></Feld>
              <Feld label="Anmerkung"><Eingabe maxLength={200} value={z.bemerkung} onChange={(e) => aendern("zaehler", z.id, { bemerkung: e.target.value })} className="w-44" /></Feld>
              <span className="ml-auto"><Entfernen name={z.bezeichnung} beiKlick={() => entfernen("zaehler", z.id)} /></span>
            </div>
          ), "Zähler hinzufügen", (einheit_id) => dazu("zaehler", { id: kennung("zaehler", "z"), einheit_id, bezeichnung: "", nummer: "", ort: "", masseinheit: "", stand: "", bemerkung: "" }))}
        </Abschnitt>

        <Abschnitt titel="Noch zu klären" hinweis="Fragen, Prüfungen oder Kostenvoranschläge. Nur festgehalten, daraus folgt keine Verpflichtung.">
          {inhalt.offene_punkte.filter((p) => !p.vereinbarung).map(punktZeile)}
          <span><Button type="button" groesse="klein" onClick={() => neuerPunkt(false)}>Punkt hinzufügen</Button></span>
        </Abschnitt>

        <Abschnitt titel="Vereinbarungen" hinweis="Nur was beide Seiten ausdrücklich vereinbart und im Protokoll eigens unterschrieben haben, z. B. „Kellerschlüssel nachreichen“. Schreib hier nichts hinein, was weitere Ansprüche ausschließt.">
          {inhalt.offene_punkte.filter((p) => p.vereinbarung).map(punktZeile)}
          <span><Button type="button" groesse="klein" onClick={() => neuerPunkt(true)}>Vereinbarung hinzufügen</Button></span>
        </Abschnitt>

        <Abschnitt titel="Abschluss">
          <div className="grid gap-3 sm:grid-cols-2">
            {auszug ? (
              <Feld label="Neue Anschrift des Mieters" hinweis={`Für Abrechnung und Kaution.${inhalt.mieter.length > 1 ? " Ziehen die Mieter an verschiedene Orte, je Person eine Zeile mit Namen." : ""}`}><textarea className={textfeld} rows={2} maxLength={2000} {...text("neue_anschrift")} /></Feld>
            ) : null}
            <Feld label="Abweichende Ansichten" hinweis="nur wenn im Protokoll von Hand etwas dazu steht; im Ausdruck gibt es kein Feld dafür"><textarea className={textfeld} rows={2} maxLength={2000} {...text("abweichende_ansichten")} /></Feld>
            <Feld label="Unterschriften">
              <Auswahl value={kopf.unterschrift} onChange={(e) => setKopf({ ...kopf, unterschrift: e.target.value as Uebergabe["unterschrift"] })}>
                {Object.entries(UNTERSCHRIFT).map(([wert, titel]) => <option key={wert} value={wert}>{titel}</option>)}
              </Auswahl>
            </Feld>
            {kopf.unterschrift === "verweigert" || kopf.unterschrift === "nicht_erschienen" ? (
              <Feld label="Grund" hinweis="Warum fehlt eine Unterschrift? Ohne Eintrag bei „Zeugen“ auch, wer den Zustand bezeugen kann.">
                <textarea className={textfeld} rows={2} maxLength={2000} value={kopf.unterschrift_notiz ?? ""} onChange={(e) => setKopf({ ...kopf, unterschrift_notiz: e.target.value })} />
              </Feld>
            ) : null}
            <Feld label="Interne Notiz" hinweis="steht nicht im Protokoll">
              <textarea className={textfeld} rows={2} maxLength={2000} value={kopf.notiz ?? ""} onChange={(e) => setKopf({ ...kopf, notiz: e.target.value })} />
            </Feld>
          </div>
          <Haken label="Der Mieter hat eine Kopie oder Fotos des Protokolls erhalten" wert={inhalt.kopie_erhalten}
            setzen={(kopie_erhalten) => setInhalt((i) => ({ ...i, kopie_erhalten }))} />
        </Abschnitt>

        {speichern.isError ? <Hinweis art="fehler" titel="Noch nicht fertig">{speichern.error.message}</Hinweis> : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variante="leise" onClick={schliessen} disabled={speichern.isPending}>Abbrechen</Button>
          <Button type="submit" value="abschliessen" disabled={speichern.isPending}>Speichern und abschließen</Button>
          <Button type="submit" value="speichern" variante="primaer" disabled={speichern.isPending}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}
