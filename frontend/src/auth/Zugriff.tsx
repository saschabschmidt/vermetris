import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { csrfLesen, csrfSetzen, fristenLesen } from "../api/client";
import type { Schemas, Sitzungsfristen } from "../api/client";
import { queryClient } from "../api/queryClient";
import { Button, Dialog, useDarstellung } from "../design";
import { erwerbsentwurfEntfernen } from "../lib/erwerbsentwurf";
import { neuLadenOhneRueckfrage } from "../lib/verlustschutz";
import { Anmeldeformular } from "./Anmeldeformular";
import type { Anmeldung } from "./Anmeldeformular";
import { Sitzungswarnung } from "./Sitzungswarnung";
import { ZugriffKontext, useZugriff } from "./kontext";

type Status = Schemas["AuthStatusOut"];
const abgemeldet: Status = { enabled: true, authenticated: false, benutzername: null, csrf_token: null, ist_admin: false };

export function AbmeldenKnopf({ schmal }: { schmal: boolean }) {
  const { enabled, abmelden } = useZugriff();
  if (!enabled) return null;
  return (
    <button type="button" onClick={() => void abmelden()} title="Sitzung beenden"
      className="rounded-lg px-3 py-2 text-left text-[13px] text-muted hover:bg-raised hover:text-ink focus-visible:ring-2 focus-visible:ring-accent">
      {schmal ? "↪" : "Abmelden"}
    </button>
  );
}

export function Zugriff({ children }: { children: ReactNode }) {
  const { attribute } = useDarstellung();
  const [status, setStatus] = useState<Status | null>(null);
  const [startFehler, setStartFehler] = useState("");
  const [letzterBenutzer, setLetzterBenutzer] = useState("admin");
  const [fristen, setFristen] = useState<Sitzungsfristen | null>(null);
  const [abgelaufen, setAbgelaufen] = useState(false);
  const [andererBenutzer, setAndererBenutzer] = useState(false);
  const [wiederAngemeldet, setWiederAngemeldet] = useState(false);
  const [passwortGeaendert, setPasswortGeaendert] = useState(false);
  const [abmeldungLaeuft, setAbmeldungLaeuft] = useState(false);

  const sitzungBeendet = useCallback((grund?: "passwort_geaendert") => {
    csrfSetzen(null);
    queryClient.clear();
    erwerbsentwurfEntfernen();
    setStatus(abgemeldet);
    setFristen(null);
    setAbgelaufen(false);
    setAndererBenutzer(false);
    setWiederAngemeldet(false);
    setPasswortGeaendert(grund === "passwort_geaendert");
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/auth/status", { credentials: "same-origin", cache: "no-store", signal: controller.signal })
      .then(async (res): Promise<Anmeldung> => {
        if (res.status === 401) return { status: abgemeldet, fristen: null };
        if (!res.ok) throw new Error("Anmeldestatus nicht erreichbar.");
        return { status: await res.json() as Status, fristen: fristenLesen(res) };
      })
      .then(({ status: neu, fristen }) => {
        if (controller.signal.aborted) return;
        csrfSetzen(neu.csrf_token);
        setStatus(neu);
        setFristen(fristen);
        if (neu.benutzername) setLetzterBenutzer(neu.benutzername);
      })
      .catch((e: unknown) => {
        if (!controller.signal.aborted) setStartFehler(e instanceof Error ? e.message : "Verbindungsfehler");
      });
    const verloren = () => {
      void queryClient.cancelQueries();
      setAbgelaufen(true);
      setWiederAngemeldet(false);
    };
    const fristenAktualisieren = (event: Event) => {
      setFristen((event as CustomEvent<Sitzungsfristen>).detail);
    };
    window.addEventListener("vermetris:unauthorized", verloren);
    window.addEventListener("vermetris:sitzungsfristen", fristenAktualisieren);
    return () => {
      controller.abort();
      window.removeEventListener("vermetris:unauthorized", verloren);
      window.removeEventListener("vermetris:sitzungsfristen", fristenAktualisieren);
    };
  }, []);

  const angemeldet = ({ status: neu, fristen }: Anmeldung) => {
    const kontoGewechselt = abgelaufen && neu.benutzername !== status?.benutzername;
    if (kontoGewechselt) erwerbsentwurfEntfernen();
    if (andererBenutzer || kontoGewechselt) {
      neuLadenOhneRueckfrage();
      return;
    }
    csrfSetzen(neu.csrf_token);
    setStatus(neu);
    setFristen(fristen);
    setPasswortGeaendert(false);
    if (neu.benutzername) setLetzterBenutzer(neu.benutzername);
    if (abgelaufen) {
      void queryClient.invalidateQueries();
      setAbgelaufen(false);
      setWiederAngemeldet(true);
    } else {
      queryClient.clear();
    }
  };

  const abmelden = async () => {
    if (abmeldungLaeuft) return;
    setAbmeldungLaeuft(true);
    try {
      await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin",
        headers: { "X-Vermetris-CSRF": csrfLesen() } });
    } finally {
      sitzungBeendet();
      setAbmeldungLaeuft(false);
    }
  };

  if (!status) return startFehler
    ? <div role="alert" className="p-8 text-danger">API nicht erreichbar: {startFehler}</div>
    : <div role="status" className="p-8">Anmeldestatus wird geladen …</div>;

  if (status.enabled && !status.authenticated) return (
    <main {...attribute} className="flex min-h-screen items-center justify-center bg-bg p-4 font-sans text-ink">
      <Anmeldeformular startBenutzername={letzterBenutzer} passwortGeaendert={passwortGeaendert} angemeldet={angemeldet} />
    </main>
  );

  return (
    <ZugriffKontext.Provider value={{ enabled: status.enabled, istAdmin: !status.enabled || status.ist_admin, benutzername: status.benutzername, abmelden, sitzungBeendet }}>
      {!abgelaufen && <Sitzungswarnung fristen={fristen} />}
      {wiederAngemeldet && <div {...attribute} className="sticky top-0 z-40 flex flex-wrap items-center justify-center gap-2 border-b border-line bg-surface px-4 py-2 font-sans text-sm text-ink">
        <span role="status">Wieder angemeldet – bitte die letzte Aktion (z. B. Speichern) erneut ausführen.</span>
        <Button variante="leise" onClick={() => setWiederAngemeldet(false)}>Hinweis schließen</Button>
      </div>}
      {children}
      {abgelaufen && <div {...attribute} className="font-sans">
        <Dialog offen titel="Sitzung abgelaufen – bitte erneut anmelden" beiSchliessen={() => {}} schliessenGesperrt ohneVerlustschutz>
          <Anmeldeformular key={String(andererBenutzer)}
            startBenutzername={andererBenutzer ? "" : status.benutzername ?? letzterBenutzer}
            benutzernameGesperrt={!andererBenutzer} abmeldungLaeuft={abmeldungLaeuft} angemeldet={angemeldet}
            dialogAktionen={(gesperrt) => <div className="flex flex-wrap justify-between gap-2">
              <a href="#andere-anmeldung" className="self-center text-accent underline" aria-disabled={gesperrt}
                onClick={(event) => {
                  event.preventDefault();
                  if (!gesperrt) setAndererBenutzer(!andererBenutzer);
                }}>
                {andererBenutzer ? "Zum bisherigen Benutzer" : "Als anderer Benutzer anmelden"}
              </a>
              <Button variante="leise" disabled={gesperrt} onClick={() => void abmelden()}>Abmelden</Button>
            </div>} />
        </Dialog>
      </div>}
    </ZugriffKontext.Provider>
  );
}
