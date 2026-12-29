// Sammelpruefung der Bankvorschlaege: nach dem Import oeffnet sie sich automatisch,
// sichere Vorschlaege sind vorab markiert, ein Klick bucht alle markierten ueber den Sammel-Endpunkt.
import { useEffect, useState } from "react";
import { Betrag, Button, Datum, Dialog, FehlerAnzeige, Hinweis, Laden, Tabelle } from "../design";
import type { Spalte } from "../design";
import { useBankSammelUebernehmen, useBankSammelvorschlaege, zielText } from "../api/bank";
import type { BankAnteilIn, BankSammelEintrag, BankSammelErgebnis } from "../api/bank";
import { useAusgaben } from "../api/ausgaben";
import { useAusgabengruppen } from "../api/ausgabengruppen";
import { useDarlehen } from "../api/finanzierung";
import { useDarlehensgruppen } from "../api/darlehensgruppen";
import { monatText } from "../api/mietkonto";
import { einheitName, parteienTextVertrag, useEinheiten, useMieter, useVertraege } from "../api/stammdaten";
import { useRuecklagen } from "../api/ruecklagen";
import { ERSATZ_ZAHLUNGEN, ersatzText, useTilgungsersatz } from "../api/tilgungsersatz";
import { betragAlsText, heute } from "../lib/zahlen";

const ERGEBNIS_TEXT: Record<BankSammelErgebnis["ergebnis"], string> = {
  gebucht: "gebucht",
  veraltet: "veraltet, bitte einzeln prüfen",
  fehler: "Fehler",
};

function anteilText(a: BankAnteilIn, kontext: {
  vertraege: ReturnType<typeof useVertraege>["data"]; mieter: ReturnType<typeof useMieter>["data"];
  einheiten: ReturnType<typeof useEinheiten>["data"]; ausgaben: ReturnType<typeof useAusgaben>["data"];
  gruppen: ReturnType<typeof useAusgabengruppen>["data"]; darlehen: ReturnType<typeof useDarlehen>["data"];
  darlehensgruppen: ReturnType<typeof useDarlehensgruppen>["data"]; ruecklagen: ReturnType<typeof useRuecklagen>["data"];
  ersatz: ReturnType<typeof useTilgungsersatz>["data"];
}): string {
  const basis = zielText(a.ziel);
  let ziel = "";
  if (a.mietvertrag_id) {
    const v = kontext.vertraege?.find((x) => x.id === a.mietvertrag_id);
    ziel = v ? parteienTextVertrag(v, heute(), kontext.mieter) : `Vertrag ${a.mietvertrag_id}`;
    if (v) ziel += ` · ${einheitName(kontext.einheiten?.find((e) => e.id === v.einheit_id))}`;
  } else if (a.ausgabe_id) {
    const g = kontext.ausgaben?.find((x) => x.id === a.ausgabe_id);
    ziel = g ? `${g.lieferant ?? "Ausgabe"} (${g.datum.split("-").reverse().join(".")})` : `Ausgabe ${a.ausgabe_id}`;
  } else if (a.ausgabe_gruppe_id) {
    const g = kontext.gruppen?.find((x) => x.id === a.ausgabe_gruppe_id);
    ziel = g ? `Gruppe: ${g.bezeichnung}` : `Gruppe ${a.ausgabe_gruppe_id}`;
  } else if (a.ausgabe_neu) {
    ziel = `neue Ausgabe (${a.ausgabe_neu.kategorie})`;
  } else if (a.darlehensgruppe_id) {
    ziel = `Darlehensgruppe ${kontext.darlehensgruppen?.find((g) => g.id === a.darlehensgruppe_id)?.bezeichnung ?? a.darlehensgruppe_id}`;
  } else if (a.darlehen_id) {
    ziel = kontext.darlehen?.find((d) => d.id === a.darlehen_id)?.kreditgeber ?? `Darlehen ${a.darlehen_id}`;
  } else if (a.ruecklage_id) {
    const r = kontext.ruecklagen?.find((x) => x.id === a.ruecklage_id);
    ziel = `${a.ruecklage_typ === "entnahme" ? "Entnahme" : "Einlage"} „${r?.name ?? a.ruecklage_id}“`;
    if (r?.einheit_id) ziel += ` · ${einheitName(kontext.einheiten?.find((e) => e.id === r.einheit_id))}`;
  } else if (a.tilgungsersatz_id) {
    const t = kontext.ersatz?.find((x) => x.id === a.tilgungsersatz_id);
    ziel = `${ERSATZ_ZAHLUNGEN[a.tilgungsersatz_art ?? "beitrag"]} ${t ? ersatzText(t) : a.tilgungsersatz_id}`;
  } else if (a.bezug_umsatz_id) {
    ziel = `Gutschrift Umsatz ${a.bezug_umsatz_id}`;
  }
  const monat = a.ziel === "mietzahlung" && a.mietmonat ? ` ${monatText(a.mietmonat)}` : "";
  return `${basis}${ziel ? ` ${ziel}` : ""}${monat} · ${betragAlsText(a.betrag ?? 0)} €`;
}

const kuerzen = (text: string, max: number) => text.length > max ? `${text.slice(0, max - 1)}…` : text;

export function BankSammelpruefung({ kontoId, importlaufId, offen, schliessen, oeffneEinzeln }: {
  kontoId: number; importlaufId: number | null; offen: boolean; schliessen: () => void; oeffneEinzeln: (umsatzId: number) => void;
}) {
  const sammel = useBankSammelvorschlaege(offen ? kontoId : null, importlaufId);
  const uebernehmen = useBankSammelUebernehmen();
  const vertraege = useVertraege();
  const mieter = useMieter();
  const einheiten = useEinheiten();
  const ausgaben = useAusgaben();
  const gruppen = useAusgabengruppen();
  const darlehen = useDarlehen();
  const darlehensgruppen = useDarlehensgruppen();
  const ruecklagen = useRuecklagen();
  const ersatz = useTilgungsersatz();
  const [markiert, setMarkiert] = useState<Set<number>>(new Set());
  const [ergebnisse, setErgebnisse] = useState<BankSammelErgebnis[] | null>(null);
  const eintraege = sammel.data ?? [];

  // Sichere Vorschlaege vorab markieren, sobald die Daten da sind (oder sich der Importlauf aendert)
  useEffect(() => {
    setMarkiert(new Set(eintraege.filter((e) => e.vorschlag?.sicher && e.vorschlag_hash).map((e) => e.umsatz.id)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sammel.data, importlaufId]);
  // Das Ergebnis bleibt stehen, wenn die Liste nach dem Buchen neu lädt; erst eine neue Prüfung leert es.
  useEffect(() => { setErgebnisse(null); }, [offen, kontoId, importlaufId]);

  const kontext = { vertraege: vertraege.data, mieter: mieter.data, einheiten: einheiten.data, ausgaben: ausgaben.data, gruppen: gruppen.data, darlehen: darlehen.data, darlehensgruppen: darlehensgruppen.data, ruecklagen: ruecklagen.data, ersatz: ersatz.data };
  const vorschlagText = (e: BankSammelEintrag) =>
    (e.vorschlag?.anteile ?? []).map((a) => anteilText(a, kontext)).join(" + ");

  const umschalten = (id: number) => setMarkiert((alt) => {
    const neu = new Set(alt);
    if (neu.has(id)) neu.delete(id); else neu.add(id);
    return neu;
  });

  const spalten: Spalte<BankSammelEintrag>[] = [
    {
      kopf: "", breite: "36px",
      zelle: (e) => e.vorschlag && e.vorschlag_hash ? (
        <input type="checkbox" checked={markiert.has(e.umsatz.id)} onChange={() => umschalten(e.umsatz.id)}
          aria-label={`Vorschlag für Umsatz vom ${e.umsatz.buchungstag} ${betragAlsText(e.umsatz.betrag)} € markieren`} />
      ) : null,
    },
    { kopf: "Buchungstag", breite: "minmax(90px, 0.7fr)", zelle: (e) => <Datum iso={e.umsatz.buchungstag} /> },
    { kopf: "Betrag", breite: "minmax(90px, 0.8fr)", rechts: true, zelle: (e) => <Betrag wert={e.umsatz.betrag} className={e.umsatz.betrag < 0 ? "text-danger" : undefined} /> },
    {
      kopf: "Gegenseite · Zweck", breite: "minmax(180px, 2fr)", zelle: (e) => (
        <span className="flex flex-col">
          <span>{e.umsatz.gegenpartei ?? "–"}</span>
          <span className="text-[12.5px] text-muted" title={e.umsatz.verwendungszweck ?? undefined}>{kuerzen(e.umsatz.verwendungszweck ?? "", 80)}</span>
        </span>
      ),
    },
    {
      kopf: "Vorschlag", breite: "minmax(240px, 3fr)", zelle: (e) => e.vorschlag ? (
        <span className="flex flex-col">
          <span className="font-medium">{vorschlagText(e)}{e.vorschlag.sicher ? " · sicher" : ""}</span>
          <span className="text-[12.5px] text-muted">{e.vorschlag.gruende.join(" · ")}</span>
          {e.vorschlag.hinweis ? <span className="text-[12.5px] text-warn">{e.vorschlag.hinweis}</span> : null}
          {e.vorschlag.sicher ? null : (
            <Button className="self-start" groesse="klein" variante="leise" onClick={() => oeffneEinzeln(e.umsatz.id)}>einzeln prüfen</Button>
          )}
        </span>
      ) : (
        <Button groesse="klein" variante="leise" onClick={() => oeffneEinzeln(e.umsatz.id)}>einzeln zuordnen</Button>
      ),
    },
  ];

  const markierte = eintraege.filter((e) => markiert.has(e.umsatz.id) && e.vorschlag_hash);

  const uebernehmenKlick = () => {
    const payload = markierte.map((e) => ({ umsatz_id: e.umsatz.id, vorschlag_hash: String(e.vorschlag_hash) }));
    uebernehmen.mutate(payload, { onSuccess: (daten) => setErgebnisse(daten.ergebnisse) });
  };

  return (
    <Dialog offen={offen} titel={`Sammelprüfung der Bankvorschläge${importlaufId ? " (dieser Import)" : ""}`} beiSchliessen={schliessen} breit sehrBreit>
      {sammel.isPending ? <Laden /> : sammel.isError ? <FehlerAnzeige fehler={sammel.error} erneut={() => sammel.refetch()} /> : (
        <div className="flex min-w-0 flex-col gap-3">
          <Hinweis art="info">
            Nichts wird ohne Bestätigung gebucht. Sichere Vorschläge sind vorab markiert; „Markierte übernehmen“ bucht alle markierten auf einmal.
          </Hinweis>
          <Tabelle spalten={spalten} zeilen={eintraege} schluessel={(e) => e.umsatz.id} leer="Keine offenen Umsätze." mindestbreite={860} />
          {uebernehmen.isError ? <Hinweis art="fehler">{uebernehmen.error.message}</Hinweis> : null}
          {ergebnisse ? (
            <ul aria-label="Ergebnis der Übernahme" className="m-0 flex list-none flex-col gap-1 p-0 text-[13px]">
              {ergebnisse.map((r) => (
                <li key={r.umsatz_id} className={r.ergebnis === "gebucht" ? "text-ok" : "text-danger"}>
                  Umsatz {r.umsatz_id}: {ERGEBNIS_TEXT[r.ergebnis]}{r.text && r.ergebnis !== "veraltet" ? ` – ${r.text}` : ""}
                </li>
              ))}
            </ul>
          ) : null}
          <span className="flex flex-wrap gap-2">
            <Button variante="primaer" disabled={!markierte.length || uebernehmen.isPending} onClick={uebernehmenKlick}>
              Markierte übernehmen ({markierte.length})
            </Button>
            <Button onClick={schliessen}>Schließen</Button>
          </span>
        </div>
      )}
    </Dialog>
  );
}
