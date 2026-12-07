import { useState } from "react";
import type { FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { csrfSetzen } from "../api/client";
import type { Schemas } from "../api/client";
import { totpCodesErneuern, totpEinrichtungBeginnen, totpEinrichtungBestaetigen, useTotpStatus } from "../api/konto";
import { Button, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, formatZeitpunkt } from "../design";

export function TotpEinrichtung() {
  const qc = useQueryClient();
  const status = useTotpStatus();
  const [einrichtung, setzen] = useState<Schemas["TotpEinrichtungOut"]>();
  const [codes, setCodes] = useState<string[]>();
  const [erneuern, setErneuern] = useState(false);
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");

  async function speichern(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (laedt) return;
    const formular = event.currentTarget;
    const werte = new FormData(formular);
    setLaedt(true);
    setFehler("");
    try {
      if (erneuern) {
        const antwort = await totpCodesErneuern({ passwort: String(werte.get("passwort") ?? ""), code: String(werte.get("code") ?? "") });
        setCodes(antwort.wiederherstellungscodes);
        void status.refetch();
      } else if (einrichtung) {
        const antwort = await totpEinrichtungBestaetigen(String(werte.get("code") ?? ""));
        csrfSetzen(antwort.csrf_token);
        setCodes(antwort.wiederherstellungscodes);
        setzen(undefined);
        void qc.invalidateQueries({ queryKey: ["eigene-sitzungen"] });
        void status.refetch();
      } else {
        setzen(await totpEinrichtungBeginnen(String(werte.get("passwort") ?? "")));
      }
      formular.reset();
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Einrichtung fehlgeschlagen.");
    } finally {
      setLaedt(false);
    }
  }

  return <Panel titel="Zwei-Faktor-Anmeldung">
    <div className="grid gap-3 px-4 pb-4 text-sm">
      {status.isPending && <Laden />}
      {status.isError && <FehlerAnzeige fehler={status.error} erneut={() => void status.refetch()} />}
      {codes ? <>
        <Hinweis art="erfolg">{erneuern ? "Die bisherigen Wiederherstellungscodes sind ungültig."
          : "Die Zwei-Faktor-Anmeldung ist aktiv. Bisherige Sitzungen wurden beendet."}</Hinweis>
        <p className="m-0">Speichere die Wiederherstellungscodes jetzt an einem geschützten Ort. Jeder Code ist einmal gültig und wird hier einmal angezeigt.</p>
        <ul aria-label="Wiederherstellungscodes" className="m-0 grid max-w-xl list-none gap-2 p-0 sm:grid-cols-2">
          {codes.map((code) => <li key={code}><code className="select-all">{code}</code></li>)}
        </ul>
        <Button className="justify-self-start" onClick={() => { setCodes(undefined); setErneuern(false); }}>Codes ausgeblendet</Button>
      </> : status.data?.aktiv ? <>
        <p className="m-0">Aktiv. Verbleibende Wiederherstellungscodes: {status.data.verfuegbare_codes}</p>
        {erneuern ? <form aria-label="Wiederherstellungscodes erneuern" onSubmit={(e) => void speichern(e)} className="grid max-w-lg gap-3">
          <Feld label="Aktuelles Passwort"><Eingabe type="password" name="passwort" autoComplete="current-password" maxLength={1024} required /></Feld>
          <Feld label="Frischer Code aus der Authenticator-App"><Eingabe name="code" inputMode="numeric" autoComplete="one-time-code"
            pattern="[0-9]{6}" maxLength={6} required /></Feld>
          <p className="m-0 text-muted">Verwende einen neu angezeigten Zeitcode. Bisherige Wiederherstellungscodes werden ungültig.</p>
          {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variante="primaer" disabled={laedt}>Neue Codes ausstellen</Button>
            <Button disabled={laedt} onClick={() => { setFehler(""); setErneuern(false); }}>Abbrechen</Button>
          </div>
        </form> : <Button className="justify-self-start" onClick={() => setErneuern(true)}>Wiederherstellungscodes erneuern</Button>}
      </> : status.data?.einrichtung_moeglich ? <>
        <form key={einrichtung ? "bestaetigen" : "beginnen"} aria-label="Zwei-Faktor-Anmeldung einrichten"
          onSubmit={(e) => void speichern(e)} className="grid max-w-lg gap-3">
          {einrichtung ? <>
            <p className="m-0">Trage diesen Schlüssel manuell in deine Authenticator-App ein. Wähle einen zeitbasierten Code mit sechs Stellen und 30 Sekunden.</p>
            <p className="m-0"><code aria-label="Einrichtungsschlüssel" className="select-all break-all">{einrichtung.schluessel}</code></p>
            <p className="m-0 text-muted">Einrichtung gültig bis {formatZeitpunkt(einrichtung.gueltig_bis)}</p>
            <Feld label="Code aus der Authenticator-App"><Eingabe name="code" autoComplete="one-time-code" inputMode="numeric"
              pattern="[0-9]{6}" maxLength={6} required /></Feld>
          </> : <Feld label="Passwort zur Einrichtung"><Eingabe type="password" name="passwort" required
            autoComplete="current-password" maxLength={1024} /></Feld>}
          {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variante="primaer" disabled={laedt}>{einrichtung ? "Code bestätigen" : "Einrichtung beginnen"}</Button>
            {einrichtung && <Button disabled={laedt} onClick={() => { setzen(undefined); setFehler(""); }}>Neu beginnen</Button>}
          </div>
        </form>
      </> : status.isSuccess && <p className="m-0 text-muted">Die Einrichtung benötigt eine konfigurierte Geheimnisablage.</p>}
    </div>
  </Panel>;
}
