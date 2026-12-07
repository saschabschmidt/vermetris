// Erweiterte Eingaben erst bei Bedarf, getrennt vom Schnellweg.
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Auswahl, Button, Eingabe, Feld, Hinweis } from "../design";
import { q5 } from "../api/q5";
import { QuellenAuswahl } from "./QuellenAuswahl";
import type { Quelle } from "../api/q5";
import type { Belegt, Kreis, Stammdaten, SonderpostenIn, Sonderposten, Sonderzuordnung, SonderzuordnungIn, Tranche, TrancheIn, TrancheVorschlag, Verteilung, VerteilungIn } from "../api/q5";

export type QuellenAktion = { art: "ausgabe" | "zahlung" | "82b"; id: number; lauf: number };

const hinweis = "Keine Steuerberatung; Ergebnisse vor Abgabe steuerlich prüfen lassen.";
const gesellschaft = new Set(["vv_gbr", "vv_egbr", "vv_ohg", "vv_kg"]);
function Fehler({ fehler }: { fehler: unknown }) {
  return fehler ? <Hinweis art="fehler">{fehler instanceof Error ? fehler.message : "Speichern nicht möglich."}</Hinweis> : null;
}
function Text({ label, wert, set, typ = "text", pflicht = false }: { label: string; wert: string | null; set: (v: string) => void; typ?: string; pflicht?: boolean }) {
  return <Feld label={label}><Eingabe type={typ} required={pflicht} value={wert ?? ""} onChange={e => set(e.target.value)} /></Feld>;
}
function Check({ label, wert, set }: { label: string; wert: boolean; set: (v: boolean) => void }) {
  return <label className="flex gap-2 text-sm"><input className="accent-accent" type="checkbox" checked={wert} onChange={e => set(e.target.checked)} />{label}</label>;
}
function Nummer({ label, wert, set, min = 1, max, gesperrt = false }: { label: string; wert: number | null; set: (v: number | null) => void; min?: number; max?: number; gesperrt?: boolean }) {
  return <Feld label={label}><Eingabe type="number" min={min} max={max} disabled={gesperrt} value={wert ?? ""} onChange={e => set(e.target.value ? Number(e.target.value) : null)} /></Feld>;
}
function Beleg({ stamm, wert, set, pflicht = true }: { stamm: Stammdaten; wert: number | null; set: (v: number | null) => void; pflicht?: boolean }) {
  return <Feld label="Beleg"><Auswahl required={pflicht} value={wert || ""} onChange={e => set(e.target.value ? Number(e.target.value) : null)}>
    <option value="">Beleg wählen</option>{stamm.belege.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}
  </Auswahl></Feld>;
}
function Person({ k, jahr, stamm, wert, set, gesperrt = false }: { k: Kreis; jahr: number; stamm: Stammdaten; wert: number; set: (v: number) => void; gesperrt?: boolean }) {
  const ids = [...new Set(k.beteiligte.filter(b => b.gueltig_ab <= jahr + "-12-31" && (!b.gueltig_bis || b.gueltig_bis >= jahr + "-01-01")).map(b => b.eigentuemer_id))];
  return <Feld label="Beteiligter"><Auswahl disabled={gesperrt} required value={wert || ""} onChange={e => set(Number(e.target.value))}><option value="">Person wählen</option>{ids.map(id => <option key={id} value={id}>{stamm.eigentuemer.find(p => p.id === id)?.name ?? id}</option>)}</Auswahl></Feld>;
}
function Nachweis({ p, stamm, set }: { p: Belegt; stamm: Stammdaten; set: (v: Partial<Belegt>) => void }) {
  return <>
    <Text label="Begründung" wert={p.begruendung} pflicht set={v => set({ begruendung: v, bestaetigt: false })} />
    <Beleg stamm={stamm} wert={p.dokument_id} set={v => set({ dokument_id: v ?? 0, bestaetigt: false })} />
    <Check label="Fachlich geprüft und bestätigt" wert={p.bestaetigt} set={v => set({ bestaetigt: v })} />
  </>;
}
const leer: Belegt = { begruendung: "", dokument_id: 0, bestaetigt: false, aktiv: true };
type Kontext = { k: Kreis; jahr: number; stamm: Stammdaten; fertig: () => void };

function Liste<T extends { id: number; aktiv: boolean; bestaetigt: boolean }>({ daten, pfad, text, edit, fertig, schreibbar }: { daten: T[]; pfad: string; text: (x: T) => string; edit: (x: T) => void; fertig: () => void; schreibbar: boolean }) {
  const del = useMutation({ mutationFn: (id: number) => q5<unknown>(pfad + "/" + id, "DELETE"), onSuccess: fertig });
  return <><ul className="grid gap-2">{daten.map(x => <li key={x.id} className="flex flex-wrap items-center gap-2 rounded border border-line p-2 text-sm">
    <span className="flex-1">{text(x)} · {x.aktiv ? x.bestaetigt ? "Bestätigt" : "Unbestätigt" : "Inaktiv – deaktiviert oder Beteiligter entfernt"}</span>
    {schreibbar && x.aktiv ? <><Button groesse="klein" onClick={() => edit(x)}>Bearbeiten</Button><Button groesse="klein" variante="leise" disabled={del.isPending} onClick={() => del.mutate(x.id)}>Deaktivieren</Button></> : null}
  </li>)}</ul><Fehler fehler={del.error} /></>;
}
function SonderForm({ k, jahr, stamm, fertig, initial, ident }: Kontext & { initial?: SonderpostenIn; ident?: number }) {
  const [p, setP] = useState<SonderpostenIn>(initial ?? { ...leer, kreis_id: k.id, jahr, eigentuemer_id: 0, datum: jahr + "-01-01", betrag: "", rolle: "sonderwerbungskosten", kategorie: "schuldzinsen", keine_dublette: false });
  const setzen = (v: Partial<SonderpostenIn>) => setP(x => ({ ...x, bestaetigt: false, ...v }));
  const m = useMutation({ mutationFn: () => q5(ident ? "/sonderposten/" + ident : "/sonderposten", ident ? "PUT" : "POST", p), onSuccess: fertig });
  return <form aria-label="Sonderposten" className="grid gap-2 rounded border border-line p-3" onSubmit={e => { e.preventDefault(); m.mutate(); }}>
    <Person k={k} jahr={jahr} stamm={stamm} wert={p.eigentuemer_id} gesperrt={!!ident} set={v => setzen({ eigentuemer_id: v, keine_dublette: false, begruendung: "", dokument_id: 0 })} />
    <Feld label="Rolle"><Auswahl value={p.rolle} onChange={e => setzen({ rolle: e.target.value as SonderpostenIn["rolle"], kategorie: e.target.value === "sondereinnahme" ? "sonstiges" : "schuldzinsen", keine_dublette: false })}><option value="sonderwerbungskosten">Sonderwerbungskosten</option><option value="sondereinnahme">Sondereinnahme</option></Auswahl></Feld>
    <Text label="Kategorie" wert={p.kategorie} pflicht set={v => setzen({ kategorie: v, keine_dublette: false })} />
    <Text label="Zahlungsdatum" typ="date" wert={p.datum} pflicht set={v => setzen({ datum: v, keine_dublette: false })} />
    <Text label="Betrag (€)" wert={p.betrag} pflicht set={v => setzen({ betrag: v.replace(",", "."), keine_dublette: false })} />
    <Check label="Keine Dublette – mit Ausgaben und Darlehenszahlungen abgeglichen" wert={p.keine_dublette} set={v => setzen({ keine_dublette: v })} />
    <Nachweis p={p} stamm={stamm} set={setzen} />
    <Button type="submit" variante="primaer" disabled={m.isPending}>Sonderposten speichern</Button><Fehler fehler={m.error} />
  </form>;
}
function ZuordnungForm({ k, jahr, stamm, fertig, initial, ident, aktion, quellen }: Kontext & { initial?: SonderzuordnungIn; ident?: number; aktion?: QuellenAktion; quellen: Quelle[] }) {
  const [p, setP] = useState<SonderzuordnungIn>(initial ?? { ...leer, kreis_id: k.id, jahr, eigentuemer_id: 0, betrag: "",
    ausgabe_position_id: aktion?.art === "ausgabe" ? aktion.id : null, zahlung_id: aktion?.art === "zahlung" ? aktion.id : null,
    rolle: aktion?.art === "zahlung" ? "sondereinnahme" : "sonderwerbungskosten" });
  const [art, setArt] = useState<"ausgabe" | "zahlung">(p.zahlung_id ? "zahlung" : "ausgabe");
  const passende = quellen.filter(q => q.quellart === (art === "ausgabe" ? "ausgabe_position" : "zahlung") && q.steuerjahr === jahr);
  const quelleGueltig = passende.some(q => q.quell_id === (art === "ausgabe" ? p.ausgabe_position_id : p.zahlung_id));
  const setzen = (v: Partial<SonderzuordnungIn>) => setP(x => ({ ...x, bestaetigt: false, ...v }));
  const m = useMutation({ mutationFn: () => q5(ident ? "/sonderzuordnungen/" + ident : "/sonderzuordnungen", ident ? "PUT" : "POST", p), onSuccess: fertig });
  return <form aria-label="Sonderzuordnung" className="grid gap-2 rounded border border-line p-3" onSubmit={e => { e.preventDefault(); m.mutate(); }}>
    <Person k={k} jahr={jahr} stamm={stamm} wert={p.eigentuemer_id} gesperrt={!!ident} set={v => setzen({ eigentuemer_id: v, begruendung: "", dokument_id: 0 })} />
    <Feld label="Quellart"><Auswahl disabled={!!ident} value={art} onChange={e => { const a = e.target.value as typeof art; setArt(a); setzen({ ausgabe_position_id: null, zahlung_id: null, rolle: a === "zahlung" ? "sondereinnahme" : "sonderwerbungskosten", betrag: "", begruendung: "", dokument_id: 0 }); }}><option value="ausgabe">Ausgabenposition</option><option value="zahlung">Zahlung</option></Auswahl></Feld>
    <QuellenAuswahl label={art === "ausgabe" ? "Ausgabenposition" : "Zahlung"} wert={art === "ausgabe" ? p.ausgabe_position_id : p.zahlung_id} disabled={!!ident} quellen={passende} setzen={v => setzen({ ausgabe_position_id: art === "ausgabe" ? v : null, zahlung_id: art === "zahlung" ? v : null, betrag: "", begruendung: "", dokument_id: 0 })} />
    {art === "ausgabe" ? <Feld label="Rolle"><Auswahl value={p.rolle} onChange={e => setzen({ rolle: e.target.value as SonderzuordnungIn["rolle"] })}><option value="sonderwerbungskosten">Sonderwerbungskosten</option><option value="nicht_abziehbar">Nicht abziehbar</option></Auswahl></Feld> : <p className="text-sm">Sondereinnahme</p>}
    <Text label="Teilbetrag (€)" wert={p.betrag} pflicht set={v => setzen({ betrag: v.replace(",", ".") })} />
    <Nachweis p={p} stamm={stamm} set={setzen} />
    <Button type="submit" variante="primaer" disabled={m.isPending || !quelleGueltig}>Teilbetrag speichern</Button><Fehler fehler={m.error} />
  </form>;
}
function TrancheForm({ k, jahr, stamm, fertig, initial, ident }: Kontext & { initial?: TrancheIn; ident?: number }) {
  const [p, setP] = useState<TrancheIn>(initial ?? { ...leer, kreis_id: k.id, eigentuemer_id: 0, einheit_id: 0, erwerb_id: null,
    art: "entgeltlich", gruppe: null, basis: "", satz: "2", beginn: jahr + "-01-01", ende: null, bisherige_afa: null, ergaenzung: gesellschaft.has(k.rechtsform) });
  const setzen = (v: Partial<TrancheIn>) => setP(x => ({ ...x, bestaetigt: false, ...v }));
  const m = useMutation({ mutationFn: () => q5(ident ? "/afa-tranchen/" + ident : "/afa-tranchen", ident ? "PUT" : "POST", p), onSuccess: fertig });
  return <form aria-label="AfA-Tranche" className="grid gap-2 rounded border border-line p-3" onSubmit={e => { e.preventDefault(); m.mutate(); }}>
    <p className="text-sm">{p.ergaenzung ? "Ergänzungsbereich – individuelle AfA gegenüber gemeinsamer AfA" : "Persönlicher AfA-Abzug; im Kreis AfA ungeklärt wählen."}</p>
    <Person k={k} jahr={jahr} stamm={stamm} wert={p.eigentuemer_id} gesperrt={!!ident} set={v => setzen({ eigentuemer_id: v, erwerb_id: null, basis: "", bisherige_afa: null, gruppe: null, begruendung: "", dokument_id: 0 })} />
    <Feld label="Einheit"><Auswahl required value={p.einheit_id || ""} onChange={e => setzen({ einheit_id: Number(e.target.value), erwerb_id: null, basis: "", bisherige_afa: null, gruppe: null, begruendung: "", dokument_id: 0 })}><option value="">Einheit wählen</option>{[...new Set(k.einheiten.filter(u => !u.selbstgenutzt).map(u => u.einheit_id))].map(id => <option key={id} value={id}>{stamm.einheiten.find(u => u.id === id)?.name ?? id}</option>)}</Auswahl></Feld>
    <Nummer label="Erwerb-ID (optional bei Ersatznachweis)" wert={p.erwerb_id} set={v => setzen({ erwerb_id: v })} />
    {!p.ergaenzung ? <><Feld label="Art"><Auswahl value={p.art} onChange={e => setzen({ art: e.target.value as TrancheIn["art"], bisherige_afa: null, gruppe: null })}><option value="entgeltlich">Entgeltlich</option><option value="fortgefuehrt">Fortgeführt</option></Auswahl></Feld>
      <Text label="Gruppe bei Teilentgeltlichkeit" wert={p.gruppe} set={v => setzen({ gruppe: v || null })} /></> : null}
    <Text label="Anteiliges Gebäude (€)" wert={p.basis} pflicht set={v => setzen({ basis: v.replace(",", ".") })} />
    {p.art === "fortgefuehrt" ? <Text label="Bisherige AfA (€)" wert={p.bisherige_afa} pflicht set={v => setzen({ bisherige_afa: v.replace(",", ".") })} /> : null}
    <Feld label="Linearer Satz (%)"><Auswahl value={p.satz} onChange={e => setzen({ satz: e.target.value })}>{["2","2.5","3"].map(x => <option key={x} value={x}>{x.replace(".", ",")}</option>)}</Auswahl></Feld>
    <Text label="AfA-Beginn" typ="date" wert={p.beginn} pflicht set={v => setzen({ beginn: v })} />
    <Text label="AfA-Ende (optional)" typ="date" wert={p.ende} set={v => setzen({ ende: v || null })} />
    <Nachweis p={p} stamm={stamm} set={setzen} />
    <Button type="submit" variante="primaer" disabled={m.isPending}>Tranche speichern</Button><Fehler fehler={m.error} />
  </form>;
}
function VerteilungForm({ jahr, stamm, fertig, initial, ident, aktion, quellen }: Kontext & { initial?: VerteilungIn; ident?: number; aktion?: QuellenAktion; quellen: Quelle[] }) {
  const [p, setP] = useState<VerteilungIn>(initial ?? { ausgabe_position_id: aktion?.id ?? 0, jahre: 2, erstes_jahr: jahr,
    wohnzwecke_bestaetigt: false, begruendung: "", dokument_id: null, bestaetigt: false, aktiv: true });
  const setzen = (v: Partial<VerteilungIn>) => setP(x => ({ ...x, bestaetigt: false, ...v }));
  const m = useMutation({ mutationFn: () => q5(ident ? "/erhaltungsverteilungen/" + ident : "/erhaltungsverteilungen", ident ? "PUT" : "POST", p), onSuccess: fertig });
  return <form aria-label="Erhaltungsverteilung" className="grid gap-2 rounded border border-line p-3" onSubmit={e => { e.preventDefault(); m.mutate(); }}>
    <QuellenAuswahl label="Ausgabenposition" wert={p.ausgabe_position_id || null} disabled={!!ident} quellen={quellen.filter(q => q.quellart === "ausgabe_position" && q.kategorie === "instandhaltung" && q.zahlungsjahr === p.erstes_jahr && q.steuerjahr === q.zahlungsjahr)} setzen={v => setzen({ ausgabe_position_id: v ?? 0, wohnzwecke_bestaetigt: false, begruendung: "", dokument_id: null })} />
    <Nummer label="Zahlungsjahr" wert={p.erstes_jahr} min={1900} max={2200} gesperrt={!!ident} set={v => setzen({ erstes_jahr: v ?? jahr, ausgabe_position_id: 0, wohnzwecke_bestaetigt: false, begruendung: "", dokument_id: null })} />
    <Nummer label="Verteilungsjahre" wert={p.jahre} min={2} max={5} set={v => setzen({ jahre: v ?? 2 })} />
    <Check label="Überwiegend Wohnzwecke bei Leistung, kein Betriebsvermögen" wert={p.wohnzwecke_bestaetigt} set={v => setzen({ wohnzwecke_bestaetigt: v })} />
    <Text label="Begründung" wert={p.begruendung} pflicht set={v => setzen({ begruendung: v })} />
    <Beleg stamm={stamm} wert={p.dokument_id} pflicht={false} set={v => setzen({ dokument_id: v })} />
    <Check label="Verteilung fachlich geprüft und bestätigt" wert={p.bestaetigt} set={v => setzen({ bestaetigt: v })} />
    <Button type="submit" variante="primaer" disabled={m.isPending || (!ident && !quellen.some(q => q.quellart === "ausgabe_position" && q.quell_id === p.ausgabe_position_id && q.kategorie === "instandhaltung" && q.zahlungsjahr === p.erstes_jahr && q.steuerjahr === q.zahlungsjahr))}>Verteilung speichern</Button><Fehler fehler={m.error} />
  </form>;
}

export function Q5Erweiterungen({ k, jahr, stamm, fertig, aktion, schreibbar, bereich }: Kontext & { aktion: QuellenAktion | null; schreibbar: boolean; bereich: "pruefung" | "afa" }) {
  const params = "?kreis_id=" + k.id + "&jahr=" + jahr;
  const [editS, setEditS] = useState<Sonderposten | null>(null);
  const [editZ, setEditZ] = useState<Sonderzuordnung | null>(null);
  const [editT, setEditT] = useState<Tranche | null>(null);
  const [vorschlag, setVorschlag] = useState<TrancheVorschlag | null>(null);
  const [editV, setEditV] = useState<Verteilung | null>(null);
  const [lauf, setLauf] = useState(0);
  const [aktionIgnorieren, setAktionIgnorieren] = useState(false);
  const aktuelleAktion = aktionIgnorieren ? null : aktion;
  const qs = useQuery({ queryKey: ["q5","quellen",k.id,jahr], queryFn: () => q5<Quelle[]>("/quellen" + params), enabled: schreibbar });
  const s = useQuery({ queryKey: ["q5","sonderposten",k.id,jahr], queryFn: () => q5<Sonderposten[]>("/sonderposten" + params) });
  const z = useQuery({ queryKey: ["q5","sonderzuordnungen",k.id,jahr], queryFn: () => q5<Sonderzuordnung[]>("/sonderzuordnungen" + params) });
  const t = useQuery({ queryKey: ["q5","tranchen",k.id], queryFn: () => q5<Tranche[]>("/afa-tranchen?kreis_id=" + k.id) });
  const v = useQuery({ queryKey: ["q5","verteilungen",k.id,jahr], queryFn: () => q5<Verteilung[]>("/erhaltungsverteilungen" + params) });
  const vs = useQuery({ queryKey: ["q5","tranche-vorschlaege",k.id,jahr], queryFn: () => q5<TrancheVorschlag[]>("/afa-tranchen/vorschlaege" + params), enabled: schreibbar });
  const name = (id: number) => stamm.eigentuemer.find(p => p.id === id)?.name ?? "Beteiligter " + id;
  const ctx = { k, jahr, stamm, fertig: () => { setEditS(null); setEditZ(null); setEditT(null); setVorschlag(null); setEditV(null); setLauf(x => x + 1); fertig(); } };
  const sonder = schreibbar && k.rechtsform !== "alleineigentum";
  const zInitial = editZ ? { ...leer, kreis_id: editZ.kreis_id, eigentuemer_id: editZ.eigentuemer_id, jahr: editZ.jahr, ausgabe_position_id: editZ.ausgabe_position_id, zahlung_id: editZ.zahlung_id, betrag: String(editZ.betrag), rolle: editZ.rolle, begruendung: editZ.begruendung, dokument_id: editZ.dokument_id, bestaetigt: editZ.bestaetigt, aktiv: editZ.aktiv } : undefined;
  const vInitial = editV && editV.ausgabe_position_id ? { ausgabe_position_id: editV.ausgabe_position_id, jahre: editV.jahre, erstes_jahr: editV.erstes_jahr, wohnzwecke_bestaetigt: editV.wohnzwecke_bestaetigt, begruendung: editV.begruendung, dokument_id: editV.dokument_id, bestaetigt: editV.bestaetigt, aktiv: editV.aktiv } : undefined;
  const tInitial = editT ? (({ id, ...rest }) => { void id; return rest; })(editT) : vorschlag ? { ...leer, ...vorschlag, kreis_id: k.id, gruppe: null, ende: null, ergaenzung: false } : undefined;
  const sInitial = editS ? (({ id, ...rest }) => { void id; return rest; })(editS) : undefined;
  return <div className="grid gap-3">
    <Fehler fehler={qs.error || s.error || z.error || t.error || v.error || vs.error} />
    {schreibbar ? <Button variante="leise" onClick={() => { setEditS(null); setEditZ(null); setEditT(null); setVorschlag(null); setEditV(null); setAktionIgnorieren(true); setLauf(x => x + 1); }}>Entwürfe zurücksetzen</Button> : null}
    {bereich === "afa" ? <><details id="q5-sonderposten" open={aktuelleAktion && aktuelleAktion.art !== "82b" ? true : undefined} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Sonderposten und Sonderzuordnungen</summary>
      <div className="mt-3 grid gap-3">
        <p className="text-sm text-muted">{hinweis}</p>
        <Liste daten={s.data ?? []} pfad="/sonderposten" text={x => name(x.eigentuemer_id) + " · Sonderposten" + (schreibbar ? " · " + x.betrag + " €" : "")} edit={setEditS} fertig={ctx.fertig} schreibbar={sonder} />
        <Liste daten={z.data ?? []} pfad="/sonderzuordnungen" text={x => name(x.eigentuemer_id) + " · " + x.quellart + " " + x.quell_id + (schreibbar ? " · " + x.betrag + " €" : "")} edit={setEditZ} fertig={ctx.fertig} schreibbar={sonder} />
        {sonder ? <><SonderForm key={(editS?.id ?? "neu") + "-" + lauf} {...ctx} initial={sInitial} ident={editS?.id} />
          <ZuordnungForm quellen={qs.data ?? []} key={(editZ?.id ?? "neu") + "-" + lauf + "-" + (aktuelleAktion?.lauf ?? 0)} {...ctx} initial={zInitial} ident={editZ?.id} aktion={aktuelleAktion?.art !== "82b" ? aktuelleAktion ?? undefined : undefined} /></> : null}
      </div>
    </details>
    <details className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">AfA-Tranchen</summary><div className="mt-3 grid gap-3">
      <Liste daten={t.data ?? []} pfad="/afa-tranchen" text={x => name(x.eigentuemer_id) + " · Einheit " + x.einheit_id + (schreibbar ? " · Basis " + x.basis + " €" : "")} edit={x => { setEditT(x); setVorschlag(null); }} fertig={ctx.fertig} schreibbar={schreibbar} />
      {schreibbar ? <>{vs.data?.map((x,i) => <Button key={i} onClick={() => { setVorschlag(x); setEditT(null); setLauf(n => n + 1); }}>Unbestätigten Vorschlag übernehmen: {name(x.eigentuemer_id)} / Einheit {x.einheit_id} / {x.basis} €</Button>)}
        <TrancheForm key={(editT?.id ?? "neu") + "-" + lauf} {...ctx} initial={tInitial} ident={editT?.id} /></> : null}
    </div></details>
    </> : null}
    {bereich === "pruefung" ? <details id="q5-erhaltung" open={aktuelleAktion?.art === "82b" ? true : undefined} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Erhaltungsaufwand verteilen (§ 82b)</summary><div className="mt-3 grid gap-3">
      <Liste daten={v.data ?? []} pfad="/erhaltungsverteilungen" text={x => "Ausgabenposition " + x.quell_id + " · " + x.erstes_jahr + " · " + x.jahre + " Jahre"} edit={setEditV} fertig={ctx.fertig} schreibbar={schreibbar} />
      {schreibbar ? <VerteilungForm quellen={qs.data ?? []} key={(editV?.id ?? "neu") + "-" + lauf + "-" + (aktuelleAktion?.lauf ?? 0)} {...ctx} initial={vInitial} ident={editV?.id} aktion={aktuelleAktion?.art === "82b" ? aktuelleAktion : undefined} /> : null}
    </div></details> : null}
  </div>;
}
