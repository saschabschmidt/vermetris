import { BetragEingabe, Button, Eingabe, Feld } from "../design";
import type { Periodenzeile } from "../lib/vorschlagsperioden";
import { heute } from "../lib/zahlen";

export function Vorschlagsperioden({ zeilen, setzen }: { zeilen: Periodenzeile[]; setzen: (werte: Periodenzeile[]) => void }) {
  const tag = heute();
  function aendern(index: number, feld: keyof Pick<Periodenzeile, "beginn" | "ende" | "zinssatz" | "rate">, wert: string) {
    setzen(zeilen.map((z, i) => i === index ? { ...z, [feld]: wert } : z));
  }
  return <div className="grid gap-3">
    {zeilen.map((z, i) => {
      const begonnen = z.id != null && z.beginn < tag;
      return <fieldset key={z.schluessel} className="grid gap-3 rounded border border-line p-3 sm:grid-cols-2">
        <legend className="px-1 text-sm">Zinsperiode {i + 1}</legend>
        <Feld label="Beginn der Zinsperiode"><Eingabe type="date" required disabled={begonnen} min={tag} value={z.beginn} onChange={(e) => aendern(i, "beginn", e.target.value)} /></Feld>
        <Feld label="Ende der Zinsperiode"><Eingabe type="date" required min={z.beginn > tag ? z.beginn : tag} value={z.ende} onChange={(e) => aendern(i, "ende", e.target.value)} /></Feld>
        <Feld label="Zinssatz der Periode (% p. a.)"><BetragEingabe required disabled={begonnen} value={z.zinssatz} onChange={(e) => aendern(i, "zinssatz", e.target.value)} /></Feld>
        <Feld label="Rate der Periode (€)"><BetragEingabe disabled={begonnen} value={z.rate} onChange={(e) => aendern(i, "rate", e.target.value)} /></Feld>
        {!begonnen && <Button groesse="klein" className="justify-self-start" onClick={() => setzen(zeilen.filter((_, index) => index !== i))}>Zinsperiode entfernen</Button>}
      </fieldset>;
    })}
    <Button className="justify-self-start" onClick={() => {
      const schluessel = `neu-${1 + Math.max(0, ...zeilen.filter((z) => z.schluessel.startsWith("neu-")).map((z) => Number(z.schluessel.slice(4))))}`;
      setzen([...zeilen, { schluessel, beginn: tag, ende: "", zinssatz: "", rate: "" }]);
    }}>Zinsperiode hinzufügen</Button>
  </div>;
}
