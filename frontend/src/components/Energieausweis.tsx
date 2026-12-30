import { useState } from "react";
import type { FormEvent } from "react";
import { useEnergieausweis, useEnergieausweisSpeichern } from "../api/bankcheckliste";
import type { Energieausweis } from "../api/bankcheckliste";
import { Auswahl, BetragEingabe, Button, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel } from "../design";
import { betragAlsText, parseBetrag } from "../lib/zahlen";

const KLASSEN = ["A+", "A", "B", "C", "D", "E", "F", "G", "H"] as const;

/** Zehn Jahre ab Ausstellung (§ 79 GModG); der 29. Februar rückt auf den 28. */
function gueltigBis(ausgestellt: string): string {
  const [jahr, monat, tag] = ausgestellt.split("-").map(Number);
  const letzter = new Date(Date.UTC(jahr + 10, monat, 0)).getUTCDate();
  return `${jahr + 10}-${String(monat).padStart(2, "0")}-${String(Math.min(tag, letzter)).padStart(2, "0")}`;
}

function Formular({ immobilieId, a }: { immobilieId: number; a: Energieausweis }) {
  const speichern = useEnergieausweisSpeichern(immobilieId);
  const [w, setW] = useState({
    art: a.art ?? "", kennwert: a.kennwert == null ? "" : betragAlsText(Number(a.kennwert)).replace(/,00$/, ""), klasse: a.klasse ?? "",
    energietraeger: a.energietraeger ?? "", ausgestellt_am: a.ausgestellt_am ?? "", gueltig_bis: a.gueltig_bis ?? "",
  });
  const setze = (neu: Partial<typeof w>) => { speichern.reset(); setW((alt) => ({ ...alt, ...neu })); };
  const kennwert = parseBetrag(w.kennwert);
  const kennwertFalsch = w.kennwert.trim() !== "" && !(kennwert !== null && kennwert > 0);

  const absenden = (e: FormEvent) => {
    e.preventDefault();
    if (kennwertFalsch) return;
    speichern.mutate({
      art: (w.art || null) as Energieausweis["art"], kennwert, klasse: (w.klasse || null) as Energieausweis["klasse"],
      energietraeger: w.energietraeger.trim() || null, ausgestellt_am: w.ausgestellt_am || null, gueltig_bis: w.gueltig_bis || null,
    });
  };

  return (
    <form onSubmit={absenden} noValidate aria-label="Energieausweis" className="flex flex-col gap-3 px-4 pb-4">
      <p className="m-0 text-sm text-muted">Die Angaben stehen im Bankbericht. Die Datei gehört zu den Dokumenten des Objekts, Kategorie „Energieausweis“.</p>
      <div className="flex flex-wrap items-start gap-3">
        <Feld label="Art">
          <Auswahl value={w.art} onChange={(e) => setze({ art: e.target.value })}>
            <option value="">nicht angegeben</option>
            <option value="bedarf">Bedarfsausweis</option>
            <option value="verbrauch">Verbrauchsausweis</option>
          </Auswahl>
        </Feld>
        <Feld label="Endenergie, kWh/(m²·a)" fehler={kennwertFalsch ? "Bitte eine Zahl eingeben, z. B. 95,5" : undefined}>
          <BetragEingabe value={w.kennwert} onChange={(e) => setze({ kennwert: e.target.value })} aria-invalid={kennwertFalsch} className="w-32" />
        </Feld>
        <Feld label="Effizienzklasse" hinweis="Ausweise vor Mai 2014 haben keine">
          <Auswahl value={w.klasse} onChange={(e) => setze({ klasse: e.target.value })}>
            <option value="">nicht angegeben</option>
            {KLASSEN.map((k) => <option key={k}>{k}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Energieträger"><Eingabe maxLength={100} value={w.energietraeger} onChange={(e) => setze({ energietraeger: e.target.value })} placeholder="z. B. Erdgas" /></Feld>
        <Feld label="Ausgestellt am">
          <Eingabe type="date" value={w.ausgestellt_am} onChange={(e) => setze({ ausgestellt_am: e.target.value })}
            onBlur={(e) => { if (e.target.value && !w.gueltig_bis) setze({ gueltig_bis: gueltigBis(e.target.value) }); }} />
        </Feld>
        <Feld label="Gültig bis" hinweis="zehn Jahre ab Ausstellung"><Eingabe type="date" value={w.gueltig_bis} onChange={(e) => setze({ gueltig_bis: e.target.value })} /></Feld>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variante="primaer" disabled={speichern.isPending}>Energieausweis speichern</Button>
        {speichern.isSuccess ? <span role="status" className="text-sm text-ok">Gespeichert.</span> : null}
      </div>
      {speichern.isError ? <Hinweis art="fehler" titel="Speichern nicht möglich">{speichern.error.message}</Hinweis> : null}
    </form>
  );
}

export function EnergieausweisBereich({ immobilieId }: { immobilieId: number }) {
  const abfrage = useEnergieausweis(immobilieId);
  return (
    <Panel titel="Energieausweis">
      {abfrage.isPending ? <Laden /> : abfrage.isError ? <FehlerAnzeige fehler={abfrage.error} erneut={() => abfrage.refetch()} />
        : <Formular key={immobilieId} immobilieId={immobilieId} a={abfrage.data} />}
    </Panel>
  );
}
