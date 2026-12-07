import { useState } from "react";
import type { FormEvent } from "react";
import { ApiFehler } from "../api/client";
import { dateiUrl, objektbelegFreigeben, useDokumente, useHochladen } from "../api/dokumente";
import type { Vorschlagsoptionen } from "../api/objektaenderungen";
import { Auswahl, Button, Eingabe, Feld, Hinweis, formatDatum } from "../design";
import { heute } from "../lib/zahlen";

export function BelegVorbereiten({ objektId, belege, aktualisieren, auswaehlen }: {
  objektId: number; belege: Vorschlagsoptionen["belege"]; aktualisieren: () => Promise<unknown>; auswaehlen: (id: number) => void;
}) {
  const dokumente = useDokumente("immobilie", objektId);
  const upload = useHochladen();
  const [auswahl, setzen] = useState("");
  const [freigabeLaedt, setFreigabeLaedt] = useState(false);
  const [fehler, setFehler] = useState("");
  const [meldung, setMeldung] = useState("");
  const moegliche = (dokumente.data ?? []).filter((d) => d.dokument_datum && d.dokument_datum <= heute()
    && !["mietvertrag", "nachtrag", "mieterhoehung", "kuendigung"].includes(d.kategorie)
    && !belege.some((b) => b.id === d.id));
  const dokument = moegliche.find((d) => d.id === Number(auswahl));

  async function hochladen(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (upload.isPending || freigabeLaedt) return;
    const form = e.currentTarget;
    const werte = new FormData(form);
    const datei = werte.get("datei");
    if (!(datei instanceof File) || !datei.size) return;
    setFehler("");
    setMeldung("");
    try {
      const gespeichert = await upload.mutateAsync({
        datei, objekt_typ: "immobilie", objekt_id: objektId, kategorie: "protokoll", dokument_datum: String(werte.get("datum")),
      });
      setzen(String(gespeichert.id));
      form.reset();
      setMeldung("Beleg hochgeladen. Prüfe Inhalt und Dateiname vor der Freigabe.");
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Der Beleg konnte nicht hochgeladen werden.");
    }
  }

  async function freigeben(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (freigabeLaedt || upload.isPending || !dokument?.dokument_datum) return;
    const form = e.currentTarget;
    const werte = new FormData(form);
    if (!werte.has("geprueft")) return;
    setFreigabeLaedt(true);
    setFehler("");
    setMeldung("");
    try {
      await objektbelegFreigeben(dokument.id, dokument.dokument_datum, String(werte.get("grundlage") ?? "").trim());
      auswaehlen(dokument.id);
      await aktualisieren();
      setzen("");
      form.reset();
      setMeldung("Der Beleg wurde freigegeben und für den Vorschlag ausgewählt.");
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Der Beleg konnte nicht freigegeben werden.");
      if (error instanceof ApiFehler && error.status === 409) await aktualisieren();
    } finally {
      setFreigabeLaedt(false);
    }
  }

  return <div className="grid gap-4 rounded-lg border border-line p-4">
    <form aria-label="Beleg hochladen" onSubmit={(e) => void hochladen(e)} className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Feld label="Datei für den Beleg"><Eingabe type="file" name="datei" accept="application/pdf,image/png,image/jpeg" required /></Feld>
        <Feld label="Dokumentdatum"><Eingabe type="date" name="datum" max={heute()} defaultValue={heute()} required /></Feld>
      </div>
      <Button type="submit" disabled={upload.isPending || freigabeLaedt} className="justify-self-start">Beleg hochladen</Button>
    </form>
    <form aria-label="Objektbeleg freigeben" onSubmit={(e) => void freigeben(e)} className="grid gap-3 border-t border-line pt-4">
      <Feld label="Beleg zur Freigabe"><Auswahl value={auswahl} onChange={(e) => setzen(e.target.value)} required>
        <option value="">Objektbeleg wählen</option>
        {moegliche.map((d) => <option key={d.id} value={d.id}>{d.dateiname} · {formatDatum(d.dokument_datum)}</option>)}
      </Auswahl></Feld>
      {dokument && <div key={dokument.id} className="grid gap-3">
        <p className="m-0 text-sm"><a href={dateiUrl(dokument.id)} target="_blank" rel="noreferrer" className="text-accent-text underline">Beleg prüfen</a>
          {" · "}Freigabe für den Belegzeitraum am {formatDatum(dokument.dokument_datum)}</p>
        <Feld label="Grundlage der Freigabe"><Eingabe name="grundlage" maxLength={2000} required /></Feld>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" name="geprueft" required className="mt-1 accent-accent" />
          Inhalt und Dateiname sind für den Objekt-Lesescope geeignet und enthalten keine gesondert geschützten Daten.</label>
        <Button type="submit" disabled={freigabeLaedt || upload.isPending} className="justify-self-start">Objektbeleg freigeben</Button>
      </div>}
    </form>
    {dokumente.isError && <Hinweis art="fehler">{dokumente.error.message}</Hinweis>}
    {fehler && <Hinweis art="fehler">{fehler}</Hinweis>}
    {meldung && <Hinweis art="erfolg">{meldung}</Hinweis>}
  </div>;
}
