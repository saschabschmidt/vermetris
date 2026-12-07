import { useEffect, useRef, useState } from "react";
import { Q5Leiste, Q5Schritt } from "../components/Q5Jahresablauf";
import { SeitenReiter } from "../components/SeitenReiter";
import { fokusQ5, hinweisziel, offen, pruefaktion } from "../components/q5JahresablaufHelfer";
import type { Pruefaktion } from "../components/q5JahresablaufHelfer";
import { Q5Wechsel } from "../components/Q5Wechsel";
import { Q5Korrekturen } from "../components/Q5Korrekturen";
import { Q5Erweiterungen } from "../components/Q5Erweiterungen";
import { Q5Feldfreigaben } from "../components/Q5Feldfreigaben";
import type { QuellenAktion } from "../components/Q5Erweiterungen";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Auswahl, Betrag, Button, Eingabe, Feld, Hinweis, Laden, Panel, SeitenKopf } from "../design";
import { jahrEingabe, kreisEingabe, leerRegel, leerVerfahren, mitJahr, q5 } from "../api/q5";
import type { AfAStatus, AfAVorschlag, Aufstellung, Beteiligung, Jahr, JahrIn, Kosten, Kreis, KreisIn, Quote, Quelle, Regel, Rolle, Stammdaten, Verfahren, VerfahrenStatus, Vorschlag, Zeitraum } from "../api/q5";

const hinweis = "Keine Steuerberatung; Ergebnisse vor Abgabe steuerlich prüfen lassen.";
const statusText = { ungeklaert: "Ungeklärt", nicht_unterstuetzt: "Nicht unterstützt", unvollstaendig: "Unvollständig", vollstaendig_zur_pruefung: "Vollständig zur Prüfung" };
const rollen: Record<Rolle, string> = { alleineigentuemer: "Alleineigentümer", miteigentuemer: "Miteigentümer", erbe: "Erbe", gesellschafter: "Gesellschafter", sonstige: "Sonstige" };
const afaOptionen: Record<AfAStatus, string> = { ungeklaert: "Ungeklärt", gemeinsam: "Gemeinsamer Erwerb und lineare AfA bestätigt", keine: "Keine AfA bestätigt" };
const verfahrenOptionen: Record<VerfahrenStatus, string> = { ungeklaert: "Ungeklärt", feststellung: "Gesonderte und einheitliche Feststellung", entbehrlich_bestaetigt: "Feststellung entbehrlich (bestätigt)", einzel: "Einzelverfahren" };
const artText: Record<string, string> = { einnahmen: "Einnahmen", werbungskosten: "Werbungskosten", nicht_abziehbar: "Nicht abziehbar", afa: "AfA", sondereinnahmen: "Sondereinnahmen", sonderwerbungskosten: "Sonderwerbungskosten", afa_individuell: "AfA individuell", ergaenzung: "Ergänzung (Abzug)" };

function fehlertext(e: unknown): string { return e instanceof Error ? e.message : "Unbekannter Fehler."; }
function Fehler({ e }: { e: unknown }) { return e ? <Hinweis art="fehler">{fehlertext(e)}</Hinweis> : null; }
function Check({ label, wert, setzen }: { label: string; wert: boolean; setzen: (v: boolean) => void }) {
  return <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={wert} onChange={e => setzen(e.target.checked)} className="mt-1 accent-accent focus-visible:ring-2 focus-visible:ring-accent" />{label}</label>;
}
function Textfeld({ label, wert, setzen }: { label: string; wert: string | null; setzen: (v: string | null) => void }) {
  return <Feld label={label}><Eingabe value={wert ?? ""} onChange={e => setzen(e.target.value || null)} /></Feld>;
}
function Beleg({ wert, setzen, stamm }: { wert: number | null; setzen: (v: number | null) => void; stamm: Stammdaten }) {
  return <Feld label="Beleg"><Auswahl value={wert ?? ""} onChange={e => setzen(e.target.value ? Number(e.target.value) : null)}>
    <option value="">Kein Beleg gewählt</option>{stamm.belege.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}</Auswahl></Feld>;
}
function AfAAuswahl({ wert, setzen }: { wert: AfAStatus; setzen: (v: AfAStatus) => void }) {
  return <Feld label="AfA"><Auswahl value={wert} onChange={e => setzen(e.target.value as AfAStatus)}>{Object.entries(afaOptionen).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</Auswahl></Feld>;
}
function Daten({ wert, setzen }: { wert: Zeitraum; setzen: (v: Zeitraum) => void }) {
  return <div className="grid gap-2 sm:grid-cols-2">
    <Feld label="Gültig ab"><Eingabe type="date" required value={wert.gueltig_ab} onChange={e => setzen({ ...wert, gueltig_ab: e.target.value })} /></Feld>
    <Feld label="Gültig bis"><Eingabe type="date" min={wert.gueltig_ab} value={wert.gueltig_bis ?? ""} onChange={e => setzen({ ...wert, gueltig_bis: e.target.value || null })} /></Feld>
  </div>;
}
function Bruch({ wert, setzen, nullErlaubt = false }: { wert: { zaehler: number; nenner: number }; setzen: (v: { zaehler: number; nenner: number }) => void; nullErlaubt?: boolean }) {
  return <div className="grid grid-cols-2 gap-2">
    <Feld label="Zähler"><Eingabe type="number" required min={nullErlaubt ? 0 : 1} max={1000000000} value={wert.zaehler} onChange={e => setzen({ ...wert, zaehler: Number(e.target.value) })} /></Feld>
    <Feld label="Nenner"><Eingabe type="number" required min={1} max={1000000000} value={wert.nenner} onChange={e => setzen({ ...wert, nenner: Number(e.target.value) })} /></Feld>
  </div>;
}
function Person({ wert, setzen, stamm, auswertbar }: { wert: Beteiligung; setzen: (b: Beteiligung) => void; stamm: Stammdaten; auswertbar: boolean }) {
  return <div className="grid gap-2">
    <Feld label="Beteiligter"><Auswahl required value={wert.eigentuemer_id || ""} onChange={e => setzen({ ...wert, eigentuemer_id: Number(e.target.value) })}>
      <option value="">Person wählen</option>{stamm.eigentuemer.filter(p => !auswertbar || p.typ !== "gesellschaft" || p.id === wert.eigentuemer_id).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</Auswahl></Feld>
    <Feld label="Rolle"><Auswahl value={wert.rolle} onChange={e => setzen({ ...wert, rolle: e.target.value as Rolle })}>{Object.entries(rollen).map(([v,t]) => <option key={v} value={v}>{t}</option>)}</Auswahl></Feld>
    <Bruch wert={wert} setzen={f => setzen({ ...wert, ...f })} />
    <Daten wert={wert} setzen={z => setzen({ ...wert, ...z })} />
    <Check label="Beschränkt steuerpflichtig" wert={wert.beschraenkt_steuerpflichtig} setzen={v => setzen({ ...wert, beschraenkt_steuerpflichtig: v })} />
  </div>;
}
function neuerKreis(jahr: number): KreisIn {
  return { name: "", rechtsform: "unbekannt", rechtsform_freitext: null, auswertbar: false, notiz: null, dokument_id: null,
    gueltig_ab: jahr + "-01-01", gueltig_bis: null, niessbrauch_ab: null, niessbrauch_bis: null, niessbrauch_notiz: null, einheiten: [], beteiligte: [] };
}

function KreisForm({ stamm, initial, id, fertig, abbrechen }: { stamm: Stammdaten; initial: KreisIn; id?: number; fertig: (k: Kreis) => void; abbrechen: () => void }) {
  const [p, setP] = useState(initial);
  const mutation = useMutation({ mutationFn: () => q5<Kreis>(id ? "/kreise/" + id : "/kreise", id ? "PUT" : "POST", p), onSuccess: fertig });
  const unterstuetzt = stamm.rechtsformen.some(f => f.wert === p.rechtsform && f.unterstuetzt);
  const zeitraum = { gueltig_ab: p.gueltig_ab, gueltig_bis: p.gueltig_bis };
  return <Panel titel={id ? "Zurechnungskreis bearbeiten" : "Zurechnungskreis anlegen"}>
    <form className="grid gap-3 p-4" onSubmit={e => { e.preventDefault(); mutation.mutate(); }}>
      <fieldset disabled={mutation.isPending} className="grid gap-3">
        {id ? <Hinweis>Änderungen setzen Jahresbestätigungen und die Bestätigung abhängiger Regeln und Kostenschlüssel zurück.</Hinweis> : null}
        <Feld label="Name des Kreises"><Eingabe required value={p.name} onChange={e => setP({ ...p, name: e.target.value })} /></Feld>
        <Feld label="Rechtsform"><Auswahl value={p.rechtsform} onChange={e => {
          const form = e.target.value;
          setP({ ...p, rechtsform: form, auswertbar: false, rechtsform_freitext: null,
            einheiten: p.einheiten.map(u => ({ ...u, afa_status: "ungeklaert" })) });
        }}>{stamm.rechtsformen.map(f => <option key={f.wert} value={f.wert}>{f.name}</option>)}</Auswahl></Feld>
        {["unbekannt","sonstige"].includes(p.rechtsform) ? <Textfeld label="Beschreibung der Rechtsform" wert={p.rechtsform_freitext} setzen={v => setP({ ...p, rechtsform_freitext: v })} /> : null}
        {unterstuetzt ? <Check label="Vermögensverwaltende Vermietung und steuerliche Auswertbarkeit bestätigt" wert={p.auswertbar} setzen={v => setP({ ...p, auswertbar: v, einheiten: p.einheiten.map(u => ({ ...u, afa_status: "ungeklaert" })) })} /> : <Hinweis art="warnung">Für diese Rechtsform wird keine steuerliche Auswertung angeboten.</Hinweis>}
        {p.auswertbar && p.beteiligte.some(b => stamm.eigentuemer.find(x => x.id === b.eigentuemer_id)?.typ === "gesellschaft") ? <Hinweis art="warnung">Gesellschaften als Beteiligte werden nicht automatisch aufgelöst. Bitte die Zuordnung ausdrücklich korrigieren, bevor der Kreis gespeichert wird.</Hinweis> : null}
        <Daten wert={zeitraum} setzen={z => setP({ ...p, ...z, einheiten: p.einheiten.map(u => ({ ...u, ...z, afa_status: "ungeklaert" })), beteiligte: p.beteiligte.map(b => ({ ...b, ...z })) })} />
        <p className="text-xs text-muted">Änderungen am Kreiszeitraum setzen die Zeiträume der Einheiten und Beteiligten auf denselben Zeitraum.</p>
        <details className="rounded border border-line p-3"><summary className="cursor-pointer">Weitere Angaben und Nießbrauch</summary><div className="mt-3 grid gap-3">
          <Textfeld label="Notiz" wert={p.notiz} setzen={v => setP({ ...p, notiz: v })} />
          <Beleg wert={p.dokument_id} setzen={v => setP({ ...p, dokument_id: v })} stamm={stamm} />
          <Check label="Nießbrauch vorhanden" wert={p.niessbrauch_ab !== null} setzen={v => setP({ ...p, niessbrauch_ab: v ? p.gueltig_ab : null, niessbrauch_bis: null, niessbrauch_notiz: null })} />
          {p.niessbrauch_ab !== null ? <><Daten wert={{ gueltig_ab: p.niessbrauch_ab, gueltig_bis: p.niessbrauch_bis }} setzen={z => setP({ ...p, niessbrauch_ab: z.gueltig_ab, niessbrauch_bis: z.gueltig_bis })} />
            <Textfeld label="Nießbrauch – Beschreibung" wert={p.niessbrauch_notiz} setzen={v => setP({ ...p, niessbrauch_notiz: v })} /></> : null}
        </div></details>
        <h3 className="font-semibold">Einheiten</h3>
        {p.einheiten.map((u, i) => <fieldset key={i} className="grid gap-2 rounded border border-line p-3">
          <Feld label="Einheit"><Auswahl required value={u.einheit_id || ""} onChange={e => setP({ ...p, einheiten: p.einheiten.map((x,j) => j === i ? { ...x, einheit_id: Number(e.target.value), afa_status: "ungeklaert" } : x) })}>
            <option value="">Einheit wählen</option>{stamm.einheiten.map(e => <option key={e.id} value={e.id}>{stamm.objekte.find(o => o.id === e.immobilie_id)?.name} · {e.name}</option>)}</Auswahl></Feld>
          <Daten wert={u} setzen={z => setP({ ...p, einheiten: p.einheiten.map((x,j) => j === i ? { ...x, ...z, afa_status: "ungeklaert" } : x) })} />
          <Check label="Selbstgenutzt / nicht vermietet" wert={u.selbstgenutzt} setzen={v => setP({ ...p, einheiten: p.einheiten.map((x,j) => j === i ? { ...x, selbstgenutzt: v, afa_status: "ungeklaert" } : x) })} />
          {unterstuetzt && !u.selbstgenutzt ? <AfAAuswahl wert={u.afa_status} setzen={v => setP({ ...p, einheiten: p.einheiten.map((x,j) => j === i ? { ...x, afa_status: v } : x) })} /> : null}
          <Button variante="leise" onClick={() => setP({ ...p, einheiten: p.einheiten.filter((_,j) => j !== i) })}>Einheit entfernen</Button>
        </fieldset>)}
        <Button onClick={() => setP({ ...p, einheiten: [...p.einheiten, { ...zeitraum, einheit_id: 0, selbstgenutzt: false, afa_status: "ungeklaert" }] })}>Einheit hinzufügen</Button>
        <h3 className="font-semibold">Beteiligte</h3>
        {p.beteiligte.map((b,i) => <fieldset className="grid gap-2 rounded border border-line p-3" key={i}>
          <Person wert={b} stamm={stamm} auswertbar={p.auswertbar} setzen={v => setP({ ...p, beteiligte: p.beteiligte.map((x,j) => j === i ? v : x), einheiten: p.einheiten.map(u => ({ ...u, afa_status: "ungeklaert" })) })} />
          <Button variante="leise" onClick={() => setP({ ...p, beteiligte: p.beteiligte.filter((_,j) => j !== i), einheiten: p.einheiten.map(u => ({ ...u, afa_status: "ungeklaert" })) })}>Beteiligten entfernen</Button>
        </fieldset>)}
        <Button onClick={() => setP({ ...p, beteiligte: [...p.beteiligte, { ...zeitraum, eigentuemer_id: 0, rolle: p.rechtsform === "alleineigentum" ? "alleineigentuemer" : "miteigentuemer", zaehler: 1, nenner: 1, beschraenkt_steuerpflichtig: false }], einheiten: p.einheiten.map(u => ({ ...u, afa_status: "ungeklaert" })) })}>Beteiligten hinzufügen</Button>
        <Fehler e={mutation.error} />
        <div className="flex gap-2"><Button type="submit" variante="primaer">Kreis speichern</Button><Button onClick={abbrechen}>Abbrechen</Button></div>
      </fieldset>
    </form>
  </Panel>;
}

function VerfahrenForm({ v, setzen, kg }: { v: Verfahren; setzen: (v: Verfahren) => void; kg: boolean }) {
  return <div className="grid gap-2">
    <Feld label="Verfahren"><Auswahl value={v.status} onChange={e => setzen({ ...leerVerfahren(e.target.value as VerfahrenStatus), kg_verlustbeschraenkung_nicht_relevant: v.kg_verlustbeschraenkung_nicht_relevant })}>
      {Object.entries(verfahrenOptionen).map(([w,t]) => <option key={w} value={w}>{t}</option>)}</Auswahl></Feld>
    {v.status === "feststellung" ? <Textfeld label="Feststellungsaktenzeichen (optional)" wert={v.aktenzeichen} setzen={w => setzen({ ...v, aktenzeichen: w })} /> : null}
    {v.status !== "ungeklaert" ? <Textfeld label="Begründung des Verfahrens" wert={v.begruendung} setzen={w => setzen({ ...v, begruendung: w })} /> : null}
    {kg ? <Check label="§§ 15a/15b EStG nicht relevant (bestätigt)" wert={v.kg_verlustbeschraenkung_nicht_relevant} setzen={w => setzen({ ...v, kg_verlustbeschraenkung_nicht_relevant: w })} /> : null}
  </div>;
}
function Schnellweg({ v, jahr, stamm, fertig }: { v: Vorschlag; jahr: number; stamm: Stammdaten; fertig: (a: Aufstellung) => void }) {
  const [verfahren, setVerfahren] = useState(leerVerfahren(v.beteiligte.length === 1 ? "einzel" : "ungeklaert"));
  const [afa, setAfa] = useState<AfAStatus>(v.afa_status_vorschlag ?? "ungeklaert");
  const mutation = useMutation({ mutationFn: () => q5<Aufstellung>(mitJahr("/vorschlaege/" + v.immobilie_id + "/bestaetigen", jahr), "POST",
    { verfahren, afa_status: afa, jahr_bestaetigen: true }), onSuccess: fertig });
  return <div className="grid gap-2 rounded border border-line p-3">
    <h3 className="font-semibold">{v.name}</h3>
    <p className="text-sm">{stamm.rechtsformen.find(f => f.wert === v.rechtsform)?.name} · {v.einheiten.length} Einheiten</p>
    <p className="text-sm">{v.beteiligte.map(b => (stamm.eigentuemer.find(p => p.id === b.eigentuemer_id)?.name ?? "Unbekannt") + " " + b.zaehler + "/" + b.nenner).join(", ")}</p>
    {v.hinweise.map(h => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
    {v.bestaetigbar ? <fieldset disabled={mutation.isPending} className="grid gap-2">
      <VerfahrenForm v={verfahren} setzen={setVerfahren} kg={false} />
      <AfAAuswahl wert={afa} setzen={setAfa} />
      <p className="text-xs text-muted">Nur bestätigen, wenn alle Einheiten vermietet sind, die Angaben vollständig sind, die Kosten gemeinsam getragen wurden und keine Sonderfälle vorliegen. Andernfalls manuell anlegen.</p>
      <Button variante="primaer" onClick={() => mutation.mutate()}>Vorschlag und Jahresdaten bestätigen</Button>
      <Fehler e={mutation.error} />
    </fieldset> : null}
  </div>;
}

function JahresForm({ k, jahr, initial, stamm, fertig }: { k: Kreis; jahr: number; initial: JahrIn; stamm: Stammdaten; fertig: () => void }) {
  const [p, setP] = useState(initial);
  const mutation = useMutation({ mutationFn: () => q5<Aufstellung>(mitJahr("/kreise/" + k.id + "/jahr", jahr), "PUT", p), onSuccess: fertig });
  const personen = [...new Set(k.beteiligte.filter(b => b.gueltig_ab <= jahr + "-12-31" && (!b.gueltig_bis || b.gueltig_bis >= jahr + "-01-01")).map(b => b.eigentuemer_id))];
  const objektIds = [...new Set(k.einheiten.filter(u => u.gueltig_ab <= jahr + "-12-31" && (!u.gueltig_bis || u.gueltig_bis >= jahr + "-01-01")).map(u => stamm.einheiten.find(e => e.id === u.einheit_id)?.immobilie_id).filter((x): x is number => x !== undefined))];
  const regelAendern = (r: Regel) => setP({ ...p, regel: { ...r, bestaetigt: false } });
  const kostenAendern = (i: number, s: Kosten) => setP({ ...p, kostenschluessel: p.kostenschluessel.map((x,j) => j === i ? s : x) });
  return <Panel titel={"Verfahren und Verteilung " + jahr}>
    <form className="grid gap-4 p-4" onSubmit={e => { e.preventDefault(); mutation.mutate(); }}>
      <fieldset disabled={mutation.isPending} className="grid gap-3">
        <VerfahrenForm v={p.verfahren} setzen={v => setP({ ...p, verfahren: v })} kg={k.rechtsform === "vv_kg"} />
        <Feld label="Verteilregel"><Auswahl value={p.regel.art} onChange={e => regelAendern(e.target.value !== "beteiligungsquote" ? { ...leerRegel(), art: e.target.value as Regel["art"], quoten: personen.map(id => {
          const b = k.beteiligte.find(x => x.eigentuemer_id === id)!; return { eigentuemer_id: id, zaehler: b.zaehler, nenner: b.nenner };
        }) } : leerRegel())}><option value="beteiligungsquote">Beteiligungsquote</option><option value="vereinbart">Abweichend vereinbart</option>{["vv_gbr","vv_egbr","vv_ohg","vv_kg"].includes(k.rechtsform) ? <option value="jahrespool">Jahrespool (auch ausscheidende Beteiligte)</option> : null}</Auswahl></Feld>
        {p.regel.art !== "beteiligungsquote" ? <div className="grid gap-2 rounded border border-line p-3">
          <Feld label="Vereinbart am"><Eingabe type="date" value={p.regel.vereinbart_am ?? ""} onChange={e => regelAendern({ ...p.regel, vereinbart_am: e.target.value || null })} /></Feld>
          <Beleg wert={p.regel.dokument_id} setzen={v => regelAendern({ ...p.regel, dokument_id: v })} stamm={stamm} />
          <Textfeld label="Begründung der abweichenden Verteilung" wert={p.regel.begruendung} setzen={v => regelAendern({ ...p.regel, begruendung: v })} />
          {p.regel.quoten.map((q,i) => <div key={q.eigentuemer_id} className="grid gap-1 border-t border-line-soft pt-2">
            <p className="text-sm font-semibold">{stamm.eigentuemer.find(x => x.id === q.eigentuemer_id)?.name}</p>
            <Bruch wert={q} nullErlaubt={p.regel.art === "jahrespool"} setzen={v => regelAendern({ ...p.regel, quoten: p.regel.quoten.map((x,j): Quote => j === i ? { ...x, ...v } : x) })} />
          </div>)}
        </div> : null}
        <Check label="Verteilregel fachlich geprüft und bestätigt" wert={p.regel.bestaetigt} setzen={v => setP({ ...p, regel: { ...p.regel, bestaetigt: v } })} />
        <h3 className="font-semibold">Objektkostenschlüssel</h3>
        <p className="text-sm text-muted">Kosten ohne Einheitsbezug werden nur mit bestätigtem Schlüssel aufgeteilt.</p>
        {p.kostenschluessel.map((s,i) => <fieldset key={s.immobilie_id} className="grid gap-2 rounded border border-line p-3">
          <p className="font-semibold">{stamm.objekte.find(o => o.id === s.immobilie_id)?.name}</p>
          <Feld label="Grundlage"><Auswahl value={s.grundlage} onChange={e => { const g = e.target.value as Kosten["grundlage"]; kostenAendern(i, { ...s, grundlage: g, zaehler: g === "manuell" ? 1 : null, nenner: g === "manuell" ? 1 : null, bestaetigt: false, begruendung: null }); }}>
            <option value="flaeche">Fläche</option><option value="mea">Miteigentumsanteile</option><option value="manuell">Manuell</option></Auswahl></Feld>
          {s.grundlage === "manuell" ? <div className="grid grid-cols-2 gap-2">
            <Feld label="Kosten-Zähler"><Eingabe type="number" min={0} value={s.zaehler ?? 0} onChange={e => kostenAendern(i, { ...s, zaehler: Number(e.target.value), bestaetigt: false })} /></Feld>
            <Feld label="Kosten-Nenner"><Eingabe type="number" min={1} value={s.nenner ?? 1} onChange={e => kostenAendern(i, { ...s, nenner: Number(e.target.value), bestaetigt: false })} /></Feld>
          </div> : null}
          <Textfeld label="Begründung des Schlüssels" wert={s.begruendung} setzen={v => kostenAendern(i, { ...s, begruendung: v, bestaetigt: false })} />
          <Check label="Grundlage bestätigt" wert={s.bestaetigt} setzen={v => kostenAendern(i, { ...s, bestaetigt: v })} />
          <Button variante="leise" onClick={() => setP({ ...p, kostenschluessel: p.kostenschluessel.filter((_,j) => j !== i) })}>Schlüssel entfernen</Button>
        </fieldset>)}
        {objektIds.filter(id => !p.kostenschluessel.some(s => s.immobilie_id === id)).map(id => <Button key={id} onClick={() => setP({ ...p, kostenschluessel: [...p.kostenschluessel, { immobilie_id: id, grundlage: "manuell", zaehler: 1, nenner: 1, bestaetigt: false, begruendung: null }] })}>Kostenschlüssel für {stamm.objekte.find(o => o.id === id)?.name} hinzufügen</Button>)}
        <Fehler e={mutation.error} />
        <Button type="submit" variante="primaer">Jahresregeln speichern</Button>
      </fieldset>
    </form>
  </Panel>;
}

function Auswertung({ a, k, stamm, fertig, afas }: { a: Aufstellung; k: Kreis; stamm: Stammdaten; fertig: (ziel?: string) => void; afas: AfAVorschlag[] }) {
  const [aktion, setAktion] = useState<QuellenAktion | null>(null);
  const [pruefziel, setPruefziel] = useState<Pruefaktion | null>(null);
  const [fokus, setFokus] = useState<{ id: string; lauf: number } | null>(null);
  useEffect(() => { if (fokus) fokusQ5(fokus.id); }, [fokus]);
  const geheZu = (p: Pruefaktion) => {
    setAktion(null);
    setPruefziel(p);
    setFokus(v => ({ id: p.ziel, lauf: (v?.lauf ?? 0) + 1 }));
  };
  const sonderAktion = (p: QuellenAktion) => {
    setPruefziel(null);
    setAktion(p);
    setFokus(v => ({ id: p.art === "82b" ? "q5-erhaltung" : "q5-sonderposten", lauf: (v?.lauf ?? 0) + 1 }));
  };
  const schreibbar = a.status !== "nicht_unterstuetzt" && k.auswertbar && k.gueltig_ab <= a.jahr + "-12-31" && (!k.gueltig_bis || k.gueltig_bis >= a.jahr + "-01-01");
  const quellen = useQuery({ queryKey: ["q5","quellen",k.id,a.jahr], queryFn: () => q5<Quelle[]>("/quellen?kreis_id=" + k.id + "&jahr=" + a.jahr), enabled: schreibbar });
  const mutation = useMutation({ mutationFn: () => q5<Aufstellung>(mitJahr("/kreise/" + a.kreis_id + "/bestaetigen", a.jahr), "POST", { version: a.version }), onSuccess: () => fertig("q5-schritt-7") });
  return <div className="grid gap-5">
    <Q5Schritt nr={3}>
      <Hinweis art={a.status === "vollstaendig_zur_pruefung" ? "info" : "warnung"} titel={statusText[a.status]}>{hinweis}</Hinweis>
      {a.hinweise.filter(h => h !== hinweis).map(h => {
        const ziel = schreibbar ? hinweisziel(h) : undefined;
        return <Hinweis key={h}>{h}{ziel && (ziel.ziel !== "q5-abschnitt" || a.abschnittspruefung?.posten.length) ? <div className="mt-2"><Button groesse="klein" onClick={() => geheZu({ ...ziel, grund: h })}>{ziel.text}</Button></div> : null}</Hinweis>;
      })}
      <Fehler e={quellen.error} />
      {a.pruefliste.length ? <details open={a.status !== "vollstaendig_zur_pruefung"} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Beleg-Prüfliste (keine fertige Steuererklärung)</summary>
        <div className="overflow-x-auto"><table className="w-full text-sm" aria-label="Beleg-Prüfliste"><thead><tr><th className="text-left">Quelle</th><th className="text-left">Art</th><th className="text-right">Betrag</th><th className="text-left">Zuordnungen</th><th className="text-left">Grund / nächste Handlung</th></tr></thead>
          <tbody>{a.pruefliste.map((p,i) => <tr key={i} className="border-t border-line-soft"><td className="p-2">{p.datum} · {p.quelle} {p.quelle_id}{p.restwert !== undefined ? <div>Restwert: <Betrag wert={Number(p.restwert)} waehrung /></div> : null}</td><td>{artText[p.art]}{p.objektweiter_rest ? " · objektweiter Rest" : ""}</td><td className="text-right"><Betrag wert={Number(p.betrag)} waehrung /></td><td className="p-2">{p.zuordnungen.map(z => <div key={z.eigentuemer_id ?? "rest"}>{z.eigentuemer_id === null ? "Unbestimmt" : stamm.eigentuemer.find(x => x.id === z.eigentuemer_id)?.name}: <Betrag wert={Number(z.betrag)} waehrung /></div>)}</td><td className="p-2">{offen(p) ? (() => {
            const handlung = pruefaktion(p, a, quellen.data ?? []);
            const ziel = schreibbar ? handlung : { ...handlung, ziel: "q5-schritt-1", text: "Kreis prüfen" };
            return <div className="grid gap-2"><p className="text-sm">{handlung.grund}</p><Button groesse="klein" variante="primaer" onClick={() => geheZu(ziel)}>{ziel.text}</Button></div>;
          })() : <><span className="text-muted text-xs">Zugeordnet</span>{schreibbar && !p.objektweiter_rest ? <>{a.verfahren !== "einzel" && (p.quelle === "ausgabe_position" || p.originalquelle === "ausgabe_position" || p.zahlung_id) ? <Button groesse="klein" onClick={() => sonderAktion({ art: p.quelle === "ausgabe_position" || p.originalquelle === "ausgabe_position" ? "ausgabe" : "zahlung", id: p.quelle === "ausgabe_position" ? p.quelle_id : p.originalquelle === "ausgabe_position" ? p.original_id! : p.zahlung_id!, lauf: (aktion?.lauf ?? 0) + 1 })}>Teilbetrag einer Person zuordnen</Button> : null}{p.quelle === "ausgabe_position" && p.kategorie === "instandhaltung" ? <Button groesse="klein" onClick={() => sonderAktion({ art: "82b", id: p.quelle_id, lauf: (aktion?.lauf ?? 0) + 1 })}>Nach § 82b verteilen</Button> : null}</> : null}</>}</td></tr>)}</tbody>
        </table></div></details> : null}
      {!a.pruefliste.length ? <p className="text-sm text-muted">Keine Einzelposten vorhanden. Die Hinweise des Kreisjahres bleiben maßgeblich.</p> : null}
      {schreibbar ? <Q5Wechsel k={k} a={a} stamm={stamm} fertig={() => fertig("q5-schritt-3")} bereich="pruefung" ziel={pruefziel?.ziel} /> : null}
      {schreibbar ? <Q5Korrekturen key={(pruefziel?.ziel ?? "") + "-" + (fokus?.lauf ?? 0)} k={k} jahr={a.jahr} stamm={stamm} fertig={() => fertig("q5-schritt-3")} bereich="pruefung" aktion={pruefziel} /> : null}
      <Q5Erweiterungen key={"pruefung-" + (aktion?.lauf ?? 0)} k={k} jahr={a.jahr} stamm={stamm} fertig={() => { setAktion(null); fertig("q5-schritt-3"); }} aktion={aktion?.art === "82b" ? aktion : null} schreibbar={schreibbar} bereich="pruefung" />
      {schreibbar ? <Q5Wechsel k={k} a={a} stamm={stamm} fertig={() => fertig("q5-schritt-3")} bereich="erhaltung" ziel={pruefziel?.ziel} /> : null}
    </Q5Schritt>
    <Q5Schritt nr={4}>
      <Q5Erweiterungen key={"afa-" + (aktion?.lauf ?? 0)} k={k} jahr={a.jahr} stamm={stamm} fertig={() => { setAktion(null); fertig("q5-schritt-4"); }} aktion={aktion?.art !== "82b" ? aktion : null} schreibbar={schreibbar} bereich="afa" />
      {schreibbar ? <Q5Wechsel k={k} a={a} stamm={stamm} fertig={() => fertig("q5-schritt-4")} bereich="afa" /> : null}
      {schreibbar && afas.length ? <details className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">AfA-Satz-Vorschläge</summary><div className="grid gap-2 mt-3">{afas.map(v => <AfAVorschlagForm key={v.erwerb_id} a={v} fertig={() => fertig("q5-schritt-4")} />)}</div></details> : null}
    </Q5Schritt>
    <Q5Schritt nr={5}>
      {a.abweichungen?.length ? <div className="overflow-x-auto"><table className="w-full text-sm" aria-label="Abweichungen zum bestätigten Abschluss"><thead><tr>{["Quelle", "Person", "Art", "Bestätigt", "Aktuell", "Differenz"].map(h => <th key={h} className="p-2 text-left">{h}</th>)}</tr></thead><tbody>{a.abweichungen.map((x,i) => <tr key={i} className="border-t border-line"><td className="p-2">{x.quelle} {x.quelle_id}</td><td>{x.eigentuemer_id === null ? "Unbestimmt" : stamm.eigentuemer.find(p => p.id === x.eigentuemer_id)?.name ?? x.eigentuemer_id}</td><td>{artText[x.art] ?? x.art}</td>{[x.bestaetigt,x.aktuell,x.differenz].map((v,j) => <td key={j} className="p-2 text-right"><Betrag wert={Number(v)} waehrung /></td>)}</tr>)}</tbody></table></div> : null}
      {!a.abweichungen?.length ? <p className="text-sm text-muted">Keine ausgewiesenen Abweichungen zum letzten Abschluss.</p> : null}
      {schreibbar ? <Q5Korrekturen k={k} jahr={a.jahr} stamm={stamm} fertig={() => fertig("q5-schritt-5")} bereich="historie" /> : null}
    </Q5Schritt>
    <Q5Schritt nr={6}>
      {!a.bestaetigbar ? <Hinweis art="warnung">Jahresbestätigung noch nicht möglich. Bitte die Hinweise und offenen Posten klären.</Hinweis> : null}
      {a.bestaetigbar && a.version ? <><p className="text-sm text-muted">Bestätige nur, wenn sämtliche Einnahmen, Kosten und AfA sowie die fachlichen Voraussetzungen geprüft wurden und alle erforderlichen Sonderzuordnungen und AfA-Tranchen erfasst sind.</p><Button variante="primaer" disabled={mutation.isPending} onClick={() => mutation.mutate()}>{a.status === "vollstaendig_zur_pruefung" ? "Jahresabschluss erneut bestätigen" : "Jahresvollständigkeit bestätigen"}</Button></> : null}
      <Fehler e={mutation.error} />
    </Q5Schritt>
    <Q5Schritt nr={7}>
      {a.jahrespool ? <Hinweis>Jahrespool: Beträge je Einzelposten dienen nur der rechnerischen Darstellung. Das Ergebnis folgt dem Jahresschlüssel.{a.beteiligte.filter(p => p.pool_rundung && p.pool_rundung !== "0.00").map(p => <div key={p.eigentuemer_id}>{p.name}: Rundungsdifferenz <Betrag wert={Number(p.pool_rundung)} waehrung /></div>)}</Hinweis> : null}
      {a.gemeinsam && a.ergebnis !== null ? <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm" aria-label="Steuerliche Zuordnung je Beteiligtem">
          <thead><tr>{["Beteiligter / Kreis", "Einnahmen", "Werbungskosten", "Gemeinsame AfA", "Sondereinnahmen", "Sonderwerbungskosten", "AfA individuell", "Ergänzung (Abzug)", "Nicht abziehbar", "Ergebnis", "Orientierung"].map(h => <th key={h} className="p-2 text-left text-muted">{h}</th>)}</tr></thead>
          <tbody>{[{ ...a.gemeinsam, eigentuemer_id: 0, name: "Gemeinschaft gesamt", orientierung: a.verfahren === "feststellung" ? "FE-V / FE-V-Objekt" : "Anlage V" }, ...a.beteiligte].map(x => <tr key={x.eigentuemer_id} className="border-t border-line-soft">
            <td className="p-2">{x.name}</td>{([x.einnahmen,x.werbungskosten,x.afa,x.sondereinnahmen,x.sonderwerbungskosten,x.afa_individuell,x.ergaenzung,x.nicht_abziehbar,x.ergebnis]).map((n,i) => <td key={i} className="p-2 text-right"><Betrag wert={Number(n)} waehrung /></td>)}<td className="p-2">{x.orientierung}</td>
          </tr>)}</tbody>
        </table>
      </div> : null}
      {["vollstaendig_zur_pruefung", "unvollstaendig"].includes(a.status) ? <div className="flex flex-wrap gap-3 text-sm">
        <a className="text-accent-text underline" href={"/api/steuer/q5/aufstellung/csv?kreis_id=" + k.id + "&jahr=" + a.jahr}>{a.status === "unvollstaendig" ? "Prüfliste exportieren (CSV)" : "CSV exportieren"}</a>
        <a className="text-accent-text underline" href={"/api/steuer/q5/aufstellung/pdf?kreis_id=" + k.id + "&jahr=" + a.jahr} target="_blank" rel="noreferrer">{a.status === "unvollstaendig" ? "Prüfliste exportieren (PDF)" : "PDF exportieren"}</a>
      </div> : null}
      {a.ergebnis === null ? <p className="text-sm text-muted">Kein fertiges steuerliches Ergebnis. Ein verfügbarer Export enthält nur die Prüfliste.</p> : null}
      <Q5Feldfreigaben kreis={k} a={a} stamm={stamm} neuLaden={() => fertig("q5-schritt-7")} />
      <p className="text-sm text-muted">{hinweis}</p>
    </Q5Schritt>
  </div>;
}

function AfAVorschlagForm({ a, fertig }: { a: AfAVorschlag; fertig: () => void }) {
  const [wohnen, setWohnen] = useState(a.wohngebaeude);
  const satz = a.baujahr < 1925 ? "2.5" : a.baujahr > 2022 && wohnen ? "3" : "2";
  const mutation = useMutation({ mutationFn: () => q5<unknown>("/afa-vorschlaege/" + a.erwerb_id + "/bestaetigen", "POST", { wohngebaeude: wohnen, satz }), onSuccess: fertig });
  return <fieldset className="grid gap-2 rounded border border-line p-3" disabled={mutation.isPending}>
    <p>{a.name} · Fertigstellung/Baujahr {a.baujahr}</p>
    <Check label="Wohngebäude (bestätigt)" wert={wohnen} setzen={setWohnen} />
    <p>Vorschlag: {satz.replace(".", ",")} % linear. Baujahr/Fertigstellung und AfA-Berechtigung prüfen.</p>
    <Button onClick={() => mutation.mutate()}>AfA-Satz am Erwerb ausdrücklich bestätigen</Button>
    <Fehler e={mutation.error} />
  </fieldset>;
}

export default function SteuerBeteiligte() {
  const qc = useQueryClient();
  const fokusNachLaden = useRef<string | null>(null);
  const [jahr, setJahr] = useState(new Date().getFullYear() - 1);
  const [auswahl, setAuswahl] = useState<number | null>(null);
  const [editieren, setEditieren] = useState(false);
  const st = useQuery({ queryKey: ["q5","stamm"], queryFn: () => q5<Stammdaten>("/stammdaten") });
  const ks = useQuery({ queryKey: ["q5","kreise",jahr], queryFn: () => q5<Kreis[]>(mitJahr("/kreise",jahr)) });
  const vs = useQuery({ queryKey: ["q5","vorschlaege",jahr], queryFn: () => q5<Vorschlag[]>(mitJahr("/vorschlaege",jahr)) });
  const afas = useQuery({ queryKey: ["q5","afa"], queryFn: () => q5<AfAVorschlag[]>("/afa-vorschlaege") });
  const k = ks.data?.find(x => x.id === auswahl);
  const niessbrauch = k?.niessbrauch_ab && k.niessbrauch_ab <= jahr + "-12-31" && (!k.niessbrauch_bis || k.niessbrauch_bis >= jahr + "-01-01");
  const erlaubt = !!k && !!st.data?.rechtsformen.find(f => f.wert === k.rechtsform)?.unterstuetzt && !niessbrauch;
  const js = useQuery({ queryKey: ["q5","jahr",k?.id,jahr], queryFn: () => q5<Jahr>(mitJahr("/kreise/" + k!.id + "/jahr",jahr)), enabled: erlaubt && !editieren, refetchOnWindowFocus: false });
  const a = useQuery({ queryKey: ["q5","aufstellung",k?.id,jahr], queryFn: () => q5<Aufstellung>("/aufstellung?kreis_id=" + k!.id + "&jahr=" + jahr), enabled: !!k && !editieren });
  const neu = (ziel?: string) => { fokusNachLaden.current = ziel ?? null; for (const key of ["q5","steuer","eigentuemer-auswertung","erwerbe"]) void qc.invalidateQueries({ queryKey: [key] }); };
  const stamm = st.data;
  useEffect(() => {
    if (fokusNachLaden.current && !ks.isFetching && !js.isFetching && !a.isFetching && !editieren) {
      const ziel = fokusNachLaden.current;
      fokusNachLaden.current = null;
      fokusQ5(ziel);
    }
  }, [ks.isFetching, js.isFetching, a.isFetching, editieren, a.dataUpdatedAt]);
  const empfohlen = !k || editieren || !erlaubt || !k.auswertbar || a.data?.status === "nicht_unterstuetzt" ? 1 : !js.data?.regel?.bestaetigt || !js.data.verfahren || js.data.verfahren.status === "ungeklaert" ? 2 : a.data?.status === "vollstaendig_zur_pruefung" ? 7 : a.data?.bestaetigbar ? (a.data.abweichungen.length ? 5 : 6) : 3;
  return <>
    <SeitenKopf titel="Steuer je Beteiligtem" unter="Geführter Jahresablauf" />
    <SeitenReiter label="Steuer" reiter={[{ pfad: "/steuer", titel: "Steuer" }, { pfad: "/steuer/beteiligte", titel: "Steuer je Beteiligtem" }]} />
    <Hinweis>{hinweis} Wechsel, Jahrespool, AfA-Abgang und § 82b-Restabzug nur nach ausdrücklicher fachlicher Bestätigung.</Hinweis>
    <Q5Leiste a={k && !editieren && !a.isFetching && !ks.isFetching ? a.data : undefined} empfohlen={empfohlen} kreisGewaehlt={!!k && !editieren} />
    <Q5Schritt nr={1}>
    <div className="flex flex-wrap items-end gap-3">
      <Feld label="Steuerjahr"><Eingabe type="number" min={1900} max={2200} value={jahr} onChange={e => { const n = Number(e.target.value); if (n >= 1900 && n <= 2200) { fokusNachLaden.current = null; setJahr(n); setAuswahl(null); setEditieren(false); } }} /></Feld>
      <Feld label="Zurechnungskreis"><Auswahl value={auswahl ?? ""} onChange={e => { fokusNachLaden.current = null; setAuswahl(e.target.value ? Number(e.target.value) : null); setEditieren(false); }}><option value="">Kreis wählen</option>{ks.data?.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Auswahl></Feld>
      <Button onClick={() => { setAuswahl(null); setEditieren(true); }}>Neuen Kreis anlegen</Button>
    </div>
    <Fehler e={st.error || ks.error || vs.error || afas.error || js.error || a.error} />
    {!stamm || ks.isPending || vs.isPending ? <Laden /> : <>
      {!editieren && vs.data?.length ? <details open={!k} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Schnellweg – Vorschläge aus Eigentumsanteilen</summary><div className="grid gap-3 mt-3">{vs.data.map(v => <Schnellweg key={jahr + "-" + v.immobilie_id} v={v} stamm={stamm} jahr={jahr} fertig={x => { setAuswahl(x.kreis_id); neu("q5-schritt-7"); }} />)}</div></details> : null}
      {editieren ? <KreisForm key={jahr + "-" + (k?.id ?? "neu")} stamm={stamm} initial={k ? kreisEingabe(k) : neuerKreis(jahr)} id={k?.id} abbrechen={() => setEditieren(false)} fertig={x => { setAuswahl(x.id); setEditieren(false); neu("q5-schritt-2"); }} /> : null}
      {k && !editieren ? <Panel titel={k.name}><div className="flex flex-wrap items-center justify-between gap-3 p-4"><span>{stamm.rechtsformen.find(f => f.wert === k.rechtsform)?.name} · {k.einheiten.length} Einheiten · {k.beteiligte.length} Beteiligte</span><Button onClick={() => setEditieren(true)}>Kreis bearbeiten</Button></div></Panel> : null}
    </>}
    </Q5Schritt>
    {k && !editieren && stamm ? <>
      <Q5Schritt nr={2}>
        {erlaubt && js.data && !ks.isFetching && !js.isFetching ? <details open={empfohlen === 2} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Jahresregeln {js.data.regel?.bestaetigt ? "– bestätigt" : "– noch zu prüfen"}</summary><div className="mt-3"><JahresForm key={k.id + "-" + jahr + "-" + js.dataUpdatedAt} k={k} jahr={jahr} initial={jahrEingabe(js.data)} stamm={stamm} fertig={() => neu("q5-schritt-3")} /></div></details> : null}
        {!erlaubt ? <Hinweis art="warnung">Für diesen Kreis sind keine Jahresregeln verfügbar.</Hinweis> : null}
      </Q5Schritt>
        {a.data && !ks.isFetching && !a.isFetching ? <Auswertung key={k.id + "-" + jahr} a={a.data} k={k} stamm={stamm} fertig={neu} afas={afas.data ?? []} /> : a.isError ? null : <Laden />}
      </> : null}
      {!editieren && !k && afas.data?.length && stamm ? <Panel titel="AfA-Satz-Vorschläge"><div className="grid gap-2 p-4">{afas.data.map(v => <AfAVorschlagForm key={v.erwerb_id} a={v} fertig={() => neu()} />)}</div></Panel> : null}
  </>;
}
