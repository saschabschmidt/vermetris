// Lebende Referenz des Design-Systems, erreichbar unter /design.
import { useState } from "react";
import {
  Betrag,
  BetragEingabe,
  Button,
  Datum,
  Dialog,
  Eingabe,
  Feld,
  Fortschritt,
  Hinweis,
  Kennzahl,
  Panel,
  StatusAnzeige,
  Tabelle,
  Auswahl,
  VermetrisLogo,
  useDarstellung,
} from "../design";
import type { Spalte, Status } from "../design";

type Beispielzeile = {
  id: string;
  mieter: string;
  objekt: string;
  soll: number | null;
  ist: number | null;
  status: Status;
  statusText: string;
};

// Fiktive Beispieldaten, identisch mit den Entwürfen.
const zeilen: Beispielzeile[] = [
  { id: "test-krueger", mieter: "A. TEST-Krüger", objekt: "Mühlenstraße 21 · WE 12 + TG 4", soll: 640, ist: 0, status: "offen", statusText: "offen" },
  { id: "test-hoffmann", mieter: "J. TEST-Hoffmann", objekt: "Am Kanal 4 · WE 7", soll: 650, ist: 400, status: "teilweise", statusText: "teilweise · 05.11." },
  { id: "test-wagner", mieter: "L. TEST-Wagner", objekt: "Rosenhöhe 18 · WE 2", soll: null, ist: null, status: "hinweis", statusText: "Kondition fehlt" },
  { id: "test-becker", mieter: "M. TEST-Becker", objekt: "Lindenhof 12 · WE 3 + Stellplatz 14", soll: 845, ist: 845, status: "bezahlt", statusText: "bezahlt · 03.11." },
  { id: "test-nguyen", mieter: "T. TEST-Nguyen", objekt: "Parkallee 3 · WE 5", soll: 885, ist: 900, status: "ueberzahlt", statusText: "überzahlt · 02.11." },
];

const farbTokens: [string, string][] = [
  ["bg", "Hintergrund"],
  ["surface", "Fläche"],
  ["raised", "Abgesetzt"],
  ["line", "Linie"],
  ["ink", "Text"],
  ["muted", "Text leise"],
  ["accent", "Akzent"],
  ["accent-soft", "Akzent hell"],
  ["sel", "Auswahl"],
  ["ok", "bezahlt"],
  ["warn", "offen"],
  ["info", "überzahlt"],
  ["note", "Hinweis"],
  ["danger", "Fehler"],
];

export default function DesignSystem() {
  const { thema, dichte, themaWechseln, dichteWechseln, attribute } = useDarstellung();
  const [ausgewaehlt, setAusgewaehlt] = useState("test-krueger");
  const [dialogOffen, setDialogOffen] = useState(false);

  const spalten: Spalte<Beispielzeile>[] = [
    {
      kopf: "Mieter · Objekt",
      breite: "minmax(220px, 2.4fr)",
      zelle: (z) => (
        <button
          type="button"
          onClick={() => setAusgewaehlt(z.id)}
          aria-pressed={z.id === ausgewaehlt}
          className="flex flex-col items-start bg-transparent p-0 text-left text-ink"
        >
          <span className="font-semibold">{z.mieter}</span>
          <span className="text-[12.5px] text-muted">{z.objekt}</span>
        </button>
      ),
    },
    { kopf: "Soll", breite: "minmax(92px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.soll} /> },
    { kopf: "Eingegangen", breite: "minmax(92px, 1fr)", rechts: true, zelle: (z) => <Betrag wert={z.ist} /> },
    {
      kopf: "Offen",
      breite: "minmax(92px, 1fr)",
      rechts: true,
      zelle: (z) => {
        const offen = z.soll === null || z.ist === null ? null : z.soll - z.ist;
        const farbe = offen === null || offen === 0 ? "text-faint" : offen < 0 ? "text-info" : "text-warn font-medium";
        return <Betrag wert={offen} className={farbe} />;
      },
    },
    { kopf: "Status", breite: "minmax(150px, 1.3fr)", zelle: (z) => <StatusAnzeige status={z.status}>{z.statusText}</StatusAnzeige> },
  ];

  return (
    <div {...attribute} className="flex flex-col gap-6 rounded-2xl bg-bg p-6 font-sans text-sm text-ink">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <span className="text-[13px] text-muted">Vermetris</span>
          <h1 className="m-0 text-2xl font-semibold">Design-System</h1>
          <p className="m-0 text-muted">Richtung D: dicht und ruhig, hell und dunkel gleichwertig. Alle Daten sind fiktiv.</p>
        </div>
        <div className="flex gap-2">
          <Button groesse="klein" onClick={dichteWechseln}>Dichte: {dichte}</Button>
          <Button groesse="klein" onClick={themaWechseln}>{thema === "hell" ? "Dunkles Design" : "Helles Design"}</Button>
        </div>
      </header>

      <Panel titel="Marke">
        <div className="flex flex-wrap items-center gap-6 px-4 pb-4">
          <VermetrisLogo className="h-10 w-auto" />
          <VermetrisLogo art="bildmarke" alt="Vermetris-Bildmarke" className="h-10 w-10" />
        </div>
      </Panel>

      <Panel titel="Farben">
        <div className="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-3 px-4 pb-4">
          {farbTokens.map(([token, name]) => (
            <div key={token} className="flex items-center gap-3">
              <span className="h-9 w-9 shrink-0 rounded-lg border border-line" style={{ background: `var(--vm-${token})` }} />
              <span className="flex flex-col">
                <span className="font-medium">{name}</span>
                <span className="font-mono text-[12px] text-muted">{token}</span>
              </span>
            </div>
          ))}
        </div>
      </Panel>

      <Panel titel="Schrift">
        <div className="flex flex-col gap-2 px-4 pb-4">
          <span className="text-2xl font-semibold">Seitentitel 24 / halbfett</span>
          <span className="text-[15px] font-semibold">Abschnittstitel 15 / halbfett</span>
          <span>Fließtext 14 – Noch 890,00 € offen bei 2 Mietern.</span>
          <span className="text-[12.5px] text-muted">Beschriftung 12,5 / leise</span>
          <span className="font-mono tabular-nums">Beträge in Festbreite: 1.234,50 · 640,00 · −15,00</span>
        </div>
      </Panel>

      <Panel titel="Schaltflächen und Status">
        <div className="flex flex-col gap-4 px-4 pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <Button variante="primaer">640,00 € buchen</Button>
            <Button>Bearbeiten</Button>
            <Button variante="leise">Abbrechen</Button>
            <Button variante="gefahr">Löschen</Button>
            <Button variante="primaer" disabled>Nicht verfügbar</Button>
          </div>
          <div className="flex flex-wrap gap-5">
            <StatusAnzeige status="bezahlt" />
            <StatusAnzeige status="offen" />
            <StatusAnzeige status="teilweise" />
            <StatusAnzeige status="ueberzahlt" />
            <StatusAnzeige status="hinweis">Kondition fehlt</StatusAnzeige>
          </div>
        </div>
      </Panel>

      <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3">
        <Kennzahl label="Soll November" wert={<Betrag wert={4010} waehrung />} />
        <Kennzahl label="Eingegangen" wert={<Betrag wert={3135} waehrung />} hinweis={<Fortschritt wert={78} label="78 Prozent eingegangen" />} />
        <Kennzahl label="Beleihung (LTV)" wert="67,5 %" hinweis="auf 1.328.000 € Wertbasis" />
        <Kennzahl label="Stand" wert={<Datum iso="2026-11-21" />} />
      </div>

      <Panel titel="Tabelle" aktionen={<span className="text-[12.5px] text-muted">Zeilenhöhe folgt der Dichte, Namen sind auswählbar</span>}>
        <Tabelle
          spalten={spalten}
          zeilen={zeilen}
          schluessel={(z) => z.id}
          hervorgehoben={(z) => z.id === ausgewaehlt}
        />
      </Panel>

      <Panel titel="Formular und Hinweise">
        <div className="flex flex-col gap-4 px-4 pb-4">
          <div className="flex flex-wrap items-end gap-3">
            <Feld label="Gültig ab"><Eingabe type="date" defaultValue="2027-01-01" /></Feld>
            <Feld label="Kaltmiete"><BetragEingabe defaultValue="620,00" className="w-28" /></Feld>
            <Feld label="NK-Vorauszahlung" fehler="Beträge dürfen nicht negativ sein."><BetragEingabe defaultValue="-5,00" aria-invalid="true" className="w-28" /></Feld>
            <Feld label="Kategorie" hinweis="für Dokumente">
              <Auswahl defaultValue="vertrag">
                <option value="vertrag">Mietvertrag</option>
                <option value="nachtrag">Nachtrag</option>
                <option value="protokoll">Protokoll</option>
              </Auswahl>
            </Feld>
          </div>
          <Hinweis art="fehler" titel="Speichern nicht möglich">Überschneidet sich mit der Kondition ab 01.04.2025 (unbefristet).</Hinweis>
          <Hinweis art="erfolg">Alle Mieten für November sind eingegangen.</Hinweis>
          <Hinweis art="info">Für einen Vertrag fehlt die Mietkondition.</Hinweis>
          <div>
            <Button onClick={() => setDialogOffen(true)}>Dialog öffnen</Button>
          </div>
        </div>
      </Panel>

      <Dialog
        offen={dialogOffen}
        titel="Kondition beenden?"
        beiSchliessen={() => setDialogOffen(false)}
        aktionen={
          <>
            <Button variante="leise" onClick={() => setDialogOffen(false)}>Abbrechen</Button>
            <Button variante="primaer" onClick={() => setDialogOffen(false)}>Zum 31.12.2026 beenden</Button>
          </>
        }
      >
        Die aktuelle Kondition endet am Vortag der neuen. Frühere Stände bleiben erhalten.
      </Dialog>
    </div>
  );
}
