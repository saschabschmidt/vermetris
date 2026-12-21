import { useState } from "react";
import type { Schemas } from "../api/client";
import { dateiUrl } from "../api/dokumente";
import type { Dokument } from "../api/dokumente";
import {
  einbehaltEntfernen, einbehaltErfassen, useMahndatenAendern, vollstreckungLoeschen, vollstreckungSpeichern, vollstreckungsausgabeAnlegen,
  vollstreckungsausgabeTrennen, vollstreckungsausgabeVerknuepfen, vollstreckungskostenLoeschen, vollstreckungskostenSpeichern,
} from "../api/mahnwesen";
import type { Vorgang } from "../api/mahnwesen";
import { Auswahl, Betrag, BetragEingabe, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Panel } from "../design";
import { betragAlsText, heute, parseBetrag } from "../lib/zahlen";
import { BelegFeld } from "./BelegAuswahl";
import { KostenAusgabe } from "./KostenAusgabe";
import { KostenErstattung } from "./KostenErstattung";
import { FormularDialog } from "./Mahnformulare";

type Massnahme = Schemas["VollstreckungsmassnahmeAnsicht"];
type Kosten = Schemas["VollstreckungskostenAnsicht"];
type Loeschziel = { art: "massnahme"; massnahme: Massnahme } | { art: "kosten"; kosten: Kosten } | { art: "einbehalt"; kosten: Kosten };
type Dialogwahl = { art: "massnahme"; massnahme?: Massnahme }
  | { art: "kosten"; massnahme: Massnahme; kosten?: Kosten }
  | { art: "einbehalt"; massnahme: Massnahme; kosten: Kosten }
  | { art: "loeschen"; ziel: Loeschziel };

const ARTEN: Record<Massnahme["art"], string> = {
  gerichtsvollzieher: "Gerichtsvollzieher", vermoegensauskunft: "Vermögensauskunft",
  pfaendung_forderung: "Forderungspfändung", sonstige: "Sonstige Maßnahme",
};
const STATUS: Record<Massnahme["status"], string> = {
  beantragt: "Beantragt", laeuft: "Läuft", erfolgreich: "Erfolgreich", teilweise: "Teilweise erfolgreich",
  fruchtlos: "Fruchtlos", zurueckgenommen: "Zurückgenommen",
};
const KOSTENARTEN: Record<NonNullable<Kosten["kostenart"]>, string> = {
  gerichtskosten: "Gerichtskosten", anwaltskosten: "Anwaltskosten", auslagen: "Auslagen",
  mahnkosten: "Mahnkosten", sonstige: "Sonstige Kosten",
};
const text = (daten: FormData, name: string) => String(daten.get(name) ?? "").trim();
const optional = (daten: FormData, name: string) => text(daten, name) || null;

function MassnahmeDialog({ vorgangId, vertragId, massnahme, dokumente, schliessen }: {
  vorgangId: number; vertragId: number; massnahme?: Massnahme; dokumente: Dokument[]; schliessen: () => void;
}) {
  return <FormularDialog titel={massnahme ? "Maßnahme bearbeiten" : "Vollstreckungsmaßnahme erfassen"} schliessen={schliessen}
    speichern={d => vollstreckungSpeichern(vorgangId, massnahme?.id, {
      art: text(d, "art") as Massnahme["art"], beantragt_am: text(d, "beantragt_am"),
      stelle: optional(d, "stelle"), aktenzeichen: optional(d, "aktenzeichen"),
      status: text(d, "status") as Massnahme["status"], erledigt_am: optional(d, "erledigt_am"),
      dokument_id: Number(d.get("dokument_id")) || null, bemerkung: optional(d, "bemerkung"),
    })}>
    <Feld label="Art der Maßnahme"><Auswahl name="art" defaultValue={massnahme?.art ?? "gerichtsvollzieher"}>
      {Object.entries(ARTEN).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>
    <Feld label="Beantragt am"><Eingabe name="beantragt_am" type="date" required defaultValue={massnahme?.beantragt_am ?? heute()} /></Feld>
    <Feld label="Stelle"><Eingabe name="stelle" maxLength={250} defaultValue={massnahme?.stelle ?? ""} /></Feld>
    <Feld label="Aktenzeichen"><Eingabe name="aktenzeichen" maxLength={250} defaultValue={massnahme?.aktenzeichen ?? ""} /></Feld>
    <Feld label="Status"><Auswahl name="status" defaultValue={massnahme?.status ?? "beantragt"}>
      {Object.entries(STATUS).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>
    <Feld label="Erledigt am"><Eingabe name="erledigt_am" type="date" defaultValue={massnahme?.erledigt_am ?? ""} /></Feld>
    <BelegFeld name="dokument_id" label="Vertragsdokument" leer="Ohne Beleg" startwert={massnahme?.dokument_id} dokumente={dokumente}
      ziel={{ typ: "mietvertrag", id: vertragId, kategorie: "korrespondenz" }} />
    <Feld label="Bemerkung"><Eingabe name="bemerkung" maxLength={4000} defaultValue={massnahme?.bemerkung ?? ""} /></Feld>
  </FormularDialog>;
}

function KostenDialog({ massnahme, kosten, schliessen }: {
  massnahme: Massnahme; kosten?: Kosten; schliessen: () => void;
}) {
  return <FormularDialog titel={kosten ? "Vollstreckungskosten bearbeiten" : "Vollstreckungskosten erfassen"} schliessen={schliessen}
    speichern={d => {
      const betrag = parseBetrag(text(d, "betrag"));
      const berichtigung = optional(d, "berechtigt_betrag");
      const berechtigt = berichtigung === null ? null : parseBetrag(berichtigung);
      if (betrag === null || betrag < 0 || (berichtigung !== null && (berechtigt === null || berechtigt < 0))) {
        throw new Error("Bitte gültige, nicht negative Beträge eingeben.");
      }
      return vollstreckungskostenSpeichern(massnahme.id, kosten?.id, {
        bezeichnung: text(d, "bezeichnung"), betrag, entstanden_am: text(d, "entstanden_am"),
        kostenart: optional(d, "kostenart") as Kosten["kostenart"],
        berechtigt_betrag: berechtigt, berechtigt_begruendung: optional(d, "berechtigt_begruendung"),
      });
    }}>
    <Feld label="Bezeichnung"><Eingabe name="bezeichnung" required maxLength={250} defaultValue={kosten?.bezeichnung ?? ""} /></Feld>
    <Feld label="Kostenart"><Auswahl name="kostenart" defaultValue={kosten?.kostenart ?? ""}>
      <option value="">Keine Angabe</option>
      {Object.entries(KOSTENARTEN).map(([wert, label]) => <option key={wert} value={wert}>{label}</option>)}
    </Auswahl></Feld>
    <Feld label="Betrag (€)"><BetragEingabe name="betrag" required defaultValue={kosten ? betragAlsText(Number(kosten.betrag)) : ""} /></Feld>
    <Feld label="Entstanden am" hinweis="Rechnungs- oder Vorschussdatum">
      <Eingabe name="entstanden_am" type="date" required defaultValue={kosten?.entstanden_am ?? heute()} />
    </Feld>
    <Feld label="Berechtigter Betrag (€)"><BetragEingabe name="berechtigt_betrag"
      defaultValue={kosten?.berechtigt_betrag != null ? betragAlsText(Number(kosten.berechtigt_betrag)) : ""} /></Feld>
    <Feld label="Begründung"><Eingabe name="berechtigt_begruendung" maxLength={4000} defaultValue={kosten?.berechtigt_begruendung ?? ""} /></Feld>
  </FormularDialog>;
}

function EinbehaltDialog({ massnahme, kosten, schliessen }: { massnahme: Massnahme; kosten: Kosten; schliessen: () => void }) {
  const offen = Number(kosten.betrag) - Number(kosten.erstattet_betrag ?? 0);
  return <FormularDialog titel="Einbehalt des Gerichtsvollziehers erfassen" schliessen={schliessen}
    speichern={d => {
      const betrag = parseBetrag(text(d, "betrag"));
      if (betrag === null || betrag <= 0) throw new Error("Bitte einen Betrag größer als null eingeben.");
      return einbehaltErfassen(kosten.id, { datum: text(d, "datum"), betrag, lieferant: optional(d, "lieferant") });
    }}>
    <p className="m-0 text-sm">
      Der Gerichtsvollzieher hat Geld beim Mieter eingezogen und seine Kosten davon behalten. Erfasse die Auszahlung an dich
      wie gewohnt als Mahnzahlung. Den einbehaltenen Teil erfasst Vermetris hier in einem Schritt: als Zahlung des Mieters
      ohne Bankumsatz, als Mahnzahlung im Vorgang und als bezahlte Ausgabe für diese Kosten.
    </p>
    <Feld label="Tag der Einziehung"><Eingabe name="datum" type="date" required min={kosten.entstanden_am} defaultValue={heute()} /></Feld>
    <Feld label="Einbehaltener Betrag (€)"><BetragEingabe name="betrag" required defaultValue={betragAlsText(offen)} /></Feld>
    <Feld label="Empfänger der Ausgabe"><Eingabe name="lieferant" maxLength={250}
      defaultValue={massnahme.stelle ?? (massnahme.art === "gerichtsvollzieher" ? "Gerichtsvollzieher" : "")} /></Feld>
  </FormularDialog>;
}

function Loeschdialog({ ziel, schliessen }: { ziel: Loeschziel; schliessen: () => void }) {
  const loeschen = useMahndatenAendern(
    () => ziel.art === "massnahme" ? vollstreckungLoeschen(ziel.massnahme.id)
      : ziel.art === "einbehalt" ? einbehaltEntfernen(ziel.kosten.id) : vollstreckungskostenLoeschen(ziel.kosten.id),
    schliessen,
  );
  const titel = ziel.art === "massnahme" ? "Vollstreckungsmaßnahme löschen?"
    : ziel.art === "einbehalt" ? "Einbehalt entfernen?" : "Vollstreckungskosten löschen?";
  return <Dialog offen titel={titel}
    beiSchliessen={schliessen} schliessenGesperrt={loeschen.isPending} aktionen={<>
      <Button onClick={schliessen} disabled={loeschen.isPending}>Abbrechen</Button>
      <Button variante="gefahr" disabled={loeschen.isPending} onClick={() => loeschen.mutate()}>{ziel.art === "einbehalt" ? "Entfernen" : "Löschen"}</Button>
    </>}>
    {ziel.art === "massnahme"
      ? <p>{ARTEN[ziel.massnahme.art]} und die erfassten Kosten werden aus der Mahnakte entfernt.</p>
      : ziel.art === "einbehalt"
        ? <p>Die Zahlung ohne Bankumsatz, die Mahnzahlung und die mit dem Einbehalt angelegte Ausgabe werden entfernt.</p>
        : <p>{ziel.kosten.bezeichnung} wird aus der Mahnakte entfernt.</p>}
    {loeschen.isError && <FehlerAnzeige fehler={loeschen.error} />}
  </Dialog>;
}

export function Vollstreckung({ vorgang, dokumente }: { vorgang: Vorgang; dokumente: Dokument[] }) {
  const [dialog, setDialog] = useState<Dialogwahl | null>(null);
  const schliessen = () => setDialog(null);
  return <Panel titel="Zwangsvollstreckung" aktionen={<Button variante="primaer" groesse="klein"
    onClick={() => setDialog({ art: "massnahme" })}>Maßnahme erfassen</Button>}>
    <div className="grid gap-3 px-4 pb-4 text-sm">
      {[...new Set(vorgang.vollstreckung_hinweise)].map(hinweis => <Hinweis key={hinweis} art="warnung">{hinweis}</Hinweis>)}
      {!vorgang.vollstreckung.length && <p className="m-0 text-muted">Keine Vollstreckungsmaßnahmen erfasst.</p>}
      {vorgang.vollstreckung.map(m => <section key={m.id} className="grid gap-3 rounded-md border border-line p-3">
        <header className="flex flex-wrap items-start justify-between gap-2">
          <div className="grid gap-1">
            <h3 className="m-0 font-semibold">{ARTEN[m.art]} · {STATUS[m.status]}</h3>
            <span>Beantragt am <Datum iso={m.beantragt_am} />{m.erledigt_am && <> · Erledigt am <Datum iso={m.erledigt_am} /></>}</span>
            {(m.stelle || m.aktenzeichen) && <span>{[m.stelle, m.aktenzeichen].filter(Boolean).join(" · ")}</span>}
            {m.dokument_id && <a className="text-accent-text underline" href={dateiUrl(m.dokument_id)}>Vertragsdokument öffnen</a>}
            {m.bemerkung && <span className="text-muted">{m.bemerkung}</span>}
          </div>
          <div className="flex flex-wrap gap-1">
            <Button groesse="klein" onClick={() => setDialog({ art: "kosten", massnahme: m })}>Kosten erfassen</Button>
            <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "massnahme", massnahme: m })}>Maßnahme bearbeiten</Button>
            <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "loeschen", ziel: { art: "massnahme", massnahme: m } })}>Maßnahme löschen</Button>
          </div>
        </header>
        {m.kosten.length > 0 && <ul className="m-0 list-none p-0">
          {m.kosten.map(k => <li key={k.id} className="flex flex-wrap items-start justify-between gap-2 border-t border-line-soft py-2">
            <div className="grid gap-1">
              <strong>{k.bezeichnung} · <Betrag wert={Number(k.betrag)} waehrung /></strong>
              <span>Entstanden am <Datum iso={k.entstanden_am} />{k.kostenart && ` · ${KOSTENARTEN[k.kostenart]}`}</span>
              {k.berechtigt_betrag != null && <span>Berechtigt <Betrag wert={Number(k.berechtigt_betrag)} waehrung /> · {k.berechtigt_begruendung}</span>}
              {k.einbehalt && <span>Vom Gerichtsvollzieher einbehalten am <Datum iso={k.einbehalt.datum} />: <Betrag wert={Number(k.einbehalt.betrag)} waehrung />{k.einbehalt.ausgabe_angelegt && " · als Ausgabe erfasst"}
                {" "}<button type="button" className="text-accent-text underline"
                  onClick={() => setDialog({ art: "loeschen", ziel: { art: "einbehalt", kosten: k } })}>Einbehalt entfernen</button></span>}
              <KostenErstattung posten={k} ziel={{ art: "vollstreckung", id: k.id }} vorgangId={vorgang.id} ab={k.entstanden_am} />
            </div>
            <div className="flex flex-wrap items-start gap-1">
              {!k.einbehalt && !k.ausgabe_id && <Button groesse="klein" onClick={() => setDialog({ art: "einbehalt", massnahme: m, kosten: k })}>Einbehalt erfassen</Button>}
              {!k.einbehalt && <KostenAusgabe posten={k} vorgangId={vorgang.id} vertragId={vorgang.mietvertrag_id} datum={k.entstanden_am} dokumentId={m.dokument_id} dokumente={dokumente}
                stelle={m.stelle ?? (m.art === "gerichtsvollzieher" ? "Gerichtsvollzieher" : undefined)}
                anlegen={body => vollstreckungsausgabeAnlegen(k.id, body)} verknuepfen={id => vollstreckungsausgabeVerknuepfen(k.id, id)} trennen={() => vollstreckungsausgabeTrennen(k.id)} />}
              <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "kosten", massnahme: m, kosten: k })}>Kosten bearbeiten</Button>
              <Button groesse="klein" variante="leise" onClick={() => setDialog({ art: "loeschen", ziel: { art: "kosten", kosten: k } })}>Kosten löschen</Button>
            </div>
          </li>)}
        </ul>}
      </section>)}
    </div>
    {dialog?.art === "massnahme" && <MassnahmeDialog vorgangId={vorgang.id} vertragId={vorgang.mietvertrag_id} massnahme={dialog.massnahme}
      dokumente={dokumente} schliessen={schliessen} />}
    {dialog?.art === "kosten" && <KostenDialog massnahme={dialog.massnahme} kosten={dialog.kosten} schliessen={schliessen} />}
    {dialog?.art === "einbehalt" && <EinbehaltDialog massnahme={dialog.massnahme} kosten={dialog.kosten} schliessen={schliessen} />}
    {dialog?.art === "loeschen" && <Loeschdialog ziel={dialog.ziel} schliessen={schliessen} />}
  </Panel>;
}
