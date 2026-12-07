import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Auswahl, Betrag, Button, Eingabe, Feld, Hinweis } from "../design";
import { q5 } from "../api/q5";
import type { AfAAbgang, Aufstellung, Kreis, Erhaltungsereignis, Postenzurechnung, Stammdaten, Tranche, Verteilung, ZurechnungsPosten } from "../api/q5";

type Kontext = { k: Kreis; a: Aufstellung; stamm: Stammdaten; fertig: () => void };
const hinweis = "Keine Steuerberatung; Ergebnisse vor Abgabe steuerlich prüfen lassen.";
const direkt = new Set(["alleineigentum","bruchteil","ehegatten_bruchteil","erbengemeinschaft"]);
function Fehler({ e }: { e: unknown }) { return e ? <Hinweis art="fehler">{e instanceof Error ? e.message : "Speichern nicht möglich."}</Hinweis> : null; }
function Check({ label, wert, setzen }: { label: string; wert: boolean; setzen: (v: boolean) => void }) {
  return <label className="flex items-start gap-2 text-sm"><input className="accent-accent focus-visible:ring-2 focus-visible:ring-accent" type="checkbox" checked={wert} onChange={e => setzen(e.target.checked)} />{label}</label>;
}
function Beleg({ stamm, wert, setzen, pflicht = false }: { stamm: Stammdaten; wert: number | null; setzen: (v: number | null) => void; pflicht?: boolean }) {
  return <Feld label="Beleg"><Auswahl required={pflicht} value={wert ?? ""} onChange={e => setzen(e.target.value ? Number(e.target.value) : null)}><option value="">Beleg wählen</option>{stamm.belege.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}</Auswahl></Feld>;
}
function Begruendung({ wert, setzen }: { wert: string; setzen: (v: string) => void }) {
  return <Feld label="Begründung"><Eingabe required value={wert} onChange={e => setzen(e.target.value)} /></Feld>;
}
function Inaktive({ pfad, id, fertig }: { pfad: string; id: number; fertig: () => void }) {
  const m = useMutation({ mutationFn: () => q5(pfad + "/" + id,"DELETE"), onSuccess: fertig });
  return <><Button variante="leise" groesse="klein" disabled={m.isPending} onClick={() => m.mutate()}>Deaktivieren</Button><Fehler e={m.error} /></>;
}
function PostenForm({ k,a,stamm,fertig,p,alt }: Kontext & {p: ZurechnungsPosten; alt?: Postenzurechnung}) {
  const ids = [...new Set(k.beteiligte.map(b => b.eigentuemer_id))];
  const alteAuswahlUngueltig = !!alt && ((alt.art === "abschnitt" && (!p.abschnitt_vorschlag || alt.abschnitt_beginn !== p.abschnitt_vorschlag))
    || (alt.art === "person" && (alt.eigentuemer_id === null || !ids.includes(alt.eigentuemer_id))));
  const [art,setArt] = useState<"abschnitt"|"person"|"offen">(alteAuswahlUngueltig ? "offen" : alt?.art ?? "offen");
  const [pid,setPid] = useState<number|null>(alteAuswahlUngueltig ? null : alt?.eigentuemer_id ?? null);
  const [beleg,setBeleg] = useState<number|null>(alteAuswahlUngueltig ? null : alt?.dokument_id ?? null);
  const [grund,setGrund] = useState(alteAuswahlUngueltig ? "" : alt?.begruendung ?? "");
  const [ok,setOk] = useState(false);
  const m = useMutation({ mutationFn: () => q5("/postenzurechnungen","POST",{kreis_id:k.id,jahr:a.jahr,quellart:p.quellart,quell_id:p.quell_id,art,
    eigentuemer_id:art==="person"?pid:null,abschnitt_beginn:art==="abschnitt"?p.abschnitt_vorschlag:null,begruendung:grund,dokument_id:beleg,bestaetigt:ok}),onSuccess:fertig });
  return <form className="grid gap-2 rounded border border-line p-3" id={"q5-posten-" + p.quellart + "-" + p.quell_id} tabIndex={-1} aria-label={"Postenzurechnung " + p.quellart + " " + p.quell_id} onSubmit={e=>{e.preventDefault();m.mutate();}}>
    <p className="text-sm">{p.datum} · {p.kategorie ?? p.quellart} · <Betrag wert={Number(p.betrag)} waehrung /> · Leistung {p.leistung_von ?? "unbekannt"} – {p.leistung_bis ?? "unbekannt"}</p>
    {alteAuswahlUngueltig ? <Hinweis art="warnung">Die bisherige Auswahl passt nicht mehr zum Abschnitt oder zu den Beteiligten. Bitte die Zuordnung erneut prüfen.</Hinweis> : null}
    {p.abschnitt_vorschlag ? <p className="text-sm">Unbestätigter Abschnittsvorschlag: {p.abschnitt_vorschlag}</p> : null}
    <Feld label="Zurechnung"><Auswahl value={art} onChange={e=>{setArt(e.target.value as typeof art);setPid(null);setBeleg(null);setGrund("");setOk(false);}}><option value="offen">Offen / unbestimmt</option>{p.abschnitt_vorschlag?<option value="abschnitt">Abschnitt übernehmen</option>:null}<option value="person">Einzelne Person</option></Auswahl></Feld>
    {art==="person"?<Feld label="Berechtigte Person"><Auswahl required value={pid??""} onChange={e=>{setPid(Number(e.target.value)||null);setBeleg(null);setGrund("");setOk(false);}}><option value="">Person wählen</option>{ids.map(id=><option key={id} value={id}>{stamm.eigentuemer.find(x=>x.id===id)?.name ?? id}</option>)}</Auswahl></Feld>:null}
    <Begruendung wert={grund} setzen={v=>{setGrund(v);setOk(false);}}/><Beleg stamm={stamm} wert={beleg} setzen={v=>{setBeleg(v);setOk(false);}}/>
    {art!=="offen"?<Check label="Zurechnung fachlich geprüft und bestätigt" wert={ok} setzen={setOk}/>:null}
    <div className="flex gap-2"><Button type="submit" variante="primaer" disabled={m.isPending || (art === "abschnitt" && !p.abschnitt_vorschlag) || (art === "person" && (pid === null || !ids.includes(pid)))}>Postenzurechnung speichern</Button>{alt?.aktiv?<Inaktive pfad="/postenzurechnungen" id={alt.id} fertig={fertig}/>:null}</div><Fehler e={m.error}/>
  </form>;
}
function AbgangForm({ t,alt,stamm,fertig }: Kontext & {t:Tranche;alt?:AfAAbgang}) {
  const altUngueltig = !!alt && (alt.ende !== t.ende || (t.ende?.endsWith("-01") && alt.wahl === "einschliesslich"));
  const [wahl,setWahl]=useState<AfAAbgang["wahl"]>(altUngueltig ? "ausschliesslich" : alt?.wahl??"ausschliesslich");
  const [grund,setGrund]=useState(altUngueltig ? "" : alt?.begruendung??"");const [beleg,setBeleg]=useState<number|null>(altUngueltig ? null : alt?.dokument_id??null);const [ok,setOk]=useState(!altUngueltig && (alt?.bestaetigt??false));
  const m=useMutation({mutationFn:()=>q5("/afa-abgaenge","POST",{tranche_id:t.id,ende:t.ende,wahl,begruendung:grund,dokument_id:beleg,bestaetigt:ok}),onSuccess:fertig});
  return <form className="grid gap-2 rounded border border-line p-3" onSubmit={e=>{e.preventDefault();m.mutate();}}>
    <p className="text-sm">AfA-Tranche {t.id} · {stamm.eigentuemer.find(x=>x.id===t.eigentuemer_id)?.name} · Abgang {t.ende}</p>
    {altUngueltig ? <Hinweis art="warnung">Abgangsdatum geändert: bisherige Wahl und Bestätigung zurückgesetzt.</Hinweis> : null}
    {t.ende?.endsWith("-01")?<p>Vorschlag: bis Vormonat.</p>:null}
    <Feld label="Übergangsmonat"><Auswahl value={wahl} onChange={e=>{setWahl(e.target.value as typeof wahl);setOk(false);}}><option value="ausschliesslich">Ausschließlich (bis Vormonat)</option>{!t.ende?.endsWith("-01")?<option value="einschliesslich">Einschließlich</option>:null}</Auswahl></Feld>
    <Begruendung wert={grund} setzen={v=>{setGrund(v);setOk(false);}}/><Beleg stamm={stamm} wert={beleg} setzen={v=>{setBeleg(v);setOk(false);}}/><Check label="Abgang fachlich geprüft und bestätigt" wert={ok} setzen={setOk}/>
    <div className="flex gap-2"><Button type="submit" variante="primaer" disabled={m.isPending}>AfA-Abgang speichern</Button>{alt?.aktiv?<Inaktive pfad="/afa-abgaenge" id={alt.id} fertig={fertig}/>:null}</div><Fehler e={m.error}/>
  </form>;
}
function EreignisForm({ v,alt,stamm,fertig,a,kreise }: Kontext & {v:Verteilung;alt?:Erhaltungsereignis;kreise:Kreis[]}) {
  const [art,setArt]=useState(alt?.art??"veraeusserung");const [datum,setDatum]=useState(alt?.datum??a.jahr+"-01-01");
  const [wahl,setWahl]=useState<Erhaltungsereignis["erbfall_wahl"]>(alt?.erbfall_wahl??null);const [nachfolger,setNachfolger]=useState<number|null>(alt?.nachfolger_kreis_id??null);
  const [grund,setGrund]=useState(alt?.begruendung??"");const [beleg,setBeleg]=useState<number|null>(alt?.dokument_id??null);const [ok,setOk]=useState(alt?.bestaetigt??false);
  const m=useMutation({mutationFn:()=>q5("/erhaltungsereignisse","POST",{verteilung_id:v.id,datum,art,erbfall_wahl:art==="erbfall"?wahl:null,nachfolger_kreis_id:art==="erbfall"&&wahl==="fortfuehrung"?nachfolger:null,begruendung:grund,dokument_id:beleg,bestaetigt:ok}),onSuccess:fertig});
  return <form className="grid gap-2 rounded border border-line p-3" onSubmit={e=>{e.preventDefault();m.mutate();}}>
    <p>Verteilung {v.id} · {v.erstes_jahr} · {v.jahre} Jahre</p>
    <Feld label="Ereignis"><Auswahl value={art} onChange={e=>{setArt(e.target.value);setWahl(null);setNachfolger(null);setBeleg(null);setGrund("");setOk(false);}}><option value="veraeusserung">Veräußerung des Gebäudes</option><option value="betriebsvermoegen">Einbringung in Betriebsvermögen</option><option value="nutzungsende">Ende der Einkunftserzielung</option><option value="erbfall">Erbfall</option><option value="anteilsveraeusserung">Anteilsveräußerung (nicht unterstützt)</option></Auswahl></Feld>
    <Feld label="Ereignisdatum"><Eingabe required type="date" value={datum} onChange={e=>{setDatum(e.target.value);setOk(false);}}/></Feld>
    {art==="erbfall"?<><Hinweis>BFH IX R 31/19: Rest beim Erblasser im Todesjahr (Vorschlag). Frühere R 21.1 Abs. 6 EStR: Fortführung beim Rechtsnachfolger; in EStH 2025 als überholt gekennzeichnet.</Hinweis>
      <Feld label="Auffassung"><Auswahl required value={wahl??""} onChange={e=>{setWahl((e.target.value||null) as typeof wahl);setNachfolger(null);setBeleg(null);setGrund("");setOk(false);}}><option value="">Ausdrücklich wählen</option><option value="bfh">BFH – Rest im Todesjahr</option><option value="fortfuehrung">Historische Fortführung (Einzelfallprüfung)</option></Auswahl></Feld>
      {wahl==="fortfuehrung"?<Feld label="Nachfolgerkreis"><Auswahl required value={nachfolger??""} onChange={e=>{setNachfolger(Number(e.target.value)||null);setOk(false);}}><option value="">Kreis wählen</option>{kreise.map(k=><option key={k.id} value={k.id}>{k.name}</option>)}</Auswahl></Feld>:null}</>:null}
    <Begruendung wert={grund} setzen={v=>{setGrund(v);setOk(false);}}/><Beleg stamm={stamm} wert={beleg} pflicht setzen={v=>{setBeleg(v);setOk(false);}}/><Check label="Ereignis fachlich geprüft und bestätigt" wert={ok} setzen={setOk}/>
    <div className="flex gap-2"><Button type="submit" variante="primaer" disabled={m.isPending}>Restabzug-Ereignis speichern</Button>{alt?.aktiv?<Inaktive pfad="/erhaltungsereignisse" id={alt.id} fertig={fertig}/>:null}</div><Fehler e={m.error}/>
  </form>;
}
export function Q5Wechsel(ctx: Kontext & { bereich: "pruefung" | "afa" | "erhaltung"; ziel?: string }) {
  const {k,a,stamm,fertig,bereich,ziel}=ctx;
  const [bestaetigteVersion,setBestaetigteVersion]=useState("");
  const ok = !!a.abschnittspruefung && bestaetigteVersion === a.abschnittspruefung.version;
  const setOk = (v:boolean) => setBestaetigteVersion(v ? a.abschnittspruefung?.version ?? "" : "");
  const params="?kreis_id="+k.id+"&jahr="+a.jahr;
  const ps=useQuery({queryKey:["q5","postenzurechnungen",k.id,a.jahr],queryFn:()=>q5<Postenzurechnung[]>("/postenzurechnungen"+params)});
  const ts=useQuery({queryKey:["q5","tranchen",k.id],queryFn:()=>q5<Tranche[]>("/afa-tranchen?kreis_id="+k.id)});
  const ab=useQuery({queryKey:["q5","abgaenge",k.id],queryFn:()=>q5<AfAAbgang[]>("/afa-abgaenge?kreis_id="+k.id)});
  const vs=useQuery({queryKey:["q5","verteilungen",k.id,a.jahr],queryFn:()=>q5<Verteilung[]>("/erhaltungsverteilungen"+params)});
  const es=useQuery({queryKey:["q5","ereignisse",k.id,a.jahr],queryFn:()=>q5<Erhaltungsereignis[]>("/erhaltungsereignisse"+params)});
  const ks=useQuery({queryKey:["q5","kreise",a.jahr],queryFn:()=>q5<Kreis[]>("/kreise?jahr="+a.jahr)});
  const m=useMutation({mutationFn:()=>q5("/abschnittsbestaetigungen"+params,"POST",{version:a.abschnittspruefung?.version,bestaetigt:ok}),onSuccess:()=>{setOk(false);fertig();}});
  const pruefung=a.abschnittspruefung;
  return <div className="grid gap-3"><Fehler e={ps.error||ts.error||ab.error||vs.error||es.error||ks.error||m.error}/>
    {bereich === "pruefung" && direkt.has(k.rechtsform)&&pruefung?.posten.length?<details id="q5-abschnitt" open={!!ziel?.startsWith("q5-posten-") || ziel === "q5-abschnitt" || (a.status !== "vollstaendig_zur_pruefung" && !pruefung.bestaetigt)} className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">Beteiligungsabschnitte und Postenzurechnung</summary><div className="mt-3 grid gap-3"><p className="text-sm text-muted">{hinweis}</p>
      {a.abschnitte?.map(x=><p key={x.beginn} className="text-sm">{x.beginn} – {x.ende}: {x.quoten.map(q=>(stamm.eigentuemer.find(p=>p.id===q.eigentuemer_id)?.name??q.eigentuemer_id)+" "+q.zaehler+"/"+q.nenner).join(", ")}</p>)}
      {pruefung.anzahl_vorschlaege>0?<div className="grid gap-2 rounded border border-line p-3"><p>{pruefung.anzahl_vorschlaege} Abschnittsvorschläge · {pruefung.bestaetigt?"Bestätigt":"Unbestätigt"}</p><Check key={pruefung.version} label="Zahlungen im Leistungszeitraum an die jeweils Berechtigten zugeflossen bzw. von ihnen getragen – bestätigt" wert={ok} setzen={setOk}/><Button disabled={!ok||m.isPending} onClick={()=>m.mutate()}>Abschnittsvorschläge bestätigen</Button></div>:null}
      {pruefung.posten.map(p=>{const alt=ps.data?.find(z=>z.aktiv&&z.quellart===p.quellart&&z.quell_id===p.quell_id);return <PostenForm key={p.quellart+"-"+p.quell_id+"-"+(alt?.id??0)+"-"+pruefung.version} {...ctx} p={p} alt={alt}/>;})}
    </div></details>:null}
    {bereich === "pruefung" ? ps.data?.filter(z=>z.aktiv&&!pruefung?.posten.some(p=>p.quellart===z.quellart&&p.quell_id===z.quell_id)).map(z=><div key={z.id}>Nicht mehr verfügbare Quelle {z.quellart} {z.quell_id} <Inaktive pfad="/postenzurechnungen" id={z.id} fertig={fertig}/></div>) : null}
    {bereich === "afa" ? <details className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">AfA-Abgang im Jahr</summary><div className="mt-3 grid gap-3">{ts.data?.filter(t=>t.aktiv&&t.ende?.slice(0,4)===String(a.jahr)).map(t=>{const alt=ab.data?.find(z=>z.aktiv&&z.tranche_id===t.id);return <AbgangForm key={t.id+"-"+(alt?.id??0)+"-"+t.ende} {...ctx} t={t} alt={alt}/>;})}</div></details> : null}
    {bereich === "erhaltung" ? <details id="q5-restereignis" className="rounded border border-line p-3"><summary className="cursor-pointer font-semibold">§ 82b – Restabzug bei Ende oder Erbfall</summary><div className="mt-3 grid gap-3">{vs.data?.filter(v=>v.aktiv).map(v=>{const alt=es.data?.find(z=>z.aktiv&&z.verteilung_id===v.id);return <EreignisForm key={v.id+"-"+(alt?.id??0)} {...ctx} v={v} alt={alt} kreise={ks.data??[]}/>;})}</div></details> : null}
  </div>;
}
