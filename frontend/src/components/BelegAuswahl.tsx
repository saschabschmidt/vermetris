import { useState } from "react";
import { useHochladen } from "../api/dokumente";
import type { Dokument, ZielTyp } from "../api/dokumente";
import { Auswahl, Feld, Hinweis } from "../design";

const ERLAUBT = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";

type Kurz = Pick<Dokument, "id" | "dateiname">;
export type BelegZiel = { typ: ZielTyp; id: number; kategorie: string };

export type BelegAuswahlProps = {
  label: string;
  id?: string;
  wert: number | null | undefined;
  setzen: (id: number | null) => void;
  dokumente: Kurz[];
  /** Wohin ein neu hochgeladenes Dokument gehört. Ohne Ziel gibt es nur die Auswahl. */
  ziel: BelegZiel | null;
  /** Text der leeren Option. */
  leer?: string;
  hinweis?: string;
  /** Erklärt, warum hier gerade nichts hochgeladen werden kann (nur wenn kein Ziel). */
  ohneZiel?: string;
  required?: boolean;
  disabled?: boolean;
  /** Für Tabellenzeilen: keine Feldbeschriftung, Auswahl und Hochladen nebeneinander. */
  kompakt?: boolean;
};

/**
 * Dokument wählen oder direkt hochladen. Das hochgeladene Dokument wird am Ziel
 * abgelegt und sofort ausgewählt, damit man den Dialog nicht verlassen muss.
 */
export default function BelegAuswahl({ label, id, wert, setzen, dokumente, ziel, leer = "Kein Dokument ausgewählt",
  hinweis, ohneZiel, required, disabled, kompakt }: BelegAuswahlProps) {
  const hochladen = useHochladen();
  const [neu, setNeu] = useState<Kurz | null>(null);
  const bekannt = (d: Kurz | null) => !!d && dokumente.some((x) => x.id === d.id);
  const optionen: Kurz[] = [
    ...(neu && neu.id === wert && !bekannt(neu) ? [neu] : []),
    ...(wert && !dokumente.some((d) => d.id === wert) && neu?.id !== wert ? [{ id: wert, dateiname: `Dokument ${wert}` }] : []),
    ...dokumente,
  ];
  const zielOk = ziel && ziel.id > 0 ? ziel : null;
  const gesperrt = disabled || hochladen.isPending;

  const auswahl = (
    <Auswahl id={id} aria-label={kompakt ? label : undefined} required={required} disabled={gesperrt} value={wert ?? ""}
      onChange={(e) => setzen(Number(e.target.value) || null)}>
      <option value="">{leer}</option>
      {optionen.map((d) => <option key={d.id} value={d.id}>{d.dateiname}</option>)}
    </Auswahl>
  );
  const knopf = zielOk ? (
    <label className={`inline-flex shrink-0 cursor-pointer items-center self-start rounded-lg border border-line px-3 text-[13px] text-ink hover:bg-raised focus-within:ring-2 focus-within:ring-accent ${kompakt ? "h-10" : "h-8"} ${gesperrt ? "pointer-events-none opacity-50" : ""}`}>
      {hochladen.isPending ? "Wird hochgeladen …" : kompakt ? "Hochladen" : "Neues Dokument hochladen"}
      <input type="file" accept={ERLAUBT} className="sr-only" aria-label={`${label} hochladen`} disabled={gesperrt} onChange={(e) => {
        const datei = e.target.files?.[0];
        e.target.value = "";
        if (!datei) return;
        hochladen.mutate({ datei, objekt_typ: zielOk.typ, objekt_id: zielOk.id, kategorie: zielOk.kategorie }, {
          onSuccess: (d) => { setNeu({ id: d.id, dateiname: d.dateiname }); setzen(d.id); },
        });
      }} />
    </label>
  ) : null;
  const meldungen = <>
    {hochladen.isPending ? <span role="status" className="text-[12.5px] text-muted">Datei wird hochgeladen …</span> : null}
    {hochladen.isError ? <Hinweis art="fehler" titel="Hochladen fehlgeschlagen">{hochladen.error.message}</Hinweis> : null}
  </>;

  if (kompakt) {
    return (
      <div className="flex flex-col gap-1">
        <div className="flex items-start gap-2">{auswahl}{knopf}</div>
        {meldungen}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-1">
      <Feld label={label} hinweis={[hinweis, !zielOk ? ohneZiel : undefined].filter(Boolean).join(" ") || undefined}>{auswahl}</Feld>
      {knopf}
      {meldungen}
    </div>
  );
}

/** Variante für Formulare, die ihre Werte per FormData lesen: der Wert steht im versteckten Feld `name`. */
export function BelegFeld({ name, startwert, ...rest }: Omit<BelegAuswahlProps, "wert" | "setzen"> & { name: string; startwert?: number | null }) {
  const [wert, setWert] = useState<number | null>(startwert ?? null);
  return <>
    <BelegAuswahl {...rest} wert={wert} setzen={setWert} />
    <input type="hidden" name={name} value={wert ?? ""} />
  </>;
}
