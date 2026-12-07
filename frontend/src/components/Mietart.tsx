// Mietart eines Vertrags (23.11.2026): Standard, Indexmiete (§ 557b BGB) oder Staffelmiete (§ 557a BGB), dazu die Nebenkostenart.
// Vermetris rechnet und erinnert; die Erklärung an den Mieter verschickt der Vermieter. Keine Rechtsberatung.
import { useState } from "react";
import { Auswahl, Betrag, Button, Datum, Dialog, Eingabe, Feld, Hinweis, Laden, Panel, formatEUR } from "../design";
import { useVertragAendern } from "../api/stammdaten";
import type { Mietvertrag } from "../api/stammdaten";
import type { Indexanpassung } from "../api/indexmiete";
import { IndexanpassungDialog } from "./IndexanpassungDialog";
import { MIETARTEN, NK_ARTEN, indexAusTabelle, indexText, useMietart, useStaffelnAnlegen, useVpi } from "../api/indexmiete";
import { heute, parseBetrag } from "../lib/zahlen";

const monatText = (iso: string | null | undefined) => (iso ? `${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "–");
const zahl = (x: number | null | undefined, stellen = 1) => (x == null ? "–" : x.toLocaleString("de-DE", { minimumFractionDigits: stellen, maximumFractionDigits: 2 }));

export function MietartBereich({ vertrag }: { vertrag: Mietvertrag }) {
  const m = useMietart(vertrag.id);
  const [bearbeiten, setBearbeiten] = useState(false);
  const [indexDialog, setIndexDialog] = useState<{ anpassung?: Indexanpassung } | null>(null);
  const [staffelDialog, setStaffelDialog] = useState(false);
  const mietart = vertrag.mietart ?? "standard";

  const kaltmieten = (m.data?.kaltmieten ?? []) as { ab: string; kaltmiete: number }[];
  const aktionen = (
    <span className="flex gap-1">
      {mietart === "index" ? <Button groesse="klein" variante="primaer" onClick={() => setIndexDialog({})}>Indexanpassung prüfen</Button> : null}
      {mietart === "staffel" ? <Button groesse="klein" variante="primaer" onClick={() => setStaffelDialog(true)}>Staffeln erfassen</Button> : null}
      <Button groesse="klein" onClick={() => setBearbeiten(true)}>Ändern</Button>
    </span>
  );

  return (
    <Panel titel="Mietart und Nebenkosten" aktionen={aktionen}>
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {m.isPending ? <Laden /> : null}
        <div className="flex flex-wrap gap-x-8 gap-y-2">
          <span><span className="text-muted">Mietart: </span>{MIETARTEN.find(([k]) => k === mietart)?.[1] ?? mietart}</span>
          <span><span className="text-muted">Nebenkosten: </span>{NK_ARTEN.find(([k]) => k === vertrag.nebenkosten_art)?.[1] ?? vertrag.nebenkosten_art}</span>
          {mietart === "index" ? (
            <span>
              <span className="text-muted">Ausgangsindex laut Vertrag: </span>
              {vertrag.index_basis_wert != null ? `${zahl(vertrag.index_basis_wert)} Punkte (${monatText(vertrag.index_basis_monat)}, Basis ${vertrag.index_basisjahr ?? "?"} = 100)` : "nicht erfasst"}
            </span>
          ) : null}
          {mietart === "index" ? (
            <span><span className="text-muted">Vertrag geschlossen am: </span>{vertrag.abschluss_am ? <Datum iso={vertrag.abschluss_am} /> : "nicht erfasst"}</span>
          ) : null}
        </div>
        {mietart !== "standard" && kaltmieten.length ? (
          <div>
            <span className="text-[12.5px] text-muted">{mietart === "staffel" ? "Kaltmiete laut Staffeln" : "Kaltmiete"}</span>
            <ul className="m-0 mt-1 flex list-none flex-wrap gap-x-6 gap-y-1 p-0">
              {kaltmieten.map((x) => (
                <li key={x.ab}>ab <Datum iso={x.ab} />: <Betrag wert={x.kaltmiete} waehrung /></li>
              ))}
            </ul>
          </div>
        ) : null}
        {m.data?.anpassungen.length ? (
          <div>
            <span className="text-[12.5px] text-muted">Indexanpassungen</span>
            <ul className="m-0 mt-1 list-none p-0">
              {m.data.anpassungen.map((a) => (
                <li key={a.id}>
                  ab <Datum iso={a.wirksam_ab} />: {formatEUR(a.miete_alt)} → {formatEUR(a.miete_neu)}
                  {" "}(Basis {a.basisjahr} = 100: {zahl(a.index_alt_wert, 2)} ({monatText(a.index_alt_monat)}) → {zahl(a.index_neu_wert, 2)} ({monatText(a.index_neu_monat)}))
                  {a.historisch ? <span className="text-muted"> · Historisch</span> : null}
                  {a.zugang_am ? <> · Erklärung zugegangen <Datum iso={a.zugang_am} /></> : null}
                  {a.notiz ? <span className="text-muted"> · {a.notiz}</span> : null}
                  {mietart === "index" && a.wirksam_ab <= heute() ? (
                    <Button groesse="klein" variante="leise" onClick={() => setIndexDialog({ anpassung: a })}>Berichtigen</Button>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {m.data?.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
        {m.isError ? <Hinweis art="fehler">{m.error.message}</Hinweis> : null}
      </div>
      {bearbeiten ? <MietartDialog vertrag={vertrag} schliessen={() => setBearbeiten(false)} /> : null}
      {indexDialog ? (
        <IndexanpassungDialog vertragId={vertrag.id} anpassung={indexDialog.anpassung} schliessen={() => setIndexDialog(null)} />
      ) : null}
      {staffelDialog ? <StaffelDialog vertragId={vertrag.id} schliessen={() => setStaffelDialog(false)} /> : null}
    </Panel>
  );
}

function MietartDialog({ vertrag, schliessen }: { vertrag: Mietvertrag; schliessen: () => void }) {
  const aendern = useVertragAendern(vertrag.id);
  const [w, setW] = useState<{ mietart: string; nk: string; monat: string; wert: string; basisjahr: string; abschluss: string }>({
    mietart: vertrag.mietart ?? "standard",
    nk: vertrag.nebenkosten_art ?? "vorauszahlung",
    monat: vertrag.index_basis_monat ? vertrag.index_basis_monat.slice(0, 7) : "",
    wert: vertrag.index_basis_wert != null ? String(vertrag.index_basis_wert).replace(".", ",") : "",
    basisjahr: String(vertrag.index_basisjahr ?? 2020),
    abschluss: vertrag.abschluss_am ?? "",
  });
  const wert = parseBetrag(w.wert);
  const vpi = useVpi();
  const tabelle = indexAusTabelle(vpi.data, w.monat, w.basisjahr);
  const fehler =
    w.mietart === "index" && (w.wert.trim() || w.monat) && (!w.monat || wert == null || wert <= 0 || !/^\d{4}$/.test(w.basisjahr))
      ? "Für den Ausgangsindex bitte Monat, Wert (z. B. 117,8) und Basisjahr angeben."
      : null;
  const speichern = async () => {
    await aendern.mutateAsync({
      mietart: w.mietart as "standard",
      nebenkosten_art: w.nk as "vorauszahlung",
      abschluss_am: w.abschluss || null,
      ...(w.mietart === "index" && w.monat && wert != null
        ? { index_basis_monat: `${w.monat}-01`, index_basis_wert: wert, index_basisjahr: Number(w.basisjahr) }
        : {}),
    });
    schliessen();
  };
  return (
    <Dialog
      offen
      titel="Mietart und Nebenkosten"
      beiSchliessen={schliessen}
      aktionen={
        <>
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button variante="primaer" disabled={!!fehler || aendern.isPending} onClick={() => void speichern().catch(() => undefined)}>Speichern</Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Feld label="Mietart">
          <Auswahl value={w.mietart} onChange={(e) => setW({ ...w, mietart: e.target.value })}>{MIETARTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl>
        </Feld>
        <Feld label="Nebenkosten">
          <Auswahl value={w.nk} onChange={(e) => setW({ ...w, nk: e.target.value })}>{NK_ARTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl>
        </Feld>
        {w.mietart === "index" ? (
          <fieldset className="m-0 flex flex-wrap gap-3 border-0 p-0">
            <legend className="mb-1 text-[12.5px] text-muted">Ausgangsindex laut Vertrag (Verbraucherpreisindex für Deutschland)</legend>
            <Feld label="Monat"><Eingabe type="month" value={w.monat} onChange={(e) => setW({ ...w, monat: e.target.value })} /></Feld>
            <Feld label="Wert (Punkte)"><Eingabe value={w.wert} inputMode="decimal" placeholder="z. B. 117,8" className="w-28" onChange={(e) => setW({ ...w, wert: e.target.value })} /></Feld>
            <Feld label="Basisjahr" hinweis="derzeit 2020 = 100"><Eingabe value={w.basisjahr} inputMode="numeric" className="w-24" onChange={(e) => setW({ ...w, basisjahr: e.target.value })} /></Feld>
            <Feld label="Vertrag geschlossen am" hinweis="für den damals veröffentlichten Indexstand"><Eingabe type="date" value={w.abschluss} onChange={(e) => setW({ ...w, abschluss: e.target.value })} /></Feld>
            {w.monat ? (
              tabelle ? (
                <span className="flex w-full flex-wrap items-center gap-2 text-[12.5px] text-muted">
                  Laut Indextabelle: {indexText(tabelle.wert)} (Basis {tabelle.basisjahr} = 100).
                  {wert !== tabelle.wert ? <Button groesse="klein" onClick={() => setW({ ...w, wert: indexText(tabelle.wert) })}>Wert übernehmen</Button> : <span>Stimmt mit der Eingabe überein.</span>}
                  {wert != null && wert !== tabelle.wert ? <span className="text-note">Weicht von der Eingabe ab – bitte mit dem Vertrag vergleichen.</span> : null}
                </span>
              ) : (
                <span className="w-full text-[12.5px] text-muted">Für diesen Monat und dieses Basisjahr ist noch kein Indexwert erfasst.</span>
              )
            ) : null}
          </fieldset>
        ) : null}
        {w.mietart === "staffel" ? <p className="m-0 text-[12.5px] text-muted">Die einzelnen Staffeln werden nach dem Speichern über „Staffeln erfassen“ eingetragen.</p> : null}
        {w.mietart !== (vertrag.mietart ?? "standard") && vertrag.mietart !== "standard" ? (
          <Hinweis art="warnung">Die Mietart steht im Mietvertrag. Hier nur ändern, wenn sie falsch erfasst wurde.</Hinweis>
        ) : null}
        {fehler ? <Hinweis art="fehler">{fehler}</Hinweis> : null}
        {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}

type StaffelZeile = { ab: string; betrag: string };

function StaffelDialog({ vertragId, schliessen }: { vertragId: number; schliessen: () => void }) {
  const anlegen = useStaffelnAnlegen(vertragId);
  const [zeilen, setZeilen] = useState<StaffelZeile[]>([{ ab: "", betrag: "" }]);
  const gefuellt = zeilen.filter((z) => z.ab || z.betrag.trim());
  const ungueltig = gefuellt.some((z) => !/^\d{4}-\d{2}-\d{2}$/.test(z.ab) || parseBetrag(z.betrag) == null || (parseBetrag(z.betrag) ?? 0) <= 0);
  const speichern = async () => {
    await anlegen.mutateAsync({ staffeln: gefuellt.map((z) => ({ ab: z.ab, kaltmiete: parseBetrag(z.betrag) ?? 0 })) });
    schliessen();
  };
  const setze = (i: number, teil: Partial<StaffelZeile>) => setZeilen(zeilen.map((z, j) => (j === i ? { ...z, ...teil } : z)));
  return (
    <Dialog
      offen
      titel="Staffeln erfassen"
      beiSchliessen={schliessen}
      aktionen={
        <>
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button variante="primaer" disabled={!gefuellt.length || ungueltig || anlegen.isPending} onClick={() => void speichern().catch(() => undefined)}>Speichern</Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p className="m-0 text-muted">
          Jede Staffel laut Mietvertrag mit Datum und neuer Nettokaltmiete. Nebenkosten und Stellplatz bleiben unverändert.
          Bei Wohnraum muss die Miete jeweils mindestens ein Jahr gleich bleiben (§ 557a Abs. 2 BGB).
        </p>
        {zeilen.map((z, i) => (
          <div key={i} className="flex flex-wrap items-end gap-3">
            <Feld label={`Staffel ${i + 1} ab`}><Eingabe type="date" value={z.ab} onChange={(e) => setze(i, { ab: e.target.value })} /></Feld>
            <Feld label="Kaltmiete (€)"><Eingabe value={z.betrag} inputMode="decimal" placeholder="0,00" className="w-32" onChange={(e) => setze(i, { betrag: e.target.value })} /></Feld>
            {zeilen.length > 1 ? <Button groesse="klein" variante="leise" onClick={() => setZeilen(zeilen.filter((_, j) => j !== i))}>Entfernen</Button> : null}
          </div>
        ))}
        <span><Button groesse="klein" onClick={() => setZeilen([...zeilen, { ab: "", betrag: "" }])}>Weitere Staffel</Button></span>
        {ungueltig ? <Hinweis art="warnung">Bitte für jede Staffel ein Datum und einen Betrag größer 0 angeben.</Hinweis> : null}
        {anlegen.isError ? <Hinweis art="fehler">{anlegen.error.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}
