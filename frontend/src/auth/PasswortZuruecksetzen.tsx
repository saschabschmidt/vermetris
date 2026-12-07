import { useState } from "react";
import type { FormEvent } from "react";
import { api, auspacken } from "../api/client";
import { Button, Eingabe, Feld, Hinweis } from "../design";

export function PasswortZuruecksetzen({ zurueck, fertig }: { zurueck: () => void; fertig: () => void }) {
  const [code, setCode] = useState("");
  const [passwort, setPasswort] = useState("");
  const [wiederholung, setWiederholung] = useState("");
  const [laedt, setLaedt] = useState(false);
  const [fehler, setFehler] = useState("");

  async function speichern(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (laedt) return;
    if (passwort !== wiederholung) {
      setFehler("Die Passwörter stimmen nicht überein.");
      return;
    }
    setFehler("");
    setLaedt(true);
    try {
      await auspacken(api.POST("/auth/ruecksetzung", { body: { token: code.trim(), neues_passwort: passwort } }));
      fertig();
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Das Passwort konnte nicht gesetzt werden.");
    } finally {
      setLaedt(false);
    }
  }

  return (
    <form onSubmit={(e) => void speichern(e)}
      className="flex w-full max-w-sm flex-col gap-4 rounded-xl border border-line bg-surface p-7 shadow-sm">
      <h1 className="m-0 text-xl font-semibold">Passwort festlegen</h1>
      <p className="m-0 text-sm text-muted">Verwende den Einmalcode aus der Benutzerverwaltung.</p>
      <Feld label="Einmalcode">
        <Eingabe required maxLength={256} autoComplete="off" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)} />
      </Feld>
      <Feld label="Neues Passwort" hinweis="Mindestens 15 Zeichen">
        <Eingabe type="password" required minLength={15} maxLength={1024} autoComplete="new-password" value={passwort} onChange={(e) => setPasswort(e.target.value)} />
      </Feld>
      <Feld label="Neues Passwort wiederholen">
        <Eingabe type="password" required autoComplete="new-password" maxLength={1024} value={wiederholung} onChange={(e) => setWiederholung(e.target.value)} />
      </Feld>
      {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
      <Button type="submit" variante="primaer" disabled={!code.trim() || laedt}>{laedt ? "Wird gespeichert …" : "Passwort speichern"}</Button>
      <Button variante="leise" disabled={laedt} onClick={zurueck}>Zurück zur Anmeldung</Button>
    </form>
  );
}
