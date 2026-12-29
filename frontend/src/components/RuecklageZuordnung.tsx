// Bankumsatz einer Rücklage zuordnen: Topf und Richtung wählen, mit Hinweisen gegen doppeltes Zählen.
import { Auswahl, Button, Feld, Hinweis } from "../design";
import { formatDatum, formatEUR } from "../design/format";
import { ruecklageText, useRuecklageSpeichern, useRuecklagen } from "../api/ruecklagen";
import type { Ruecklage, RuecklageIn } from "../api/ruecklagen";
import { useEinheiten, useImmobilien } from "../api/stammdaten";

type Typ = "einlage" | "entnahme";
const TAGE_DOPPELT = 5;

export function RuecklageZuordnung({ ruecklage, typ, setzen, betrag, buchungstag, umsatzId }: {
  ruecklage: string; typ: Typ; setzen: (teil: { ruecklage?: string; ruecklageTyp?: Typ }) => void;
  betrag: number; buchungstag: string; umsatzId: number;
}) {
  const ruecklagen = useRuecklagen();
  const einheiten = useEinheiten();
  const objekte = useImmobilien();
  const speichern = useRuecklageSpeichern();
  const r = ruecklagen.data?.find((x) => String(x.id) === ruecklage);
  if (ruecklagen.isSuccess && ruecklagen.data.length === 0) {
    return <div className="col-span-full"><Hinweis>Es gibt noch keine Rücklage. Lege sie zuerst auf der Seite des Objekts oder der Einheit an.</Hinweis></div>;
  }
  const abstand = (tag: string) => Math.abs(Date.parse(tag) - Date.parse(buchungstag)) / 86400000;
  const doppelt = r?.bewegungen.find((b) => b.typ === typ && b.bankumsatz_id !== umsatzId
    && Math.abs(b.betrag - betrag) < 0.005 && abstand(b.datum) <= TAGE_DOPPELT);
  const umstellen = (x: Ruecklage) => speichern.mutate({ id: x.id, body: {
    immobilie_id: x.immobilie_id, einheit_id: x.einheit_id, name: x.name, zweck: x.zweck as RuecklageIn["zweck"],
    zufuehrung_art: x.zufuehrung_art as RuecklageIn["zufuehrung_art"], zufuehrung_wert: x.zufuehrung_wert, beginn: x.beginn, ende: x.ende,
    anfangsbestand: x.anfangsbestand, zielbestand: x.zielbestand, konto_bezeichnung: x.konto_bezeichnung, notiz: x.notiz, zufuehrung_gebucht: true,
  } });
  return <>
    <div className="col-span-full"><Feld label="Rücklage">
      <Auswahl value={ruecklage} onChange={(e) => setzen({ ruecklage: e.target.value })}>
        <option value="">Bitte wählen</option>
        {ruecklagen.data?.map((x) => <option key={x.id} value={x.id}>{ruecklageText(x, einheiten.data, objekte.data)}</option>)}
      </Auswahl>
    </Feld></div>
    <Feld label="Art">
      <Auswahl value={typ} onChange={(e) => setzen({ ruecklageTyp: e.target.value as Typ })}>
        <option value="einlage">Einlage in die Rücklage</option>
        <option value="entnahme">Entnahme aus der Rücklage</option>
      </Auswahl>
    </Feld>
    {ruecklagen.isError ? <div className="col-span-full"><Hinweis art="fehler">{ruecklagen.error.message}</Hinweis></div> : null}
    {doppelt ? <div className="col-span-full"><Hinweis art="warnung">
      Für diese Rücklage ist am {formatDatum(doppelt.datum)} schon eine {typ === "einlage" ? "Einlage" : "Entnahme"} über {formatEUR(doppelt.betrag)} gebucht.
      Ist es dieselbe Überweisung, etwa auf dem anderen Konto, nimm als Ziel „Umbuchung zwischen eigenen Konten“, damit sie nicht doppelt zählt.
    </Hinweis></div> : null}
    {r && typ === "einlage" && !r.zufuehrung_gebucht && r.zufuehrung_gesamt > 0 ? <div className="col-span-full flex flex-col items-start gap-2">
      <Hinweis art="warnung">
        Im Bestand von „{r.name}“ stecken schon {formatEUR(r.zufuehrung_gesamt)} geplante Zuführung. Diese Einlage zählt zusätzlich.
        Überweist du die geplante Zuführung, zähle besser nur die gebuchten Einlagen. Der Bestand beträgt dann {formatEUR(r.bestand - r.zufuehrung_gesamt)}, bis du die Überweisungen zuordnest.
      </Hinweis>
      <Button groesse="klein" disabled={speichern.isPending} onClick={() => umstellen(r)}>Nur gebuchte Einlagen zählen</Button>
    </div> : null}
    {speichern.isError ? <div className="col-span-full"><Hinweis art="fehler">{speichern.error.message}</Hinweis></div> : null}
    {r && r.anfangsbestand > 0 && buchungstag < r.beginn ? <div className="col-span-full"><Hinweis art="warnung">
      Die Buchung liegt vor dem Beginn am {formatDatum(r.beginn)}. Sie zählt zusätzlich zum Anfangsbestand von {formatEUR(r.anfangsbestand)}.
    </Hinweis></div> : null}
  </>;
}
