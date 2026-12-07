import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import { Auswahl, Betrag, Button, Datum, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel } from "../design";
import { heute } from "../lib/zahlen";

type Ansatz = Schemas["Ansatz-Output"];
type Ort = Schemas["Ort"];
type Einstellung = Schemas["ObjektEinstellung-Output"];
type EinheitEinstellung = Schemas["EinheitEinstellung-Output"];
type Quelle = "einheit" | "objekt" | "ort" | null;
const zahl = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 3 });
const prozent = new Intl.NumberFormat("de-DE", { style: "percent", maximumFractionDigits: 2 });

function ansatzText(art: Ansatz["art"], wert: string): string {
  return art === "faktor" ? `Faktor ${zahl.format(Number(wert))}` : `${zahl.format(Number(wert))} % Bruttomietrendite`;
}

function AnsatzFelder({ ansatz, aendern }: { ansatz: Ansatz; aendern: (ansatz: Ansatz) => void }) {
  return <>
    <Feld label="Bewertungsmethode">
      <Auswahl value={ansatz.art} onChange={(e) => aendern({ art: e.target.value as Ansatz["art"], wert: "" })}>
        <option value="faktor">Mietfaktor</option>
        <option value="rendite">Bruttomietrendite (%)</option>
      </Auswahl>
    </Feld>
    <Feld label={ansatz.art === "faktor" ? "Mietfaktor" : "Bruttomietrendite (%)"}>
      <Eingabe className="w-32" inputMode="decimal" value={ansatz.wert} onChange={(e) => aendern({ ...ansatz, wert: e.target.value })} />
    </Feld>
  </>;
}

const eingabeText = (wert: string) => wert.replace(/0+$/, "").replace(/\.$/, "").replace(".", ",");
const ansatzWert = (ansatz: Ansatz) => ({ ...ansatz, wert: ansatz.wert.trim().replace(",", ".") });
const darstellung = (ansatz: Ansatz): Ansatz => ({ art: ansatz.art, wert: ansatz.wert.includes(".") ? eingabeText(ansatz.wert) : ansatz.wert });
const leer: Ansatz = { art: "faktor", wert: "" };
const marktmieteText = (wert: string | null | undefined) => (wert ? eingabeText(wert.includes(".") ? wert : `${wert}.`) : "");
const marktmieteWert = (text: string) => (text.trim() ? text.trim().replace(",", ".") : null);
const quelleText: Record<string, string> = { einheit: "der Einheit", objekt: "des Objekts", ort: "des Bewertungsorts" };

function MarktmieteFeld({ wert, aendern, hinweis }: { wert: string; aendern: (wert: string) => void; hinweis?: string }) {
  return <Feld label="Marktmiete bei Leerstand (€/m²)" hinweis={hinweis ?? "geschätzt, je m² Wohnfläche und Monat"}>
    <Eingabe className="w-32" inputMode="decimal" value={wert} onChange={(e) => aendern(e.target.value)} />
  </Feld>;
}

export function MietwertBereich({ immobilieId }: { immobilieId: number }) {
  const [stichtag, setStichtag] = useState(heute);
  const [ortDialog, setOrtDialog] = useState<Ort | "neu" | null>(null);
  const orte = useQuery({
    queryKey: ["mietwert", "orte"],
    queryFn: () => auspacken(api.GET("/mietwert/orte")),
  });
  const vorschau = useQuery({
    queryKey: ["mietwert", "objekte", immobilieId, stichtag],
    queryFn: () => auspacken(api.GET("/mietwert/objekte/{immobilie_id}", {
      params: { path: { immobilie_id: immobilieId }, query: { stichtag } },
    })),
    placeholderData: keepPreviousData,
  });
  const s = vorschau.data;

  return <Panel titel="Marktwert nach Miete">
    <div className="flex flex-col gap-4 px-4 pb-4 text-sm">
      <div className="flex flex-wrap items-end gap-3">
        <Feld label="Bewertungsstichtag">
          <Eingabe type="date" max={heute()} value={stichtag} onChange={(e) => setStichtag(e.target.value || heute())} />
        </Feld>
        <p className="m-0 pb-2 text-muted">Zwölf Monatsnettokaltmieten am Stichtag, einschließlich separat erfasster Stellplatzmiete.</p>
      </div>
      {vorschau.isPending || vorschau.isPlaceholderData ? <Laden /> : vorschau.isError ? <FehlerAnzeige fehler={vorschau.error} erneut={() => vorschau.refetch()} /> : (
        <>
          <dl aria-label="Geschätzter Marktwert" className="m-0 grid grid-cols-[repeat(auto-fit,minmax(155px,1fr))] gap-3 [&_dt]:text-muted [&_dd]:m-0">
            <div><dt>Jahresnettokaltmiete{s?.miete_geschaetzt ? " (mit geschätzter Marktmiete)" : ""}</dt><dd><Betrag wert={s?.jahresnettokaltmiete == null ? null : Number(s.jahresnettokaltmiete)} waehrung /></dd></div>
            <div><dt>Geschätzter Marktwert</dt><dd><Betrag wert={s?.marktwert == null ? null : Number(s.marktwert)} waehrung /></dd></div>
            <div><dt>Restschuld am <Datum iso={s?.stichtag} /></dt><dd><Betrag wert={s?.restschuld == null ? null : Number(s.restschuld)} waehrung /></dd></div>
            <div><dt>LTV (Ertragswert)</dt><dd>{s?.verschuldungsgrad == null ? "–" : prozent.format(Number(s.verschuldungsgrad))}</dd></div>
          </dl>
          <p className="m-0 text-muted">
            {s?.faktor == null || s.rendite_prozent == null ? "Noch kein Mietfaktor und keine Bruttomietrendite hinterlegt." :
              <>{ansatzText("faktor", s.faktor)} · {ansatzText("rendite", s.rendite_prozent)} · Ansatz {s.quelle === "objekt" ? "des Objekts" : "des Bewertungsorts"}</>}
          </p>
          {stichtag < heute() && <p className="m-0 text-muted">Für das frühere Datum gilt der heute gespeicherte Bewertungsansatz.</p>}
          {s?.hinweise.map((h) => <Hinweis key={h}>{h}</Hinweis>)}
        </>
      )}
      {orte.isError ? <FehlerAnzeige fehler={orte.error} erneut={() => orte.refetch()} /> : s && orte.data ? (
        <ObjektFormular key={`${immobilieId}:${JSON.stringify(s.einstellung)}`} immobilieId={immobilieId}
          einstellung={s.einstellung} orte={orte.data} ortBearbeiten={setOrtDialog} />
      ) : null}
      {ortDialog && <OrtDialog ort={ortDialog === "neu" ? undefined : ortDialog} schliessen={() => setOrtDialog(null)} />}
    </div>
  </Panel>;
}

function ObjektFormular({ immobilieId, einstellung, orte, ortBearbeiten }: {
  immobilieId: number;
  einstellung: Einstellung;
  orte: Ort[];
  ortBearbeiten: (ort: Ort | "neu") => void;
}) {
  const [ortId, setOrtId] = useState(einstellung.ort_id?.toString() ?? "");
  const [eigenerAnsatz, setEigenerAnsatz] = useState(einstellung.ansatz !== null);
  const [ansatz, setAnsatz] = useState(einstellung.ansatz ? darstellung(einstellung.ansatz) : leer);
  const [marktmiete, setMarktmiete] = useState(marktmieteText(einstellung.marktmiete_qm));
  const ort = orte.find((o) => String(o.id) === ortId);
  const qc = useQueryClient();
  const speichern = useMutation({
    mutationFn: () => auspacken(api.PUT("/mietwert/objekte/{immobilie_id}", {
      params: { path: { immobilie_id: immobilieId } },
      body: { ort_id: ort?.id ?? null, ansatz: eigenerAnsatz ? ansatzWert(ansatz) : null, marktmiete_qm: marktmieteWert(marktmiete) },
    })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["mietwert", "objekte", immobilieId] }),
  });

  return <form className="flex flex-col gap-3 border-t border-line pt-3" onSubmit={(e) => { e.preventDefault(); speichern.mutate(); }}>
    <div className="flex flex-wrap items-end gap-2">
      <Feld label="Bewertungsort">
        <Auswahl value={ortId} onChange={(e) => setOrtId(e.target.value)}>
          <option value="">Kein Bewertungsort</option>
          {orte.map((o) => <option key={o.id} value={o.id}>{o.name} · {ansatzText(o.art, o.wert)}</option>)}
        </Auswahl>
      </Feld>
      <Button onClick={() => ortBearbeiten("neu")}>Ort anlegen</Button>
      {ort && <Button onClick={() => ortBearbeiten(ort)}>Ort bearbeiten</Button>}
    </div>
    <label className="flex items-center gap-2">
      <input type="checkbox" checked={eigenerAnsatz} onChange={(e) => setEigenerAnsatz(e.target.checked)} /> Eigener Ansatz für dieses Objekt
    </label>
    <div className="flex flex-wrap items-end gap-2">
      {eigenerAnsatz && <AnsatzFelder ansatz={ansatz} aendern={setAnsatz} />}
      <MarktmieteFeld wert={marktmiete} aendern={setMarktmiete}
        hinweis={ort?.marktmiete_qm ? `leer = ${marktmieteText(ort.marktmiete_qm)} €/m² des Bewertungsorts` : undefined} />
      <Button type="submit" variante="primaer" disabled={speichern.isPending || (eigenerAnsatz && !ansatz.wert.trim())}>Objekteinstellung speichern</Button>
    </div>
    {speichern.isError && <Hinweis art="fehler">{speichern.error.message}</Hinweis>}
    {speichern.isSuccess && <p role="status" className="m-0 text-muted">Objekteinstellung gespeichert.</p>}
  </form>;
}

function OrtDialog({ ort, schliessen }: { ort?: Ort; schliessen: () => void }) {
  const [name, setName] = useState(ort?.name ?? "");
  const [ansatz, setAnsatz] = useState(ort ? darstellung(ort) : leer);
  const [marktmiete, setMarktmiete] = useState(marktmieteText(ort?.marktmiete_qm));
  const qc = useQueryClient();
  const speichern = useMutation({
    mutationFn: () => {
      const body = { name, ...ansatzWert(ansatz), marktmiete_qm: marktmieteWert(marktmiete) };
      return ort ? auspacken(api.PUT("/mietwert/orte/{ort_id}", { params: { path: { ort_id: ort.id } }, body }))
        : auspacken(api.POST("/mietwert/orte", { body }));
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ["mietwert"] });
      schliessen();
    },
  });

  return <Dialog offen titel={ort ? "Bewertungsort bearbeiten" : "Bewertungsort anlegen"} beiSchliessen={schliessen}>
    <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); speichern.mutate(); }}>
      {ort && <Hinweis>Die Änderung gilt für alle Objekte, die den Ansatz dieses Orts verwenden.</Hinweis>}
      <Feld label="Ort"><Eingabe maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></Feld>
      <div className="flex flex-wrap gap-2"><AnsatzFelder ansatz={ansatz} aendern={setAnsatz} /></div>
      <MarktmieteFeld wert={marktmiete} aendern={setMarktmiete} />
      {speichern.isError && <Hinweis art="fehler">{speichern.error.message}</Hinweis>}
      <div className="flex justify-end gap-2">
        <Button onClick={schliessen}>Abbrechen</Button>
        <Button type="submit" variante="primaer" disabled={speichern.isPending || !name.trim() || !ansatz.wert.trim()}>Ort speichern</Button>
      </div>
    </form>
  </Dialog>;
}

export function MietwertEinheitBereich({ einheitId }: { einheitId: number }) {
  const [stichtag, setStichtag] = useState(heute);
  const vorschau = useQuery({
    queryKey: ["mietwert", "einheiten", einheitId, stichtag],
    queryFn: () => auspacken(api.GET("/mietwert/einheiten/{einheit_id}", {
      params: { path: { einheit_id: einheitId }, query: { stichtag } },
    })),
    placeholderData: keepPreviousData,
  });
  const s = vorschau.data;

  return <Panel titel="Marktwert nach Miete">
    <div className="flex flex-col gap-4 px-4 pb-4 text-sm">
      <div className="flex flex-wrap items-end gap-3">
        <Feld label="Bewertungsstichtag">
          <Eingabe type="date" max={heute()} value={stichtag} onChange={(e) => setStichtag(e.target.value || heute())} />
        </Feld>
        <p className="m-0 pb-2 text-muted">Ansatz und Marktmiete gelten von der Einheit, sonst vom Objekt, sonst vom Bewertungsort.</p>
      </div>
      {vorschau.isPending || vorschau.isPlaceholderData ? <Laden /> : vorschau.isError ? <FehlerAnzeige fehler={vorschau.error} erneut={() => vorschau.refetch()} /> : s ? (
        <>
          <dl aria-label="Geschätzter Marktwert der Einheit" className="m-0 grid grid-cols-[repeat(auto-fit,minmax(155px,1fr))] gap-3 [&_dt]:text-muted [&_dd]:m-0">
            <div><dt>Jahresnettokaltmiete{s.miete_geschaetzt ? " (geschätzte Marktmiete)" : ""}</dt><dd><Betrag wert={s.jahresnettokaltmiete == null ? null : Number(s.jahresnettokaltmiete)} waehrung /></dd></div>
            <div><dt>Geschätzter Marktwert</dt><dd><Betrag wert={s.marktwert == null ? null : Number(s.marktwert)} waehrung /></dd></div>
            <div><dt>Restschuld am <Datum iso={s.stichtag} />{s.restschuld_anteilig ? " (Aufteilungsvorschlag)" : ""}</dt><dd><Betrag wert={s.restschuld == null ? null : Number(s.restschuld)} waehrung /></dd></div>
            <div><dt>LTV (Ertragswert)</dt><dd>{s.verschuldungsgrad == null ? "–" : prozent.format(Number(s.verschuldungsgrad))}</dd></div>
          </dl>
          <p className="m-0 text-muted">
            {s.faktor == null || s.rendite_prozent == null ? "Noch kein Mietfaktor und keine Bruttomietrendite hinterlegt." :
              <>{ansatzText("faktor", s.faktor)} · {ansatzText("rendite", s.rendite_prozent)} · Ansatz {quelleText[s.quelle_ansatz ?? ""] ?? ""}</>}
            {s.marktmiete_qm ? <> · Marktmiete {marktmieteText(s.marktmiete_qm)} €/m² {quelleText[s.quelle_marktmiete ?? ""] ?? ""}</> : null}
          </p>
          {stichtag < heute() && <p className="m-0 text-muted">Für das frühere Datum gilt der heute gespeicherte Bewertungsansatz.</p>}
          {s.hinweise.map((h) => <Hinweis key={h}>{h}</Hinweis>)}
          <EinheitFormular key={`${einheitId}:${JSON.stringify(s.einstellung)}`} einheitId={einheitId} einstellung={s.einstellung}
            geerbt={s.einstellung.marktmiete_qm ? undefined : s.marktmiete_qm} quelle={s.einstellung.ansatz ? null : s.quelle_ansatz} />
        </>
      ) : null}
    </div>
  </Panel>;
}

function EinheitFormular({ einheitId, einstellung, geerbt, quelle }: {
  einheitId: number;
  einstellung: EinheitEinstellung;
  geerbt?: string | null;
  quelle: Quelle;
}) {
  const [eigenerAnsatz, setEigenerAnsatz] = useState(einstellung.ansatz !== null);
  const [ansatz, setAnsatz] = useState(einstellung.ansatz ? darstellung(einstellung.ansatz) : leer);
  const [marktmiete, setMarktmiete] = useState(marktmieteText(einstellung.marktmiete_qm));
  const qc = useQueryClient();
  const speichern = useMutation({
    mutationFn: () => auspacken(api.PUT("/mietwert/einheiten/{einheit_id}", {
      params: { path: { einheit_id: einheitId } },
      body: { ansatz: eigenerAnsatz ? ansatzWert(ansatz) : null, marktmiete_qm: marktmieteWert(marktmiete) },
    })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["mietwert", "einheiten", einheitId] }),
  });

  return <form className="flex flex-col gap-3 border-t border-line pt-3" onSubmit={(e) => { e.preventDefault(); speichern.mutate(); }}>
    <label className="flex items-center gap-2">
      <input type="checkbox" checked={eigenerAnsatz} onChange={(e) => setEigenerAnsatz(e.target.checked)} />
      Eigener Ansatz für diese Einheit{!eigenerAnsatz && quelle ? ` (sonst Ansatz ${quelleText[quelle]})` : ""}
    </label>
    <div className="flex flex-wrap items-end gap-2">
      {eigenerAnsatz && <AnsatzFelder ansatz={ansatz} aendern={setAnsatz} />}
      <MarktmieteFeld wert={marktmiete} aendern={setMarktmiete}
        hinweis={geerbt ? `leer = übernommen, derzeit ${marktmieteText(geerbt)} €/m²` : undefined} />
      <Button type="submit" variante="primaer" disabled={speichern.isPending || (eigenerAnsatz && !ansatz.wert.trim())}>Einheitseinstellung speichern</Button>
    </div>
    {speichern.isError && <Hinweis art="fehler">{speichern.error.message}</Hinweis>}
    {speichern.isSuccess && <p role="status" className="m-0 text-muted">Einheitseinstellung gespeichert.</p>}
  </form>;
}
