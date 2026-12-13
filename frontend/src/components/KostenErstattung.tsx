import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { Schemas } from "../api/client";
import { erstattungEntfernen, erstattungSpeichern, useMahnausgabeBankumsaetze, useMahnausgaben, useMahndatenAendern } from "../api/mahnwesen";
import type { Erstattungsziel } from "../api/mahnwesen";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, formatDatum, formatEUR } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { FormularDialog } from "./Mahnformulare";

type Gutschrift = Schemas["KostenerstattungEingabe"]["gutschrift"];
type Kostenposten = Pick<Schemas["MahnpostenAnsicht"],
  "betrag" | "erstattet_betrag" | "erstattet_am" | "erstattung_ausgabe_id" | "erstattung_ausgabe">;

type Eigenschaften = {
  posten: Kostenposten;
  ziel: Erstattungsziel;
  vorgangId: number;
  // frühester Tag der Erstattung, z. B. der Entstehungstag des Vorschusses
  ab?: string;
};

function ErstattungDialog({ posten, ziel, vorgangId, ab, schliessen }: Eigenschaften & { schliessen: () => void }) {
  const verknuepft = posten.erstattung_ausgabe_id != null;
  const [gutschrift, setGutschrift] = useState<Gutschrift>(verknuepft ? "keine" : "anlegen");
  const [betrag, setBetrag] = useState(posten.erstattet_betrag != null ? betragAlsText(Number(posten.erstattet_betrag)) : "");
  const [tag, setTag] = useState(posten.erstattet_am ?? heute());
  const [umsatzId, setUmsatzId] = useState(0);
  const [ausgabeId, setAusgabeId] = useState(0);
  const qc = useQueryClient();
  const wert = parseBetrag(betrag);
  const umsaetze = useMahnausgabeBankumsaetze(tag, wert, gutschrift === "anlegen", true);
  const gutschriften = useMahnausgaben(vorgangId, gutschrift === "verknuepfen", true);
  const umsatz = umsaetze.data?.find(u => u.id === umsatzId);

  return <FormularDialog titel={posten.erstattet_betrag != null ? "Erstattung bearbeiten" : "Erstattung erfassen"}
    schliessen={schliessen} speichern={async d => {
      if (wert === null || wert <= 0) throw new Error("Bitte einen Betrag größer als null eingeben.");
      if (wert > Number(posten.betrag)) throw new Error("Die Erstattung darf die Kosten nicht übersteigen.");
      if (gutschrift === "verknuepfen" && !ausgabeId) throw new Error("Bitte eine vorhandene Gutschrift wählen.");
      await erstattungSpeichern(ziel, {
        erstattet_am: tag, erstattet_betrag: wert, gutschrift,
        ausgabe_id: gutschrift === "verknuepfen" ? ausgabeId : null,
        bankumsatz_id: gutschrift === "anlegen" ? umsatz?.id ?? null : null,
        lieferant: gutschrift === "anlegen" ? String(d.get("lieferant") ?? "").trim() || null : null,
      });
    }} nachSpeichern={() => {
      for (const k of ["ausgaben", "bewirtschaftung", "bankumsaetze", "steuer", "mahnausgabe-bankumsaetze"]) {
        void qc.invalidateQueries({ queryKey: [k] });
      }
      schliessen();
    }}>
    <div className="sm:col-span-2">
      <Hinweis art="info">
        Die Kosten zählen von Anfang an nur in Höhe des nicht erstatteten Teils. Bereits gebuchte Zahlungen danach
        mit „Alle buchen“ aktualisieren.
      </Hinweis>
    </div>
    <Feld label="Erstattet am"><Eingabe type="date" required min={ab} value={tag}
      onChange={e => { setTag(e.target.value); setUmsatzId(0); }} /></Feld>
    <Feld label="Betrag (€)" hinweis={`höchstens ${formatEUR(Number(posten.betrag))}`}>
      <BetragEingabe required value={betrag} onChange={e => { setBetrag(e.target.value); setUmsatzId(0); }} />
    </Feld>
    {verknuepft
      ? <p className="m-0 text-sm text-muted sm:col-span-2">Die Gutschrift ist bereits verknüpft und bleibt unverändert.</p>
      : <Feld label="Gutschrift als Ausgabe" hinweis="Mindert die Kosten der Rechtsverfolgung in Steuer und Auswertungen">
        <Auswahl value={gutschrift} onChange={e => setGutschrift(e.target.value as Gutschrift)}>
          <option value="anlegen">Neue Gutschrift anlegen</option>
          <option value="verknuepfen">Vorhandene Gutschrift verknüpfen</option>
          <option value="keine">Ohne Gutschrift</option>
        </Auswahl>
      </Feld>}
    {gutschrift === "anlegen" && <>
      <Feld label="Passender Zahlungseingang">
        <Auswahl value={umsatz?.id ?? ""} onChange={e => setUmsatzId(Number(e.target.value))}>
          <option value="">Ohne Bankumsatz</option>
          {umsaetze.data?.map(u => <option key={u.id} value={u.id}>
            {formatDatum(u.buchungstag)} · {formatEUR(Number(u.betrag))}
            {Number(u.rest) !== Math.abs(Number(u.betrag)) ? ` · frei ${formatEUR(Number(u.rest))}` : ""}
            {u.gegenpartei ? ` · ${u.gegenpartei}` : ""}{u.verwendungszweck ? ` · ${u.verwendungszweck.slice(0, 65)}` : ""}
          </option>)}
        </Auswahl>
      </Feld>
      {umsaetze.isError && <FehlerAnzeige fehler={umsaetze.error} />}
      <Feld label="Lieferant" hinweis="leer = wie bei der Ausgabe der Kosten"><Eingabe name="lieferant" maxLength={250} /></Feld>
    </>}
    {gutschrift === "verknuepfen" && <>
      <Feld label="Vorhandene Gutschrift">
        <Auswahl value={ausgabeId || ""} onChange={e => setAusgabeId(Number(e.target.value))} required>
          <option value="">{gutschriften.isPending ? "Gutschriften werden geladen" : "Gutschrift wählen"}</option>
          {gutschriften.data?.map(a => <option key={a.id} value={a.id}>
            {formatDatum(a.datum)} · {formatEUR(Number(a.betrag))} · {a.lieferant || a.beschreibung || "Gutschrift"}
            {a.im_vorgang_verknuepft ? " · im Vorgang verknüpft" : ""}
          </option>)}
        </Auswahl>
      </Feld>
      {gutschriften.isError && <FehlerAnzeige fehler={gutschriften.error} />}
    </>}
  </FormularDialog>;
}

export function KostenErstattung(eigenschaften: Eigenschaften) {
  const [dialog, setDialog] = useState(false);
  const entfernen = useMahndatenAendern(() => erstattungEntfernen(eigenschaften.ziel), () => undefined);
  const { posten } = eigenschaften;
  const gutschrift = posten.erstattung_ausgabe;
  return <div className="grid gap-1">
    {posten.erstattet_betrag != null && posten.erstattet_am && <span>
      Erstattet am <Datum iso={posten.erstattet_am} />: <Betrag wert={Number(posten.erstattet_betrag)} waehrung />
      {gutschrift && <> · <Link className="text-accent-text underline" to={`/ausgaben?ausgabe=${gutschrift.id}`}>Gutschrift</Link></>}
    </span>}
    <div className="flex flex-wrap gap-1">
      <Button groesse="klein" variante="leise" onClick={() => setDialog(true)}>
        {posten.erstattet_betrag != null ? "Erstattung bearbeiten" : "Erstattung erfassen"}
      </Button>
      {posten.erstattet_betrag != null && <Button groesse="klein" variante="leise" disabled={entfernen.isPending}
        onClick={() => entfernen.mutate(undefined)}>Erstattung entfernen</Button>}
    </div>
    {entfernen.isError && <FehlerAnzeige fehler={entfernen.error} />}
    {dialog && <ErstattungDialog {...eigenschaften} schliessen={() => setDialog(false)} />}
  </div>;
}
