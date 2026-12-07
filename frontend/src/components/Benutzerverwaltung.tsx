import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  benutzerAktion, benutzerAnlegen, benutzerAendern, benutzerRolleSetzen, benutzerRuecksetzen,
  benutzerSchluessel, benutzerZuordnen, benutzerZuordnungWiderrufen, useBenutzer, useBenutzerZuordnungen,
} from "../api/benutzer";
import type { Benutzer, Rolle, Ruecksetzung } from "../api/benutzer";
import { useEigentuemer } from "../api/eigentum";
import { useZugriff } from "../auth/kontext";
import { Auswahl, Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, Tabelle, formatDatum, formatZeitpunkt, utcZeit } from "../design";
import { heute } from "../lib/zahlen";

const rollen = { admin: "Administrator", eigentuemer: "Eigentümer" } as const;
type Code = Ruecksetzung & { login: string };
type Auftrag = { titel: string; hinweis: string; ausfuehren: () => Promise<void> };
type FormSpeichern = { login: string; anzeigename: string; rolle: Rolle };

function kontostatus(konto: Benutzer) {
  if (!konto.aktiv) return "Deaktiviert";
  if (konto.gesperrt_bis && utcZeit(konto.gesperrt_bis).getTime() > Date.now()) return "Gesperrt";
  return konto.muss_passwort_aendern ? "Passwort ausstehend" : "Aktiv";
}

function fehlertext(fehler: unknown) {
  return fehler instanceof Error ? fehler.message : "Die Änderung konnte nicht gespeichert werden.";
}

function Rollenwahl({ vorgabe }: { vorgabe: Rolle }) {
  return (
    <Feld label="Rolle">
      <Auswahl name="rolle" defaultValue={vorgabe}>
        <option value="eigentuemer">{rollen.eigentuemer}</option>
        <option value="admin">{rollen.admin}</option>
      </Auswahl>
    </Feld>
  );
}

function KontoDialog({ konto, speichern, schliessen }: {
  konto?: Benutzer; speichern: (werte: FormSpeichern) => Promise<void>; schliessen: () => void;
}) {
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  const titel = konto ? "Kontodaten bearbeiten" : "Benutzer anlegen";

  async function senden(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (laedt) return;
    const felder = new FormData(e.currentTarget);
    const rolle = felder.get("rolle") === "admin" ? "admin" : "eigentuemer";
    setLaedt(true);
    setFehler("");
    try {
      await speichern({ login: String(felder.get("login")).trim(), anzeigename: String(felder.get("anzeigename")).trim(), rolle });
    } catch (error) {
      setFehler(fehlertext(error));
    } finally {
      setLaedt(false);
    }
  }

  return (
    <Dialog offen titel={titel} beiSchliessen={schliessen} schliessenGesperrt={laedt}>
      <form aria-label={titel} onSubmit={(e) => void senden(e)} className="flex flex-col gap-4">
        <Feld label="Benutzername"><Eingabe name="login" maxLength={128} required autoFocus autoComplete="off" defaultValue={konto?.login} /></Feld>
        <Feld label="Anzeigename"><Eingabe name="anzeigename" maxLength={128} required autoComplete="off" defaultValue={konto?.anzeigename} /></Feld>
        {!konto && <Rollenwahl vorgabe="eigentuemer" />}
        {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
        <div className="flex justify-end gap-2">
          <Button variante="leise" disabled={laedt} onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={laedt}>{konto ? "Speichern" : "Anlegen"}</Button>
        </div>
      </form>
    </Dialog>
  );
}

function CodeDialog({ code, schliessen }: { code: Code; schliessen: () => void }) {
  const feld = useRef<HTMLInputElement>(null);
  const [info, setInfo] = useState("");
  async function kopieren() {
    try {
      await navigator.clipboard.writeText(code.token);
      setInfo("Einmalcode kopiert.");
    } catch {
      feld.current?.focus();
      feld.current?.select();
      setInfo("Einmalcode markiert. Kopiere ihn mit der Kopierfunktion deines Geräts.");
    }
  }
  return (
    <Dialog offen titel="Einmalcode für die Passwortvergabe" beiSchliessen={schliessen}
      aktionen={<><Button onClick={() => void kopieren()}>Code kopieren</Button><Button variante="primaer" onClick={schliessen}>Schließen</Button></>}>
      <div className="flex flex-col gap-3">
        <p className="m-0">Gib den Code an <strong>{code.login}</strong> weiter. Er gilt bis {formatZeitpunkt(code.gueltig_bis)} und kann einmal eingelöst werden.</p>
        <Feld label="Einmalcode" hinweis="Der Code wird nur hier angezeigt.">
          <Eingabe ref={feld} value={code.token} readOnly autoComplete="off" spellCheck={false} className="w-full font-mono" />
        </Feld>
        {info && <p role="status" className="m-0 text-muted">{info}</p>}
      </div>
    </Dialog>
  );
}

function AktionDialog({ auftrag, schliessen }: { auftrag: Auftrag; schliessen: () => void }) {
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  async function bestaetigen() {
    if (laedt) return;
    setLaedt(true);
    setFehler("");
    try {
      await auftrag.ausfuehren();
      schliessen();
    } catch (error) {
      setFehler(fehlertext(error));
    } finally {
      setLaedt(false);
    }
  }
  return (
    <Dialog offen titel={auftrag.titel} beiSchliessen={schliessen} schliessenGesperrt={laedt}
      aktionen={<><Button variante="leise" disabled={laedt} onClick={schliessen}>Abbrechen</Button>
        <Button variante="primaer" disabled={laedt} onClick={() => void bestaetigen()}>Bestätigen</Button></>}>
      <div className="flex flex-col gap-3">
        <p className="m-0">{auftrag.hinweis}</p>
        {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
      </div>
    </Dialog>
  );
}

function Zuordnungen({ konto, bestaetigen }: { konto: Benutzer; bestaetigen: (auftrag: Auftrag) => void }) {
  const zuordnungen = useBenutzerZuordnungen(konto.id);
  const eigentuemer = useEigentuemer();
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  const [gespeichert, setGespeichert] = useState(false);
  const zuordnen = konto.aktiv && konto.rollen.includes("eigentuemer");
  const personenname = (id: number) => eigentuemer.data?.find((person) => person.id === id)?.name ?? `Eigentümer ${id}`;

  async function anlegen(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (laedt) return;
    const formular = e.currentTarget;
    const felder = new FormData(formular);
    const datum = (feld: string) => String(felder.get(feld) ?? "");
    const gueltig_ab = datum("gueltig_ab");
    const gueltig_bis = datum("gueltig_bis");
    const daten_ab = datum("daten_ab");
    const daten_bis = datum("daten_bis");
    setFehler("");
    setGespeichert(false);
    if ((gueltig_bis && gueltig_bis < gueltig_ab) || (daten_ab && daten_bis && daten_bis < daten_ab)) {
      setFehler("Das Ende eines Zeitraums muss am oder nach seinem Beginn liegen.");
      return;
    }
    setLaedt(true);
    try {
      await benutzerZuordnen(konto.id, {
        eigentuemer_id: Number(felder.get("eigentuemer_id")), gueltig_ab, gueltig_bis: gueltig_bis || null,
        daten_ab: daten_ab || null, daten_bis: daten_bis || null,
      });
      formular.reset();
      await zuordnungen.refetch();
      setGespeichert(true);
    } catch (error) {
      setFehler(fehlertext(error));
    } finally {
      setLaedt(false);
    }
  }

  const intervall = (ab: string | null | undefined, bis: string | null | undefined) =>
    `${ab ? formatDatum(ab) : "offen"} bis ${bis ? formatDatum(bis) : "offen"}`;

  return (
    <Panel titel="Eigentümerzuordnungen">
      {zuordnungen.isPending && <Laden />}
      {zuordnungen.isError && <FehlerAnzeige fehler={zuordnungen.error} erneut={() => void zuordnungen.refetch()} />}
      {eigentuemer.isError && <FehlerAnzeige fehler={eigentuemer.error} erneut={() => void eigentuemer.refetch()} />}
      {zuordnungen.data && <Tabelle zeilen={zuordnungen.data} schluessel={(z) => z.id} leer="Keine Eigentümerzuordnungen." spalten={[
        { kopf: "Eigentümer", breite: "minmax(150px, 1fr)", zelle: (z) => personenname(z.eigentuemer_id) },
        { kopf: "Zugriff gültig", breite: "minmax(175px, 1fr)", zelle: (z) => intervall(z.gueltig_ab, z.gueltig_bis) },
        { kopf: "Datenzeitraum", breite: "minmax(175px, 1fr)", zelle: (z) => intervall(z.daten_ab, z.daten_bis) },
        { kopf: "Status und Aktion", breite: "minmax(170px, 1fr)", zelle: (z) => z.widerrufen_am
          ? <span>Widerrufen am {formatZeitpunkt(z.widerrufen_am)}</span>
          : <Button groesse="klein" disabled={laedt} onClick={() => bestaetigen({
            titel: "Eigentümerzuordnung widerrufen",
            hinweis: `Die Zuordnung zu ${personenname(z.eigentuemer_id)} wird widerrufen. Offene Sitzungen von ${konto.login} enden.`,
            ausfuehren: async () => { await benutzerZuordnungWiderrufen(konto.id, z.id); await zuordnungen.refetch(); },
          })}>Widerrufen</Button> },
      ]} />}
      {zuordnen && eigentuemer.isPending && <Laden text="Eigentümer werden geladen …" />}
      {zuordnen && eigentuemer.data?.length === 0 &&
        <p className="px-4 text-sm text-muted">Lege zuerst beim Objekt einen Eigentümer an.</p>}
      {zuordnen && eigentuemer.data && eigentuemer.data.length > 0 &&
        <form aria-label="Eigentümer zuordnen" onSubmit={(e) => void anlegen(e)} className="flex flex-col gap-3 p-4">
          <p className="m-0 text-sm text-muted">Die Gültigkeit bestimmt, wann der Zugriff möglich ist. Der Datenzeitraum begrenzt die einsehbaren Eigentumszeiträume zusätzlich. Eine neue Zuordnung beendet offene Sitzungen dieses Kontos.</p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Feld label="Eigentümer">
              <Auswahl name="eigentuemer_id" defaultValue="" required>
                <option value="">Bitte wählen</option>
                {eigentuemer.data.map((person) => <option key={person.id} value={person.id}>{person.name} (#{person.id})</option>)}
              </Auswahl>
            </Feld>
            <Feld label="Gültig ab"><Eingabe type="date" name="gueltig_ab" defaultValue={heute()} required /></Feld>
            <Feld label="Gültig bis" hinweis="optional"><Eingabe type="date" name="gueltig_bis" /></Feld>
            <Feld label="Daten ab" hinweis="optional"><Eingabe type="date" name="daten_ab" /></Feld>
            <Feld label="Daten bis" hinweis="optional"><Eingabe type="date" name="daten_bis" /></Feld>
          </div>
          {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
          {gespeichert && <Hinweis art="erfolg">Eigentümer zugeordnet.</Hinweis>}
          <Button type="submit" className="self-start" disabled={laedt}>Zuordnen</Button>
        </form>}
    </Panel>
  );
}

export function Benutzerverwaltung() {
  const { benutzername } = useZugriff();
  const konten = useBenutzer();
  const qc = useQueryClient();
  const [auswahl, setAuswahl] = useState<number>();
  const [dialog, setDialog] = useState<"neu" | "bearbeiten">();
  const [auftrag, setAuftrag] = useState<Auftrag>();
  const [code, setCode] = useState<Code>();
  const [meldung, setMeldung] = useState("");
  const konto = konten.data?.find((eintrag) => eintrag.id === auswahl);
  const selbst = konto?.login === benutzername;
  const aktualisieren = () => qc.invalidateQueries({ queryKey: benutzerSchluessel });

  async function speichern({ login, anzeigename, rolle }: FormSpeichern) {
    if (dialog === "neu") {
      const neu = await benutzerAnlegen({ login, anzeigename, rolle });
      setDialog(undefined);
      setAuswahl(neu.benutzer_id);
      setCode({ ...neu, login });
      setMeldung("");
    } else if (konto) {
      await benutzerAendern(konto.id, { login, anzeigename });
      setDialog(undefined);
      setMeldung("Kontodaten gespeichert.");
    }
    await aktualisieren();
  }

  function kontoaktion(titel: string, hinweis: string, ausfuehren: () => Promise<void>, erfolg: string) {
    setMeldung("");
    setAuftrag({ titel, hinweis, ausfuehren: async () => {
      await ausfuehren();
      setMeldung(erfolg);
      await aktualisieren();
    } });
  }

  function rolleAendern(e: FormEvent<HTMLFormElement>, ziel: Benutzer) {
    e.preventDefault();
    const rolle = new FormData(e.currentTarget).get("rolle") === "admin" ? "admin" : "eigentuemer";
    if (ziel.rollen.includes(rolle)) return;
    kontoaktion("Rolle ändern", `${ziel.login} erhält die Rolle „${rollen[rolle]}“. Offene Sitzungen enden und ausstehende Einmalcodes werden ungültig.`,
      () => benutzerRolleSetzen(ziel.id, rolle), "Rolle gespeichert.");
  }

  return (
    <div className="flex flex-col gap-4">
      <Panel titel="Benutzerverwaltung" aktionen={<Button variante="primaer" onClick={() => setDialog("neu")}>Benutzer anlegen</Button>}>
        {konten.isPending && <Laden />}
        {konten.isError && <FehlerAnzeige fehler={konten.error} erneut={() => void konten.refetch()} />}
        {konten.data && <Tabelle zeilen={konten.data} schluessel={(b) => b.id} hervorgehoben={(b) => b.id === auswahl} spalten={[
          { kopf: "Anzeigename", breite: "minmax(150px, 1.3fr)", zelle: (b) => b.anzeigename },
          { kopf: "Benutzername", breite: "minmax(145px, 1fr)", zelle: (b) => b.login },
          { kopf: "Rolle", breite: "135px", zelle: (b) => b.rollen.map((r) => rollen[r as Rolle] ?? r).join(", ") || "–" },
          { kopf: "Status", breite: "155px", zelle: kontostatus },
          { kopf: "Aktion", breite: "110px", zelle: (b) => <Button groesse="klein" aria-label={`${b.login} verwalten`} onClick={() => {
            setAuswahl(b.id);
            setMeldung("");
          }}>Verwalten</Button> },
        ]} />}
      </Panel>
      {meldung && <Hinweis art="erfolg">{meldung}</Hinweis>}
      {konto && <>
        <Panel titel={`Konto von ${konto.login}`} aktionen={<Button groesse="klein" onClick={() => setDialog("bearbeiten")}>Kontodaten bearbeiten</Button>}>
          {konto.aktiv && <div className="flex flex-col gap-4 px-4 pb-4">
            <form key={`${konto.id}:${konto.rollen.join(",")}`} aria-label="Rolle ändern" onSubmit={(e) => rolleAendern(e, konto)} className="flex flex-wrap items-end gap-3">
              <Rollenwahl vorgabe={konto.rollen.includes("admin") ? "admin" : "eigentuemer"} />
              <Button type="submit">Rolle ändern</Button>
            </form>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => kontoaktion("Sitzungen beenden", `Alle offenen Sitzungen für ${konto.login} enden.`,
                () => benutzerAktion(konto.id, "sitzungen"), "Sitzungen beendet.")}>Sitzungen beenden</Button>
              {kontostatus(konto) === "Gesperrt" && <Button onClick={() => kontoaktion("Konto entsperren", `Die Anmeldesperre für ${konto.login} wird aufgehoben.`,
                () => benutzerAktion(konto.id, "entsperren"), "Konto entsperrt.")}>Konto entsperren</Button>}
              {!selbst && <Button onClick={() => kontoaktion("Passwort zurücksetzen", `Für ${konto.login} wird ein neuer Einmalcode erstellt. Offene Sitzungen enden.`, async () => {
                const neu = await benutzerRuecksetzen(konto.id);
                setCode({ ...neu, login: konto.login });
              }, "Einmalcode erstellt.")}>Passwort zurücksetzen</Button>}
              <Button variante="gefahr" onClick={() => kontoaktion("Konto deaktivieren",
                `Die Anmeldung für ${konto.login} wird gesperrt. Offene Sitzungen enden.`,
                () => benutzerAktion(konto.id, "deaktivieren"), "Konto deaktiviert.")}>Konto deaktivieren</Button>
            </div>
          </div>}
        </Panel>
        <Zuordnungen key={konto.id} konto={konto} bestaetigen={setAuftrag} />
      </>}
      {dialog && <KontoDialog konto={dialog === "bearbeiten" ? konto : undefined} speichern={speichern} schliessen={() => setDialog(undefined)} />}
      {auftrag && <AktionDialog auftrag={auftrag} schliessen={() => setAuftrag(undefined)} />}
      {code && !auftrag && <CodeDialog code={code} schliessen={() => setCode(undefined)} />}
    </div>
  );
}
