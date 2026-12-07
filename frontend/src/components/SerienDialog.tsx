import { useState } from "react";
import { useSerieErfassen, useSerienplan } from "../api/bewirtschaftung";
import type { SerienArt, SerienBestand, SerienTermin, SerienZahlung } from "../api/bewirtschaftung";
import { Auswahl, Betrag, Button, Datum, Dialog, FehlerAnzeige, Hinweis, Laden } from "../design";

const STATUS: Record<SerienTermin["status"], string> = {
  geplant: "Geplant",
  nicht_erfasst: "Fällig · noch nicht erfasst",
  offen: "Offen",
  bezahlt: "Bezahlt",
  pruefen: "Mögliche Dubletten",
};

export function SerienDialog({ art, id, schliessen }: { art: SerienArt; id: number; schliessen: () => void }) {
  const plan = useSerienplan(art, id);
  const speichern = useSerieErfassen(art, id);
  const [abwahlen, setAbwahlen] = useState<string[]>([]);
  const [bankwahl, setBankwahl] = useState<Record<string, string>>({});
  const [altwahl, setAltwahl] = useState<Record<string, string>>({});
  const termine = plan.data?.termine ?? [];
  const trotzAltbestand = termine.filter((t) => t.neu_erlaubt && altwahl[t.termin] === "neu").map((t) => t.termin);
  const erfassen = termine.filter((t) => t.status === "nicht_erfasst" && !abwahlen.includes(t.termin));
  const auswahl = (t: SerienTermin) => t.bankvorschlaege.find((v) => v.vorschlag_hash === bankwahl[t.termin]);
  const zahlungen: SerienZahlung[] = termine.flatMap((t) => {
    const wahl = auswahl(t);
    return wahl ? [{ termin: t.termin, umsatz_id: wahl.umsatz_id, vorschlag_hash: wahl.vorschlag_hash }] : [];
  });
  const bestand: SerienBestand[] = termine.flatMap((t) => {
    const treffer = t.altbestand.find((a) => `${a.art}:${a.id}` === altwahl[t.termin]);
    return treffer ? [{ termin: t.termin, art: treffer.art, id: treffer.id }] : [];
  });
  const eindeutig = termine.flatMap((t) =>
    t.bankvorschlaege.filter((v) => v.eindeutig).map((v) => [t.termin, v.vorschlag_hash] as const));
  const doppelteZahlung = new Set(zahlungen.map((z) => z.umsatz_id)).size !== zahlungen.length;

  return (
    <Dialog offen breit titel={plan.data ? `Termine · ${plan.data.bezeichnung}` : "Serientermine"} beiSchliessen={schliessen}>
      {plan.isPending ? <Laden /> : plan.isError ? <FehlerAnzeige fehler={plan.error} erneut={() => void plan.refetch()} /> : (
        <div className="flex flex-col gap-3">
          {speichern.isError && <Hinweis art="fehler">{speichern.error.message}</Hinweis>}
          {doppelteZahlung && <Hinweis art="fehler">Jeden Umsatz nur für einen Termin auswählen.</Hinweis>}
          <table className="w-full text-left text-sm">
            <thead><tr className="text-muted"><th>Termin</th><th>Betrag</th><th>Stand und Zahlung</th></tr></thead>
            <tbody>
              {termine.map((t) => (
                <tr key={t.termin} className="border-t border-line-soft align-top">
                  <td className="whitespace-nowrap py-2 pr-3">
                    {t.status === "nicht_erfasst" && <input type="checkbox" className="mr-2"
                      aria-label={`Termin ${t.termin} erfassen`} checked={!abwahlen.includes(t.termin)}
                      onChange={(e) => setAbwahlen(e.target.checked ? abwahlen.filter((d) => d !== t.termin) : [...abwahlen, t.termin])} />}
                    <Datum iso={t.termin} />
                  </td>
                  <td className="whitespace-nowrap py-2 pr-3">
                    <Betrag wert={Number(t.betrag)} />
                    {t.offen != null && Number(t.offen) !== t.betrag && <div className="text-muted">
                      Offen <Betrag wert={Number(t.offen)} />
                    </div>}
                  </td>
                  <td className="py-2">
                    <span>{!t.faellig && t.status !== "geplant" ? "Geplant · " : ""}{STATUS[t.status]}</span>
                    {t.bankvorschlaege.length > 0 && (
                      <div className="mt-1 flex flex-col gap-1">
                        <Auswahl aria-label={`Bankumsatz für ${t.termin}`} value={auswahl(t)?.vorschlag_hash ?? ""}
                          onChange={(e) => setBankwahl({ ...bankwahl, [t.termin]: e.target.value })}>
                          <option value="">Bankumsatz wählen</option>
                          {t.bankvorschlaege.map((v) => (
                            <option key={v.umsatz_id} value={v.vorschlag_hash}>
                              {v.buchungstag} · {v.gegenpartei || "Empfänger unbekannt"} · {Number(v.rest).toLocaleString("de-DE", { style: "currency", currency: "EUR" })} · Umsatz #{v.umsatz_id}
                            </option>
                          ))}
                        </Auswahl>
                        <ul aria-label="Zuordnungsgründe" className="m-0 list-none p-0 text-[13px] text-muted">
                          {t.bankvorschlaege.map((v) => <li key={v.umsatz_id}>
                            <Datum iso={v.buchungstag} /> · {v.gegenpartei || "Empfänger unbekannt"} · <Betrag wert={Number(v.betrag)} />
                            {Number(v.betrag) !== Number(v.rest) && <> · offen <Betrag wert={Number(v.rest)} /></>}
                            {v.verwendungszweck && <div>{v.verwendungszweck}</div>}
                            <div>{v.gruende.join(" · ")}</div>
                          </li>)}
                        </ul>
                      </div>
                    )}
                    {t.altbestand.length > 0 && (
                      <ul className="m-0 list-none p-0 text-[13px]">
                        {t.altbestand.map((a) => (
                          <li key={`${a.art}:${a.id}`}>
                            <label className="flex items-center gap-1">
                              {a.uebernehmbar && <input type="checkbox"
                                checked={altwahl[t.termin] === `${a.art}:${a.id}`}
                                onChange={(e) => setAltwahl({ ...altwahl, [t.termin]: e.target.checked ? `${a.art}:${a.id}` : "" })} />}
                              {a.art === "gruppe" ? "Gruppe" : "Ausgabe"} #{a.id} · <Datum iso={a.datum} /> ·
                              {a.bezeichnung} · <Betrag wert={Number(a.betrag)} />
                            </label>
                          </li>
                        ))}
                        {t.neu_erlaubt && <li><label className="flex items-center gap-1">
                          <input type="checkbox" checked={altwahl[t.termin] === "neu"}
                            onChange={(e) => setAltwahl({ ...altwahl, [t.termin]: e.target.checked ? "neu" : "" })} />
                          Trotz möglicher Dublette neu erfassen
                        </label></li>}
                      </ul>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex flex-wrap justify-end gap-2">
            {eindeutig.length > 0 && <Button disabled={speichern.isPending}
              onClick={() => setBankwahl((bisher) => ({ ...bisher, ...Object.fromEntries(eindeutig) }))}>Eindeutige Treffer auswählen</Button>}
            {(bestand.length > 0 || trotzAltbestand.length > 0) && <Button disabled={speichern.isPending}
              onClick={() => speichern.mutate({ bestand, trotz_altbestand: trotzAltbestand }, { onSuccess: () => setAltwahl({}) })}>
              Auswahl zu Dubletten übernehmen
            </Button>}
            {erfassen.length > 0 && <Button disabled={speichern.isPending}
              onClick={() => speichern.mutate({ termine: erfassen.map((t) => t.termin) })}>Ausgewählte Termine erfassen ({erfassen.length})</Button>}
            {zahlungen.length > 0 && <Button variante="primaer" disabled={speichern.isPending || doppelteZahlung}
              onClick={() => speichern.mutate({ zahlungen }, { onSuccess: () => setBankwahl({}) })}>Zahlungen bestätigen ({zahlungen.length})</Button>}
            <Button variante="leise" onClick={schliessen}>Schließen</Button>
          </div>
        </div>
      )}
    </Dialog>
  );
}
