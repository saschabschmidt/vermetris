import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Auswahl, Betrag, Button, Eingabe, Feld, Hinweis } from "../design";
import { q5, useQ5Abschluesse } from "../api/q5";
import type { Abschluss, BezugIn, Kreis, Jahreskorrektur, JahreskorrekturIn, Korrekturbezug, Quelle, Quellart, SonderpostenIn, Stammdaten } from "../api/q5";
import { QuellenAuswahl } from "./QuellenAuswahl";
import type { Pruefaktion } from "./q5JahresablaufHelfer";

type Kontext = { k: Kreis; jahr: number; stamm: Stammdaten; fertig: () => void };
type Original = { abschluss: number; art: Quellart; id: number; label: string; pid: number | null; rolle: SonderpostenIn["rolle"] | null; kategorie: string };
const hinweis = "Keine Steuerberatung; Ergebnisse vor Abgabe steuerlich prüfen lassen.";
const leer = { zahlung_id: null, ausgabe_position_id: null, begruendung: "", bestaetigt: false, aktiv: true };

function Fehler({ e }: { e: unknown }) { return e ? <Hinweis art="fehler">{e instanceof Error ? e.message : "Speichern nicht möglich."}</Hinweis> : null; }
function Check({ label, wert, setzen }: { label: string; wert: boolean; setzen: (v: boolean) => void }) {
  return <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-accent" checked={wert} onChange={e => setzen(e.target.checked)} />{label}</label>;
}
function Begruendung({ wert, setzen }: { wert: string; setzen: (v: string) => void }) {
  return <Feld label="Begründung"><Eingabe required value={wert} onChange={e => setzen(e.target.value)} /></Feld>;
}
function Beleg({ wert, setzen, stamm, pflicht = false }: { wert: number | null; setzen: (v: number | null) => void; stamm: Stammdaten; pflicht?: boolean }) {
  return <Feld label="Beleg"><Auswahl required={pflicht} value={wert ?? ""} onChange={e => setzen(e.target.value ? Number(e.target.value) : null)}><option value="">Beleg wählen</option>{stamm.belege.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Auswahl></Feld>;
}
function Liste<T extends { id: number; aktiv: boolean; bestaetigt: boolean }>({ daten, pfad, beschreibung, edit, fertig }: { daten: T[]; pfad: string; beschreibung: (z: T) => string; edit: (z: T) => void; fertig: () => void }) {
  const del = useMutation({ mutationFn: (id: number) => q5(pfad + "/" + id, "DELETE"), onSuccess: fertig });
  return <><ul className="grid gap-2">{daten.map(z => <li key={z.id} className="flex flex-wrap items-center gap-2 rounded border border-line p-2 text-sm">
    <span className="flex-1">{beschreibung(z)} · {z.aktiv ? z.bestaetigt ? "Bestätigt" : "Unbestätigt" : "Inaktiv"}</span>
    {z.aktiv ? <><Button groesse="klein" onClick={() => edit(z)}>Bearbeiten</Button><Button groesse="klein" variante="leise" disabled={del.isPending} onClick={() => del.mutate(z.id)}>Deaktivieren</Button></> : null}
  </li>)}</ul><Fehler e={del.error} /></>;
}
function JahresForm({ jahr, stamm, fertig, quellen, edit, start }: Kontext & { quellen: Quelle[]; edit: Jahreskorrektur | null; start?: Quelle }) {
  const [art, setArt] = useState<"zahlung" | "ausgabe_position">((edit?.quellart ?? start?.quellart) === "ausgabe_position" ? "ausgabe_position" : "zahlung");
  const [p, setP] = useState<JahreskorrekturIn>(edit ? { zahlung_id: edit.zahlung_id, ausgabe_position_id: edit.ausgabe_position_id, zahlungsjahr: edit.zahlungsjahr,
    zieljahr: edit.zieljahr, faellig_am: edit.faellig_am, regelmaessig_bestaetigt: edit.regelmaessig_bestaetigt, dokument_id: edit.dokument_id, begruendung: edit.begruendung, bestaetigt: edit.bestaetigt, aktiv: edit.aktiv } :
    { ...leer, zahlung_id: start?.quellart === "zahlung" ? start.quell_id : null, ausgabe_position_id: start?.quellart === "ausgabe_position" ? start.quell_id : null, zahlungsjahr: start?.zahlungsjahr ?? jahr, zieljahr: start?.vorschlag?.zieljahr ?? jahr - 1, faellig_am: "", regelmaessig_bestaetigt: false, dokument_id: null });
  const setzen = (v: Partial<JahreskorrekturIn>) => setP(x => ({ ...x, bestaetigt: false, ...v }));
  const m = useMutation({ mutationFn: () => q5("/jahreskorrekturen" + (edit ? "/" + edit.id : ""), edit ? "PUT" : "POST", p), onSuccess: fertig });
  const auswahl = quellen.find(x => x.quellart === art && x.quell_id === (art === "zahlung" ? p.zahlung_id : p.ausgabe_position_id));
  const geeignete = quellen.filter(q => q.quellart === art && Number(q.betrag) > 0 && (q.datum.slice(5) >= "12-22" || q.datum.slice(5) <= "01-10"));
  return <form aria-label="Jahreskorrektur" className="grid gap-2 rounded border border-line p-3" onSubmit={e => { e.preventDefault(); m.mutate(); }}>
    <p className="text-sm">Nur regelmäßig wiederkehrende Posten, wenn Zahlung und Fälligkeit im selben Zehn-Tage-Fenster liegen.</p>
    <Feld label="Quellart"><Auswahl disabled={!!edit} value={art} onChange={e => { setArt(e.target.value as typeof art); setzen({ zahlung_id: null, ausgabe_position_id: null, faellig_am: "", regelmaessig_bestaetigt: false, begruendung: "", dokument_id: null, zahlungsjahr: jahr, zieljahr: jahr - 1 }); }}><option value="zahlung">Zahlung</option><option value="ausgabe_position">Ausgabenposition</option></Auswahl></Feld>
    <QuellenAuswahl label="Quelle" disabled={!!edit} wert={art === "zahlung" ? p.zahlung_id : p.ausgabe_position_id} quellen={geeignete} setzen={id => {
      const q = geeignete.find(x => x.quell_id === id);
      setzen({ zahlung_id: art === "zahlung" ? id : null, ausgabe_position_id: art === "ausgabe_position" ? id : null, zahlungsjahr: q?.zahlungsjahr ?? jahr, zieljahr: q ? q.zahlungsjahr + (q.datum.slice(5) >= "12-22" ? 1 : -1) : jahr - 1, faellig_am: "", regelmaessig_bestaetigt: false, begruendung: "", dokument_id: null });
    }} />
    {auswahl?.vorschlag ? <Button onClick={() => setzen({ faellig_am: auswahl.vorschlag!.faellig_am, zieljahr: auswahl.vorschlag!.zieljahr, regelmaessig_bestaetigt: false })}>Unbestätigten Vorschlag übernehmen ({auswahl.vorschlag.zieljahr})</Button> : null}
    <p className="text-sm">Zahlungsjahr: {p.zahlungsjahr}</p>
    <Feld label="Wirtschaftliches Zieljahr"><Auswahl value={p.zieljahr} onChange={e => setzen({ zieljahr: Number(e.target.value), faellig_am: "", regelmaessig_bestaetigt: false })}><option value={p.zahlungsjahr - 1}>{p.zahlungsjahr - 1}</option><option value={p.zahlungsjahr + 1}>{p.zahlungsjahr + 1}</option></Auswahl></Feld>
    <Feld label="Fällig am"><Eingabe required type="date" value={p.faellig_am} onChange={e => setzen({ faellig_am: e.target.value, regelmaessig_bestaetigt: false })} /></Feld>
    <Check label="Regelmäßig wiederkehrend; wirtschaftliche Zugehörigkeit geprüft" wert={p.regelmaessig_bestaetigt} setzen={v => setzen({ regelmaessig_bestaetigt: v })} />
    <Begruendung wert={p.begruendung} setzen={v => setzen({ begruendung: v })} /><Beleg stamm={stamm} wert={p.dokument_id} setzen={v => setzen({ dokument_id: v })} />
    <Check label="Jahreskorrektur fachlich bestätigt" wert={p.bestaetigt} setzen={v => setzen({ bestaetigt: v })} />
    <Button type="submit" variante="primaer" disabled={m.isPending || !p.regelmaessig_bestaetigt || !auswahl}>Jahreskorrektur speichern</Button><Fehler e={m.error} />
  </form>;
}
function originale(a: Abschluss[]): Original[] {
  const m = new Map<string, Original>();
  for (const ab of a) {
    for (const p of ab.daten.pruefliste) {
      if (Number(p.betrag) <= 0 || p.objektweiter_rest) continue;
      const art = p.originalquelle ?? (p.zahlung_id ? "zahlung" : p.quelle);
      const id = p.original_id ?? p.zahlung_id ?? p.quelle_id;
      if (!["zahlung", "ausgabe_position", "sonderposten"].includes(art)) continue;
      const key = [ab.id, art, id].join(":");
      if (m.has(key)) continue;
      m.set(key, { abschluss: ab.id, art: art as Quellart, id, label: ab.jahr + " · " + art + " " + id + " · " + p.datum + " · " + (p.kategorie ?? ""),
        pid: art === "sonderposten" && p.zuordnungen.length === 1 ? p.zuordnungen[0].eigentuemer_id : null,
        rolle: art === "sonderposten" ? p.art === "sondereinnahmen" ? "sondereinnahme" : "sonderwerbungskosten" : null, kategorie: p.kategorie ?? "sonstiges" });
    }
  }
  return [...m.values()];
}
const originalKey = (x: Original) => [x.abschluss, x.art, x.id].join(":");
function OriginalAuswahl({ werte, wert, setzen }: { werte: Original[]; wert: string; setzen: (x: Original | undefined) => void }) {
  return <Feld label="Bestätigte Originalquelle"><Auswahl required value={wert} onChange={e => setzen(werte.find(x => originalKey(x) === e.target.value))}><option value="">Original auswählen</option>{werte.map(x => <option key={originalKey(x)} value={originalKey(x)}>{x.label}</option>)}</Auswahl></Feld>;
}
function BezugForm({ k, jahr, fertig, quellen, urspruenge, edit, start }: Kontext & { quellen: Quelle[]; urspruenge: Original[]; edit: Korrekturbezug | null; start?: Quelle }) {
  const [art, setArt] = useState<Quellart>(edit?.quellart ?? start?.quellart ?? "zahlung");
  const [p, setP] = useState<BezugIn>(edit ? { zahlung_id: edit.zahlung_id, ausgabe_position_id: edit.ausgabe_position_id, sonderposten_id: edit.sonderposten_id,
    kreis_id: edit.kreis_id, jahr: edit.jahr, original_abschluss_id: edit.original_abschluss_id, original_quelle: edit.original_quelle, original_quelle_id: edit.original_quelle_id,
    verteilung: edit.verteilung, begruendung: edit.begruendung, bestaetigt: edit.bestaetigt, aktiv: edit.aktiv } :
    { ...leer, kreis_id: k.id, jahr, zahlung_id: start?.quellart === "zahlung" ? start.quell_id : null, ausgabe_position_id: start?.quellart === "ausgabe_position" ? start.quell_id : null, sonderposten_id: start?.quellart === "sonderposten" ? start.quell_id : null, original_abschluss_id: null, original_quelle: null, original_quelle_id: null, verteilung: "spiegeln" });
  const setzen = (v: Partial<BezugIn>) => setP(x => ({ ...x, bestaetigt: false, ...v }));
  const m = useMutation({ mutationFn: () => q5("/korrekturbezuege" + (edit ? "/" + edit.id : ""), edit ? "PUT" : "POST", p), onSuccess: fertig });
  const resetOriginal = { original_abschluss_id: null, original_quelle: null, original_quelle_id: null };
  const quellenwahl = quellen.filter(q => q.quellart === art && q.zahlungsjahr === jahr && Number(q.betrag) < 0);
  const quellenId = art === "zahlung" ? p.zahlung_id : art === "ausgabe_position" ? p.ausgabe_position_id : p.sonderposten_id;
  const gueltigeQuelle = quellenwahl.some(q => q.quell_id === quellenId);
  return <form aria-label="Korrekturbezug" className="grid gap-2 rounded border border-line p-3" onSubmit={e => { e.preventDefault(); m.mutate(); }}>
    <Feld label="Quellart"><Auswahl disabled={!!edit} value={art} onChange={e => { setArt(e.target.value as Quellart); setzen({ zahlung_id: null, ausgabe_position_id: null, sonderposten_id: null, verteilung: "spiegeln", ...resetOriginal, begruendung: "" }); }}><option value="zahlung">Zahlung</option><option value="ausgabe_position">Ausgabenposition</option><option value="sonderposten">Sonderposten</option></Auswahl></Feld>
    <QuellenAuswahl label="Negative Quelle" disabled={!!edit} wert={art === "zahlung" ? p.zahlung_id : art === "ausgabe_position" ? p.ausgabe_position_id : p.sonderposten_id} quellen={quellenwahl}
      setzen={id => setzen({ zahlung_id: art === "zahlung" ? id : null, ausgabe_position_id: art === "ausgabe_position" ? id : null, sonderposten_id: art === "sonderposten" ? id : null, ...resetOriginal, begruendung: "" })} />
    <Feld label="Verteilung der Korrektur"><Auswahl value={p.verteilung} onChange={e => setzen({ verteilung: e.target.value as BezugIn["verteilung"], ...resetOriginal })}><option value="spiegeln">Original-Zuordnung spiegeln</option>{art !== "sonderposten" ? <option value="aktuell">Ausdrücklich nach aktuellen Quoten</option> : null}</Auswahl></Feld>
    {p.verteilung === "spiegeln" ? <OriginalAuswahl werte={urspruenge.filter(x => x.art === art)} wert={[p.original_abschluss_id, p.original_quelle, p.original_quelle_id].join(":")} setzen={x => setzen(x ? { original_abschluss_id: x.abschluss, original_quelle: x.art, original_quelle_id: x.id } : resetOriginal)} /> : null}
    <Begruendung wert={p.begruendung} setzen={v => setzen({ begruendung: v })} />
    <Check label="Korrektur fachlich bestätigt" wert={p.bestaetigt} setzen={v => setzen({ bestaetigt: v })} />
    <Button type="submit" variante="primaer" disabled={m.isPending || !gueltigeQuelle || (p.verteilung === "spiegeln" && !p.original_abschluss_id)}>Korrekturbezug speichern</Button><Fehler e={m.error} />
  </form>;
}
function Erstattung({ k, jahr, stamm, fertig, urspruenge }: Kontext & { urspruenge: Original[] }) {
  const [o, setO] = useState<Original>();
  const [betrag, setBetrag] = useState("");
  const [datum, setDatum] = useState(jahr + "-01-01");
  const [begruendung, setBegruendung] = useState("");
  const [beleg, setBeleg] = useState<number | null>(null);
  const [bestaetigt, setBestaetigt] = useState(false);
  const m = useMutation({ mutationFn: () => q5("/sonderposten/korrektur", "POST", { posten: {
    kreis_id: k.id, eigentuemer_id: o!.pid, jahr, datum, betrag, rolle: o!.rolle, kategorie: o!.kategorie, begruendung, dokument_id: beleg, bestaetigt, aktiv: true, keine_dublette: false
  }, original_abschluss_id: o!.abschluss, original_quelle_id: o!.id }), onSuccess: fertig });
  return <form aria-label="Sonderposten-Erstattung" className="grid gap-2 rounded border border-line p-3" onSubmit={e => { e.preventDefault(); m.mutate(); }}>
    <OriginalAuswahl werte={urspruenge.filter(x => x.art === "sonderposten" && x.pid !== null && k.beteiligte.some(b => b.eigentuemer_id === x.pid))} wert={o ? originalKey(o) : ""} setzen={v => { setO(v); setBetrag(""); setBegruendung(""); setBeleg(null); setBestaetigt(false); }} />
    <Feld label="Erstattungsbetrag (negativ, €)"><Eingabe required type="number" max={-0.01} step="0.01" value={betrag} onChange={e => { setBetrag(e.target.value); setBestaetigt(false); }} /></Feld>
    <Feld label="Zahlungsdatum"><Eingabe required type="date" value={datum} onChange={e => { setDatum(e.target.value); setBestaetigt(false); }} /></Feld>
    <Begruendung wert={begruendung} setzen={v => { setBegruendung(v); setBestaetigt(false); }} />
    <Beleg wert={beleg} setzen={v => { setBeleg(v); setBestaetigt(false); }} stamm={stamm} pflicht />
    <Check label="Erstattung und Originalbezug fachlich bestätigt" wert={bestaetigt} setzen={setBestaetigt} />
    <Button type="submit" variante="primaer" disabled={!o || !beleg || !bestaetigt || m.isPending}>Negative Erstattung speichern</Button><Fehler e={m.error} />
  </form>;
}
export function Q5Korrekturen({ k, jahr, stamm, fertig, bereich, aktion }: Kontext & { bereich: "pruefung" | "historie"; aktion?: Pruefaktion | null }) {
  const [editJ, setEditJ] = useState<Jahreskorrektur | null>(null);
  const [editK, setEditK] = useState<Korrekturbezug | null>(null);
  const [lauf, setLauf] = useState(0);
  const params = "?kreis_id=" + k.id + "&jahr=" + jahr;
  const qs = useQuery({ queryKey: ["q5","quellen",k.id,jahr], queryFn: () => q5<Quelle[]>("/quellen" + params) });
  const js = useQuery({ queryKey: ["q5","jahreskorrekturen",k.id,jahr], queryFn: () => q5<Jahreskorrektur[]>("/jahreskorrekturen" + params) });
  const ks = useQuery({ queryKey: ["q5","korrekturbezuege",k.id,jahr], queryFn: () => q5<Korrekturbezug[]>("/korrekturbezuege" + params) });
  const as = useQ5Abschluesse(k.id);
  const ctx = { k, jahr, stamm, fertig: () => { setEditJ(null); setEditK(null); setLauf(x => x + 1); fertig(); } };
  const urspruenge = originale((as.data ?? []).filter(x => x.jahr <= jahr));
  const [startIgnorieren, setStartIgnorieren] = useState(false);
  const start = startIgnorieren ? undefined : qs.data?.find(q => q.quellart === aktion?.quelle?.art && q.quell_id === aktion?.quelle?.id);
  const jahresEdit = editJ ?? (aktion?.ziel === "q5-jahreskorrektur" && start ? js.data?.find(x => x.aktiv && x.quellart === start.quellart && x.quell_id === start.quell_id) ?? null : null);
  const korrekturEdit = editK ?? (aktion?.ziel === "q5-korrektur" && start ? ks.data?.find(x => x.aktiv && x.quellart === start.quellart && x.quell_id === start.quell_id) ?? null : null);
  return <div className="grid gap-3">
    <Fehler e={qs.error || js.error || ks.error || as.error} />
    {bereich === "pruefung" ? <>
    <Button variante="leise" onClick={() => { setEditJ(null); setEditK(null); setStartIgnorieren(true); setLauf(x => x + 1); }}>Korrekturentwürfe zurücksetzen</Button>
    <details id="q5-jahreskorrektur" open={aktion?.ziel === "q5-jahreskorrektur" ? true : undefined} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Jahreskorrekturen (§ 11 EStG)</summary><div className="mt-3 grid gap-3"><p className="text-sm text-muted">{hinweis}</p>
      <Liste daten={js.data ?? []} pfad="/jahreskorrekturen" beschreibung={z => z.quellart + " " + z.quell_id + ": " + z.zahlungsjahr + " → " + z.zieljahr} edit={z => { setStartIgnorieren(true); setEditJ(z); setLauf(x => x + 1); }} fertig={ctx.fertig} />
      <JahresForm key={(jahresEdit?.id ?? "neu") + "-" + lauf + "-" + (start?.quell_id ?? "")} {...ctx} quellen={qs.data ?? []} edit={jahresEdit} start={aktion?.ziel === "q5-jahreskorrektur" && start?.vorschlag ? start : undefined} />
    </div></details>
    <details id="q5-korrektur" open={aktion?.ziel === "q5-korrektur" ? true : undefined} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Korrekturen und Erstattungen</summary><div className="mt-3 grid gap-3">
      <Liste daten={ks.data ?? []} pfad="/korrekturbezuege" beschreibung={z => z.quellart + " " + z.quell_id + " · " + z.verteilung} edit={z => { setStartIgnorieren(true); setEditK(z); setLauf(x => x + 1); }} fertig={ctx.fertig} />
      <BezugForm key={(korrekturEdit?.id ?? "neu") + "-" + lauf + "-" + (start?.quell_id ?? "")} {...ctx} quellen={qs.data ?? []} urspruenge={urspruenge} edit={korrekturEdit} start={aktion?.ziel === "q5-korrektur" && start && Number(start.betrag) < 0 && start.zahlungsjahr === jahr ? start : undefined} />
      {k.rechtsform !== "alleineigentum" ? <details><summary className="cursor-pointer">Negative Sonderposten-Erstattung</summary><Erstattung key={lauf} {...ctx} urspruenge={urspruenge} /></details> : null}
    </div></details>
    </> : null}
    {bereich === "historie" ? <details className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Jahresabschluss-Historie</summary><div className="mt-3 grid gap-2">
      {(as.data ?? []).filter(x => x.jahr === jahr).map(x => <div key={x.id} className="rounded border border-line p-2 text-sm">{x.bestaetigt_am} · {x.ersetzt_am ? "Ersetzt am " + x.ersetzt_am : "Letzter Abschluss"} · Version {x.version.slice(0,12)} · Ergebnis im historischen Abschluss: <Betrag wert={Number(x.daten.ergebnis)} waehrung /></div>)}
    </div></details> : null}
  </div>;
}
