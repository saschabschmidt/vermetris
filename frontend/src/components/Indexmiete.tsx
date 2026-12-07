// Indexmiete (23.11.2026): fällige Anpassungen und Werte des Verbraucherpreisindex.
import { useState } from "react";
import { Link } from "react-router-dom";
import { Betrag, Button, Datum, Eingabe, Feld, Hinweis, Laden, Panel } from "../design";
import {
  useGenesis,
  useGenesisToken,
  useGenesisTokenLoeschen,
  useGenesisUebernehmen,
  useGenesisVorschau,
  useIndexFaellig,
  useVpi,
  useVpiLoeschen,
  useVpiSetzen,
} from "../api/indexmiete";
import { parseBetrag, heute } from "../lib/zahlen";
import { parteienTextVertrag, useMieter, useVertraege } from "../api/stammdaten";

const monatText = (iso: string) => `${iso.slice(5, 7)}/${iso.slice(0, 4)}`;

/** Indexmieten, bei denen eine Anpassung möglich ist oder in den nächsten zwei Monaten möglich wird. Ohne Treffer unsichtbar. */
export function IndexFaelligBereich() {
  const f = useIndexFaellig();
  const vertraege = useVertraege();
  const mieter = useMieter();
  if (!f.data?.length) return null;
  // Parteien am heutigen Tag statt mieter_id
  const h = heute();
  const mieterText = (x: (typeof f.data)[number]) => {
    const v = vertraege.data?.find((z) => z.id === x.mietvertrag_id);
    return v ? parteienTextVertrag(v, h, mieter.data) : x.mieter;
  };
  return (
    <Panel titel="Indexmiete: Anpassung möglich">
      <ul className="m-0 flex list-none flex-col gap-2 px-4 pb-4 text-sm">
        {f.data.map((x) => (
          <li key={x.mietvertrag_id}>
            <Link to={`/vertraege/${x.mietvertrag_id}`} className="text-accent-text underline">{mieterText(x) || "Vertrag"}{x.einheit ? ` · ${x.einheit}` : ""}</Link>
            <span className="block text-[13px] text-muted">
              {x.moeglich ? "jetzt möglich" : <>Erklärung ab <Datum iso={x.fruehester_zugang ?? x.wirksam_ab} /></>}
              {x.miete_alt != null && x.miete_neu != null ? (
                <> · <Betrag wert={x.miete_alt} waehrung /> → <Betrag wert={x.miete_neu} waehrung /> (+<Betrag wert={x.differenz ?? 0} waehrung />), wirksam ab <Datum iso={x.wirksam_ab} /></>
              ) : null}
            </span>
          </li>
        ))}
      </ul>
      <p className="m-0 px-4 pb-4 text-[12.5px] text-muted">Berechnet mit dem neuesten erfassten Indexwert. Details und Textvorschlag im Vertrag unter „Indexanpassung prüfen“.</p>
    </Panel>
  );
}

/** Verbraucherpreisindex für Deutschland (Destatis, Tabelle 61111-0002): von Hand eintragen oder per n8n. */
export function VerbraucherpreisindexBereich() {
  const vpi = useVpi();
  const setzen = useVpiSetzen();
  const loeschen = useVpiLoeschen();
  const [monat, setMonat] = useState("");
  const [wert, setWert] = useState("");
  const [basisjahr, setBasisjahr] = useState("2020");
  const [alle, setAlle] = useState(false);
  const zahl = parseBetrag(wert);
  const gueltig = /^\d{4}-\d{2}$/.test(monat) && zahl != null && zahl > 0 && /^\d{4}$/.test(basisjahr);
  const liste = vpi.data ?? [];
  const sichtbar = alle ? liste : liste.slice(0, 6);
  const speichern = async () => {
    await setzen.mutateAsync({ monat: `${monat}-01`, wert: zahl ?? 0, basisjahr: Number(basisjahr) });
    setWert("");
  };
  return (
    <Panel titel="Verbraucherpreisindex">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        <p className="m-0 text-[12.5px] text-muted">
          Für Indexmieten. Quelle: Statistisches Bundesamt, GENESIS-Online, Tabelle 61111-0002 (Basis 2020 = 100). Werte von Hand eintragen
          oder per n8n mit eigenem Token (siehe docs/indexmiete.md). Der automatische Abruf folgt, sobald ein GENESIS-Zugang vorliegt.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <Feld label="Monat"><Eingabe type="month" value={monat} onChange={(e) => setMonat(e.target.value)} /></Feld>
          <Feld label="Wert (Punkte)"><Eingabe value={wert} inputMode="decimal" placeholder="z. B. 123,4" className="w-28" onChange={(e) => setWert(e.target.value)} /></Feld>
          <Feld label="Basisjahr"><Eingabe value={basisjahr} inputMode="numeric" className="w-24" onChange={(e) => setBasisjahr(e.target.value)} /></Feld>
          <Button variante="primaer" disabled={!gueltig || setzen.isPending} onClick={() => void speichern().catch(() => undefined)}>Eintragen</Button>
        </div>
        {setzen.isError ? <Hinweis art="fehler">{setzen.error.message}</Hinweis> : null}
        {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
        {vpi.isPending ? <Laden /> : liste.length === 0 ? (
          <span className="text-muted">Noch keine Indexwerte erfasst.</span>
        ) : (
          <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Indexwerte">
            {sichtbar.map((x) => (
              <li key={x.id} className="flex flex-wrap items-center gap-3">
                <span className="w-20 font-mono">{monatText(x.monat)}</span>
                <span className="w-20 font-mono">{x.wert.toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}</span>
                <span className="text-muted">Basis {x.basisjahr} · {x.quelle === "api" ? "per Schnittstelle" : "von Hand"}</span>
                <Button groesse="klein" variante="leise" onClick={() => loeschen.mutate(x.id)}>Löschen</Button>
              </li>
            ))}
          </ul>
        )}
        {liste.length > 6 ? <span><Button groesse="klein" variante="leise" onClick={() => setAlle(!alle)}>{alle ? "Weniger anzeigen" : `Alle ${liste.length} anzeigen`}</Button></span> : null}
      </div>
    </Panel>
  );
}

/** Abruf bei GENESIS-Online mit persönlichem Token: Vorschau zuerst, Übernahme speichert nur neue Monate. */
export function GenesisBereich() {
  const st = useGenesis();
  const tokenSetzen = useGenesisToken();
  const tokenLoeschen = useGenesisTokenLoeschen();
  const vorschau = useGenesisVorschau();
  const uebernehmen = useGenesisUebernehmen();
  const [token, setToken] = useState("");
  const ergebnis = uebernehmen.data ?? vorschau.data;
  const d = st.data;
  // Ohne gespeicherten Token: der eingegebene Token gilt nur für die Abrufe in diesem Fenster.
  const einmal = d?.token_hinterlegt ? null : token.trim() || null;
  const [abJahr, setAbJahr] = useState("2010");
  const jahrGueltig = /^(199[1-9]|20\d\d)$/.test(abJahr) && Number(abJahr) <= new Date().getFullYear();
  const abruf = { einmal, startjahr: jahrGueltig ? Number(abJahr) : null };
  return (
    <Panel titel="Abruf bei GENESIS-Online (Destatis)">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {st.isPending ? <Laden /> : null}
        {d && !d.geheim_eingerichtet ? (
          <Hinweis art="info">
            Ohne VERMETRIS_GEHEIM_SCHLUESSEL kann der Token nicht gespeichert werden. Er lässt sich aber für einzelne Abrufe verwenden: Er bleibt nur
            in diesem Browserfenster und ist nach dem Neuladen weg. Der automatische Abruf am 16. braucht einen gespeicherten Token.
          </Hinweis>
        ) : null}
        <p className="m-0 text-muted">
          Mit dem persönlichen API-Token aus deinem GENESIS-Konto ruft Vermetris die Tabelle 61111-0002 ab. Ist der Token gespeichert, geschieht das
          ab dem 16. eines Monats automatisch einmal täglich, bis der Wert des Vormonats vorliegt. Vorhandene Werte werden nie überschrieben; ein neues Basisjahr wird als eigene Reihe gespeichert.
        </p>
        {d?.token_hinterlegt ? (
          <span className="flex flex-wrap items-center gap-2">
            <span>Token hinterlegt (verschlüsselt, wird nicht angezeigt).</span>
            <Button groesse="klein" variante="leise" onClick={() => tokenLoeschen.mutate()}>Token entfernen</Button>
          </span>
        ) : (
          <div className="flex flex-wrap items-end gap-3">
            <Feld label="GENESIS-Token" hinweis="im GENESIS-Konto unter „Webservice-Schnittstelle (API)“">
              <Eingabe type="password" autoComplete="off" value={token} className="min-w-80 font-mono" onChange={(e) => setToken(e.target.value)} />
            </Feld>
            {d?.geheim_eingerichtet ? (
              <Button variante="primaer" disabled={token.trim().length < 8 || tokenSetzen.isPending}
                onClick={() => tokenSetzen.mutate(token.trim(), { onSuccess: () => setToken("") })}>Speichern</Button>
            ) : null}
          </div>
        )}
        {d?.token_hinterlegt || token.trim().length >= 8 ? (
          <span className="flex flex-wrap items-end gap-2">
            <Feld label="ab Jahr" hinweis="Standard 2010, frühestens 1991">
              <Eingabe value={abJahr} inputMode="numeric" className="w-24" aria-invalid={!jahrGueltig} onChange={(e) => { setAbJahr(e.target.value); vorschau.reset(); uebernehmen.reset(); }} />
            </Feld>
            <Button disabled={!jahrGueltig || vorschau.isPending || uebernehmen.isPending} onClick={() => { uebernehmen.reset(); vorschau.mutate(abruf); }}>
              {vorschau.isPending ? "Rufe ab …" : d?.token_hinterlegt ? "Jetzt abrufen (Vorschau)" : "Nur abrufen, nicht speichern (Vorschau)"}
            </Button>
            {vorschau.data && !uebernehmen.data && vorschau.data.neu.length ? (
              <Button variante="primaer" disabled={uebernehmen.isPending} onClick={() => uebernehmen.mutate(abruf)}>
                {vorschau.data.neu.length} neue Werte übernehmen
              </Button>
            ) : null}
          </span>
        ) : null}
        {ergebnis ? (
          <div className="flex flex-col gap-2 rounded-lg border border-line bg-raised px-3 py-2.5">
            <span>
              {uebernehmen.data ? "Übernommen: " : "Vorschau: "}Basis {ergebnis.basisjahr} = 100 · {ergebnis.neu.length} neu · {ergebnis.unveraendert} unverändert
              {ergebnis.abweichend.length ? ` · ${ergebnis.abweichend.length} abweichend (nicht überschrieben)` : ""}
              {ergebnis.neuester_monat ? ` · neuester Monat ${monatText(ergebnis.neuester_monat)}` : ""}
            </span>
            {ergebnis.neu.length ? (
              <span className="font-mono text-[12.5px]">{ergebnis.neu.slice(-12).map((x) => `${monatText(x.monat)}: ${x.wert.toLocaleString("de-DE", { minimumFractionDigits: 1 })}`).join(" · ")}{ergebnis.neu.length > 12 ? " …" : ""}</span>
            ) : null}
            {ergebnis.abweichend.map((x) => (
              <span key={x.monat} className="text-note">{monatText(x.monat)}: GENESIS {x.wert.toLocaleString("de-DE")} statt erfasst {x.vorhanden?.toLocaleString("de-DE")}</span>
            ))}
            {ergebnis.hinweise.map((h) => <Hinweis key={h} art="info">{h}</Hinweis>)}
          </div>
        ) : null}
        {[tokenSetzen, tokenLoeschen, vorschau, uebernehmen].map((x, i) => (x.error ? <Hinweis key={i} art="fehler">{x.error.message}</Hinweis> : null))}
        {d?.abrufe.length ? (
          <div>
            <span className="text-[12.5px] text-muted">Letzte Abrufe</span>
            <ul className="m-0 mt-1 list-none p-0 text-[13px]">
              {d.abrufe.slice(0, 5).map((a) => (
                <li key={a.id}>
                  <span className="font-mono">{a.zeitpunkt.slice(0, 16).replace("T", " ")}</span> · {a.ausloeser === "plan" ? "automatisch" : "von Hand"} ·{" "}
                  <span className={a.status === "fehler" ? "text-danger" : ""}>{a.status === "ok" ? "erfolgreich" : "fehlgeschlagen"}</span>
                  {a.meldung ? <span className="text-muted"> – {a.meldung}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        <p className="m-0 text-[12.5px] text-muted">Quelle: {d?.quelle ?? "Statistisches Bundesamt (Destatis)"}.</p>
      </div>
    </Panel>
  );
}
