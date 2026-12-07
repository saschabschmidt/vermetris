import { useState } from "react";
import type { FormEvent } from "react";
import { ApiFehler } from "../api/client";
import { eigeneSitzungBeenden, passwortAendern, useEigeneSitzungen, useTotpStatus } from "../api/konto";
import type { Sitzung } from "../api/konto";
import { useZugriff } from "../auth/kontext";
import { TotpEinrichtung } from "../components/TotpEinrichtung";
import { Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf, Tabelle, formatZeitpunkt } from "../design";

function PasswortWechsel() {
  const { sitzungBeendet } = useZugriff();
  const totp = useTotpStatus();
  const mitFaktor = totp.data?.aktiv === true;
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");

  async function speichern(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (laedt) return;
    const formular = event.currentTarget;
    const werte = new FormData(formular);
    const bisheriges_passwort = String(werte.get("bisheriges_passwort") ?? "");
    const neues_passwort = String(werte.get("neues_passwort") ?? "");
    const zweiter_faktor = mitFaktor ? String(werte.get("zweiter_faktor") ?? "").trim() : undefined;
    if (neues_passwort !== werte.get("wiederholung")) {
      setFehler("Die Passwörter stimmen nicht überein.");
      return;
    }
    setFehler("");
    setLaedt(true);
    try {
      await passwortAendern({ bisheriges_passwort, neues_passwort, zweiter_faktor });
      formular.reset();
      sitzungBeendet("passwort_geaendert");
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Das Passwort konnte nicht geändert werden.");
    } finally {
      setLaedt(false);
    }
  }

  return (
    <Panel titel="Passwort ändern">
      <form aria-label="Passwort ändern" onSubmit={(e) => void speichern(e)} className="flex max-w-lg flex-col gap-3 px-4 pb-4">
        <p className="m-0 text-sm text-muted">Der Passwortwechsel beendet alle Sitzungen dieses Kontos. Melde dich danach mit dem neuen Passwort an.</p>
        <Feld label="Bisheriges Passwort"><Eingabe name="bisheriges_passwort" type="password" required maxLength={1024} autoComplete="current-password" /></Feld>
        <Feld label="Neues Passwort" hinweis="Mindestens 15 Zeichen"><Eingabe name="neues_passwort" type="password" required minLength={15} maxLength={1024} autoComplete="new-password" /></Feld>
        <Feld label="Neues Passwort wiederholen"><Eingabe name="wiederholung" type="password" required maxLength={1024} autoComplete="new-password" /></Feld>
        {mitFaktor && (
          <Feld label="Einmalcode" hinweis="Aktueller Code aus deiner Authenticator-App">
            <Eingabe name="zweiter_faktor" required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" />
          </Feld>
        )}
        {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
        <Button type="submit" variante="primaer" className="self-start" disabled={laedt || totp.isLoading}>{laedt ? "Wird gespeichert …" : "Passwort ändern"}</Button>
      </form>
    </Panel>
  );
}

function EigeneSitzungen() {
  const { sitzungBeendet } = useZugriff();
  const sitzungen = useEigeneSitzungen();
  const [auswahl, setAuswahl] = useState<Sitzung>();
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  const [meldung, setMeldung] = useState("");

  async function beenden(ausgewaehlt: Sitzung) {
    if (laedt) return;
    setFehler("");
    setLaedt(true);
    try {
      await eigeneSitzungBeenden(ausgewaehlt.referenz);
      if (ausgewaehlt.aktuell) {
        sitzungBeendet();
        return;
      }
      setAuswahl(undefined);
      setMeldung("Sitzung beendet.");
      await sitzungen.refetch();
    } catch (error) {
      if (error instanceof ApiFehler && error.status === 404) {
        setAuswahl(undefined);
        setMeldung("Die Sitzung ist bereits beendet.");
        await sitzungen.refetch();
      } else {
        setFehler(error instanceof Error ? error.message : "Die Sitzung konnte nicht beendet werden.");
      }
    } finally {
      setLaedt(false);
    }
  }

  return (
    <Panel titel="Meine Sitzungen" aktionen={
      <Button groesse="klein" disabled={sitzungen.isFetching} onClick={() => void sitzungen.refetch()}>Sitzungen aktualisieren</Button>
    }>
      {sitzungen.isPending && <Laden />}
      {sitzungen.isError && <FehlerAnzeige fehler={sitzungen.error} erneut={() => void sitzungen.refetch()} />}
      {meldung && <div className="px-4 pb-3"><Hinweis art="erfolg">{meldung}</Hinweis></div>}
      {sitzungen.isSuccess && <Tabelle mindestbreite={835} zeilen={sitzungen.data} schluessel={(s) => s.referenz}
        hervorgehoben={(s) => s.aktuell} leer="Keine aktiven Sitzungen." spalten={[
          { kopf: "Browser", breite: "minmax(135px, 1fr)", zelle: (s) => <div className="flex flex-col gap-0.5">
            {s.browser ?? "Unbekannter Browser"}{s.aktuell && <span className="text-xs text-muted">Diese Sitzung</span>}
          </div> },
          { kopf: "Angemeldet seit", breite: "minmax(135px, 1fr)", zelle: (s) => formatZeitpunkt(s.erstellt_am) },
          { kopf: "Letzte Aktivität", breite: "minmax(135px, 1fr)", zelle: (s) => formatZeitpunkt(s.zuletzt_aktiv) },
          { kopf: "Ablauf bei Inaktivität", breite: "minmax(135px, 1fr)", zelle: (s) => formatZeitpunkt(s.leerlauf_bis) },
          { kopf: "Spätestes Ende", breite: "minmax(135px, 1fr)", zelle: (s) => formatZeitpunkt(s.gueltig_bis) },
          { kopf: "Aktion", breite: "150px", zelle: (s) => <Button groesse="klein" disabled={laedt} onClick={() => {
            setFehler("");
            setMeldung("");
            setAuswahl(s);
          }}>{s.aktuell ? "Hier abmelden" : "Sitzung beenden"}</Button> },
        ]} />}
      {auswahl && <Dialog offen titel={auswahl.aktuell ? "Diese Sitzung beenden" : "Sitzung beenden"}
        beiSchliessen={() => setAuswahl(undefined)} schliessenGesperrt={laedt}
        aktionen={<>
          <Button variante="leise" disabled={laedt} onClick={() => setAuswahl(undefined)}>Abbrechen</Button>
          <Button variante="primaer" disabled={laedt} onClick={() => void beenden(auswahl)}>Beenden</Button>
        </>}>
        <div className="flex flex-col gap-3">
          <p className="m-0">{auswahl.aktuell ? "Du wirst in diesem Browser abgemeldet." : `Die Anmeldung in dieser Sitzung (${auswahl.browser ?? "unbekannter Browser"}) wird beendet.`}</p>
          {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
        </div>
      </Dialog>}
    </Panel>
  );
}

export default function MeinKonto() {
  const { benutzername } = useZugriff();
  return <>
    <SeitenKopf titel="Mein Konto" unter={benutzername ? <>Angemeldet als <strong>{benutzername}</strong></> : undefined} />
    <PasswortWechsel />
    <TotpEinrichtung />
    <EigeneSitzungen />
  </>;
}
