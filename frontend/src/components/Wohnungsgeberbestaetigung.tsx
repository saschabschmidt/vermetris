// Wohnungsgeberbestätigung nach § 19 BMG: Vorbelegung prüfen, mitziehende Personen ergänzen, PDF herunterladen.
import { useState } from "react";
import { useWohnungsgeberEntwurf, useWohnungsgeberPdf } from "../api/wohnungsgeber";
import type { WohnungsgeberEntwurf } from "../api/wohnungsgeber";
import { Auswahl, Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, formatDatum } from "../design";

const textfeld = "w-full rounded border border-line bg-surface px-2 py-1 font-sans text-sm text-ink";

function Formular({ vertragId, entwurf, schliessen }: { vertragId: number; entwurf: WohnungsgeberEntwurf; schliessen: () => void }) {
  const pdf = useWohnungsgeberPdf(vertragId);
  const [nummer, setNummer] = useState(entwurf.einzuege.length - 1);
  const [istEigentuemer, setIstEigentuemer] = useState(!entwurf.eigentuemer);
  const [ohnePersonen, setOhnePersonen] = useState(false);
  const einzug = entwurf.einzuege[nummer];

  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        const d = new FormData(e.currentTarget);
        const text = (name: string) => String(d.get(name) ?? "").trim();
        const personen = text("personen").split("\n").map((p) => p.trim()).filter(Boolean);
        setOhnePersonen(!personen.length);
        if (!personen.length) return;
        pdf.mutate({
          einzug: text("einzug"), personen, wohnung: text("wohnung"), lage: text("lage"),
          wohnungsgeber: text("wohnungsgeber"), wohnungsgeber_anschrift: text("anschrift"),
          eigentuemer: istEigentuemer ? null : text("eigentuemer"),
        }, { onSuccess: schliessen });
      }}
    >
      <p className="m-0 text-[13px] text-muted">
        Der Mieter braucht die Bestätigung für die Anmeldung bei der Meldebehörde, innerhalb von zwei Wochen nach dem Einzug.
        Drucke sie aus und unterschreibe sie nach dem Einzug.
      </p>
      {entwurf.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
      {entwurf.einzuege.length > 1 ? (
        <Feld label="Bestätigung für" hinweis="Wer an einem anderen Tag einzieht, braucht eine eigene Bestätigung">
          <Auswahl value={nummer} onChange={(e) => setNummer(Number(e.target.value))}>
            {entwurf.einzuege.map((x, i) => <option key={x.datum} value={i}>{formatDatum(x.datum)}: {x.personen.join(", ")}</option>)}
          </Auswahl>
        </Feld>
      ) : null}
      <div key={nummer} className="grid gap-3">
        <Feld label="Tag des Einzugs" hinweis="Vorschlag aus dem Vertrag; maßgeblich ist der tatsächliche Einzug">
          <Eingabe type="date" name="einzug" required defaultValue={einzug?.datum} />
        </Feld>
        <Feld label="Eingezogene Personen" fehler={ohnePersonen ? "Mindestens eine Person ist nötig" : undefined}
          hinweis="Eine Person je Zeile, auch mitziehende Kinder und Partner ohne Mietvertrag. Ergänzte Namen werden nicht gespeichert.">
          <textarea name="personen" className={textfeld} rows={4} maxLength={2000} defaultValue={einzug?.personen.join("\n")}
            onChange={() => setOhnePersonen(false)} />
        </Feld>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Feld label="Anschrift der Wohnung" hinweis="mit der genauen Hausnummer"><Eingabe name="wohnung" required maxLength={500} defaultValue={entwurf.wohnung} /></Feld>
        <Feld label="Lage im Haus (optional)" hinweis="z. B. Wohnung 12 oder 2. OG links"><Eingabe name="lage" maxLength={200} defaultValue={entwurf.lage} /></Feld>
        <Feld label="Wohnungsgeber" hinweis="wer die Wohnung vermietet"><Eingabe name="wohnungsgeber" required maxLength={200} defaultValue={entwurf.wohnungsgeber} /></Feld>
        <Feld label="Anschrift des Wohnungsgebers">
          <textarea name="anschrift" className={textfeld} required rows={2} maxLength={500} defaultValue={entwurf.wohnungsgeber_anschrift} />
        </Feld>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={istEigentuemer} onChange={(e) => setIstEigentuemer(e.target.checked)} />
        Der Wohnungsgeber ist auch Eigentümer der Wohnung
      </label>
      {!istEigentuemer ? (
        <Feld label="Name des Eigentümers"><Eingabe name="eigentuemer" required maxLength={200} defaultValue={entwurf.eigentuemer ?? ""} /></Feld>
      ) : null}
      {pdf.isError ? <FehlerAnzeige fehler={pdf.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button onClick={schliessen} disabled={pdf.isPending}>Abbrechen</Button>
        <Button type="submit" variante="primaer" disabled={pdf.isPending}>PDF herunterladen</Button>
      </div>
    </form>
  );
}

export function WohnungsgeberDialog({ vertragId, schliessen }: { vertragId: number; schliessen: () => void }) {
  const entwurf = useWohnungsgeberEntwurf(vertragId);
  return (
    <Dialog offen breit titel="Wohnungsgeberbestätigung" beiSchliessen={schliessen}>
      {entwurf.isPending ? <Laden /> : entwurf.isError ? <FehlerAnzeige fehler={entwurf.error} erneut={() => entwurf.refetch()} /> : (
        <Formular vertragId={vertragId} entwurf={entwurf.data} schliessen={schliessen} />
      )}
    </Dialog>
  );
}
