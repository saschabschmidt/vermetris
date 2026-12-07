import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { fristenLesen } from "../api/client";
import type { Schemas, Sitzungsfristen } from "../api/client";
import { Button, formatZeitpunkt, VermetrisLogo } from "../design";
import { PasswortZuruecksetzen } from "./PasswortZuruecksetzen";

export type Anmeldung = { status: Schemas["AuthStatusOut"]; fristen: Sitzungsfristen | null };
type Einrichtung = Schemas["TotpVorstufeOut"];
type Bestaetigung = Anmeldung & Pick<Schemas["TotpNeueAnmeldungOut"], "wiederherstellungscodes">;

const formularKlasse = "flex w-full max-w-sm flex-col gap-4 rounded-xl border border-line bg-surface p-7 shadow-sm";
const dialogFormularKlasse = "flex flex-col gap-4";
const titelKlasse = "m-0 text-xl font-semibold";

type Props = {
  startBenutzername: string;
  benutzernameGesperrt?: boolean;
  passwortGeaendert?: boolean;
  abmeldungLaeuft?: boolean;
  angemeldet: (anmeldung: Anmeldung) => void;
  dialogAktionen?: (gesperrt: boolean) => ReactNode;
};

export function Anmeldeformular({ startBenutzername, benutzernameGesperrt, passwortGeaendert, abmeldungLaeuft, angemeldet, dialogAktionen }: Props) {
  const klasse = dialogAktionen ? dialogFormularKlasse : formularKlasse;
  const Titel = dialogAktionen ? "h3" : "h1";
  const [fehler, setFehler] = useState("");
  const [benutzername, setBenutzername] = useState(startBenutzername);
  const [passwort, setPasswort] = useState("");
  const [faktorAnzeigen, setFaktorAnzeigen] = useState(false);
  const [zweiterFaktor, setZweiterFaktor] = useState("");
  const [einrichtung, setEinrichtung] = useState<Einrichtung | null>(null);
  const [bestaetigung, setBestaetigung] = useState<Bestaetigung | null>(null);
  const [zeitcode, setZeitcode] = useState("");
  const [laedt, setLaedt] = useState(false);
  const [ruecksetzung, setRuecksetzung] = useState(false);
  const [passwortGesetzt, setPasswortGesetzt] = useState(passwortGeaendert ?? false);

  const anmelden = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (laedt || abmeldungLaeuft) return;
    setPasswortGesetzt(false);
    setLaedt(true);
    setFehler("");
    try {
      const res = await fetch("/api/auth/login", { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ benutzername, passwort, zweiter_faktor: zweiterFaktor.trim() || undefined }) });
      if (res.status === 202) {
        const vor = await res.json() as Einrichtung;
        setPasswort("");
        setEinrichtung(vor);
        return;
      }
      if (res.status === 403) {
        // M-10a: Im öffentlichen Betrieb braucht die Ersteinrichtung des zweiten Faktors einen Einmalcode.
        const antwort = await res.json().catch(() => null) as { detail?: unknown } | null;
        throw new Error(typeof antwort?.detail === "string" ? antwort.detail : "Anmeldung fehlgeschlagen.");
      }
      if (!res.ok) throw new Error(res.status === 429 ? "Zu viele Versuche. Bitte später erneut anmelden." : "Anmeldung fehlgeschlagen.");
      angemeldet({ status: await res.json() as Anmeldung["status"], fristen: fristenLesen(res) });
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Anmeldung fehlgeschlagen.");
    } finally {
      setZweiterFaktor("");
      setLaedt(false);
    }
  };

  const einrichtungBestaetigen = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!einrichtung) return;
    setLaedt(true);
    setFehler("");
    try {
      const res = await fetch("/api/auth/totp/anmeldung-bestaetigen", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: einrichtung.token, code: zeitcode }),
      });
      if (res.status === 401) {
        setEinrichtung(null);
        setFehler("Die Einrichtung ist abgelaufen. Melde dich erneut an.");
        return;
      }
      if (res.status === 429) throw new Error("Zu viele Versuche. Bitte später erneut anmelden.");
      if (res.status === 422) throw new Error("Der Zeitcode ist ungültig. Prüfe den aktuellen Code in deiner Authenticator-App.");
      if (!res.ok) throw new Error("Die Einrichtung konnte gerade nicht bestätigt werden.");
      const ergebnis = await res.json() as Schemas["TotpNeueAnmeldungOut"];
      setEinrichtung(null);
      setBestaetigung({ ...ergebnis, fristen: fristenLesen(res) });
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Die Einrichtung konnte gerade nicht bestätigt werden.");
    } finally {
      setZeitcode("");
      setLaedt(false);
    }
  };

  return (
    bestaetigung ? <section className={klasse}>
      <Titel className={titelKlasse}>Wiederherstellungscodes</Titel>
      <p className="m-0 text-sm">Bewahre diese Codes sicher auf. Sie werden nur jetzt angezeigt und sind jeweils einmal verwendbar.</p>
      <ul aria-label="Wiederherstellungscodes" className="m-0 grid gap-1 p-0 font-mono text-sm">
        {bestaetigung.wiederherstellungscodes.map((code) => <li key={code} className="select-all">{code}</li>)}
      </ul>
      <Button onClick={() => angemeldet(bestaetigung)}>Weiter zum Konto</Button>
    </section> : einrichtung ? <form className={klasse} onSubmit={(e) => void einrichtungBestaetigen(e)}>
      <Titel className={titelKlasse}>{einrichtung.ersatz ? "Authenticator ersetzen" : "Authenticator einrichten"}</Titel>
      <p className="m-0 text-sm">Füge den Schlüssel in deiner Authenticator-App hinzu und bestätige den angezeigten Zeitcode.</p>
      <code aria-label="Einrichtungsschlüssel" className="select-all break-all">{einrichtung.schluessel}</code>
      <p className="m-0 text-sm text-muted">Einrichtung gültig bis {formatZeitpunkt(einrichtung.gueltig_bis)}</p>
      <label className="flex flex-col gap-1 text-sm" htmlFor="vm-neuer-zeitcode">Code aus der Authenticator-App
        <input id="vm-neuer-zeitcode" className="rounded-lg border border-line bg-bg px-3 py-2" inputMode="numeric"
          autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6}
          value={zeitcode} onChange={(e) => setZeitcode(e.target.value)} required />
      </label>
      {fehler && <p role="alert" className="text-sm text-danger">{fehler}</p>}
      <Button type="submit" disabled={laedt}>Code bestätigen</Button>
      <Button variante="leise" disabled={laedt} onClick={() => {
        setEinrichtung(null);
        setZeitcode("");
        setFehler("");
      }}>Zur Anmeldung</Button>
    </form> : ruecksetzung ? <PasswortZuruecksetzen zurueck={() => setRuecksetzung(false)} fertig={() => {
      setRuecksetzung(false);
      setPasswortGesetzt(true);
    }} /> : <form onSubmit={(e) => void anmelden(e)}
      className={klasse}>
      {!dialogAktionen && <div className="flex flex-col items-start gap-2">
        <VermetrisLogo alt="" className="h-10 w-auto" />
        <h1 className={titelKlasse}><span className="sr-only">Vermetris – </span>Anmeldung</h1>
      </div>}
      <label className="flex flex-col gap-1 text-sm" htmlFor="vm-user">Benutzername
        <input id="vm-user" className="rounded-lg border border-line bg-bg px-3 py-2" autoComplete="username"
          value={benutzername} readOnly={benutzernameGesperrt} onChange={(e) => setBenutzername(e.target.value)} required />
      </label>
      <label className="flex flex-col gap-1 text-sm" htmlFor="vm-pass">Passwort
        <input id="vm-pass" type="password" className="rounded-lg border border-line bg-bg px-3 py-2"
          value={passwort} autoComplete="current-password"
          onChange={(e) => setPasswort(e.target.value)} required />
      </label>
      {faktorAnzeigen ? <label className="flex flex-col gap-1 text-sm" htmlFor="vm-faktor">Zeit- oder Wiederherstellungscode
        <input id="vm-faktor" className="rounded-lg border border-line bg-bg px-3 py-2" autoComplete="one-time-code"
          value={zweiterFaktor} maxLength={64} onChange={(e) => setZweiterFaktor(e.target.value)} />
      </label> : <Button variante="leise" disabled={laedt} onClick={() => setFaktorAnzeigen(true)}>Zweiten Faktor eingeben</Button>}
      {fehler ? <p role="alert" className="text-sm text-danger">{fehler}</p> : null}
      {passwortGesetzt && <p role="status" className="m-0 text-sm text-ink">Das Passwort wurde gespeichert. Melde dich mit dem neuen Passwort an.</p>}
      <button type="submit" disabled={laedt || abmeldungLaeuft}
        className="rounded-lg bg-accent px-4 py-2 font-semibold text-accent-ink disabled:opacity-60">
        {laedt ? "Wird geprüft …" : "Anmelden"}
      </button>
      {dialogAktionen ? dialogAktionen(laedt || !!abmeldungLaeuft) : <Button variante="leise" disabled={laedt} onClick={() => {
        setFehler("");
        setPasswort("");
        setZweiterFaktor("");
        setPasswortGesetzt(false);
        setRuecksetzung(true);
      }}>Mit Einmalcode Passwort festlegen</Button>}
    </form>
  );
}
