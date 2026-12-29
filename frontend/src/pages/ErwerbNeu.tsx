// geführter Ablauf „Erwerb erfassen“ – Vertrag → Objekte und Einheiten → Eigentümer →
// Nebenkosten → Steuer und Darlehen → Übersicht. Ab Schritt 2 arbeitet der Assistent auf dem gespeicherten Erwerb.
import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Auswahl, BetragEingabe, Button, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf, formatEUR } from "../design";
import { BUNDESLAENDER, einheitName, erwerbAssistentLaden, erwerbAssistentSchluessel, useEinheiten, useErwerbAendern, useErwerbAssistent, useErwerbAssistentStand, useImmobilien, useNebenkostenVorschlag } from "../api/stammdaten";
import { useEigentuemer, useErwerbsEigentumSpeichern } from "../api/eigentum";
import { useDarlehen, useErwerbsFinanzierungSpeichern } from "../api/finanzierung";
import type { Schemas } from "../api/client";
import { DokumenteBereich } from "../components/Dokumente";
import { useDokumente } from "../api/dokumente";
import { NebenkostenEditor } from "../components/Nebenkosten";
import { ERWERB_ARTEN, UNENTGELTLICH, anschaffungsnebenkosten, neuerSchluessel, nkText, positionAusApi, positionenFuerApi, zuordnungBereinigen } from "../lib/erwerb";
import type { PositionEntwurf } from "../lib/erwerb";
import { betragAlsText, parseBetrag } from "../lib/zahlen";
import { EinheitenWahl, Konditionen } from "../components/DarlehenKonditionen";
import { body as darlehenBody, einheitIds, kaufEinheitenVorgabe, startWerte } from "../lib/darlehen";
import type { Werte } from "../lib/darlehen";
import { useZugriff } from "../auth/kontext";
import { ZIMMER_FEHLER, zimmerParsen, zimmerText } from "../lib/einheit";
import { erwerbsentwurfEntfernen, erwerbsentwurfLesen, erwerbsentwurfSichern } from "../lib/erwerbsentwurf";

const SCHRITTE = ["Vertrag", "Objekte und Einheiten", "Eigentümer", "Nebenkosten", "Steuer und Darlehen", "Übersicht"];
const EINHEIT_TYPEN = ["Wohnung", "Stellplatz", "Garage", "Gewerbe", "Sonstiges"];
const DATUM = /^\d{4}-\d{2}-\d{2}$/;
/** Leer oder ein gültiger, nicht negativer Betrag. */
const betragGueltig = (text: string) => !text.trim() || (parseBetrag(text) ?? -1) >= 0;

type EinheitEntwurf = { schluessel: string; id?: number; gespeichert?: boolean; typ: string; bezeichnung: string; flaeche: string; zimmer: string; anteil: string };
type ObjektEntwurf = { schluessel: string; id?: number; name: string; adresse: string; bundesland: string; einheiten: EinheitEntwurf[] };
type DarlehenEntwurf = { schluessel: string; objekt: number; werte: Werte };
type EigentumEntwurf = { schluessel: string; eigentuemer: string; name: string; anteil: string; alle: boolean; einheiten: string[] };
type AssistentStand = Schemas["ErwerbAssistentStand"];
type ZielNachSpeichern = "bleiben" | "weiter" | "objekt";
type ZuordnungZiel = { darlehenId: number | null; neuIndex: number | null };

function Zuordnungsliste({ titel, positionen, ziel, zuordnen, nachNebenkosten }: {
  titel: string;
  positionen: PositionEntwurf[];
  ziel: ZuordnungZiel;
  zuordnen: (schluessel: string, ziel: ZuordnungZiel) => void;
  nachNebenkosten: () => void;
}) {
  const fin = positionen.filter((p) => p.steuer === "finanzierung");
  const istZugeordnet = (p: PositionEntwurf) =>
    (ziel.darlehenId !== null && p.darlehen_id === ziel.darlehenId) || (ziel.neuIndex !== null && p.darlehen_neu_index === ziel.neuIndex);
  return (
    <fieldset className="m-0 flex flex-col gap-1.5 border-0 p-0">
      <legend className="mb-1 text-[12.5px] text-muted">{titel}</legend>
      {fin.length === 0 ? (
        <span className="text-[13px] text-muted">
          Finanzierungskosten im Schritt „Nebenkosten“ mit der Einordnung „Finanzierung“ erfassen.{" "}
          <button type="button" className="text-accent underline" onClick={nachNebenkosten}>Zu den Nebenkosten</button>
        </span>
      ) : (
        fin.map((p) => (
          <label key={p.schluessel} className="flex items-center gap-2 text-sm">
            <input type="checkbox" aria-label={`${nkText(p.art)}${p.bezeichnung ? ` – ${p.bezeichnung}` : ""}`} checked={istZugeordnet(p)} onChange={() => zuordnen(p.schluessel, ziel)} />
            <span>{nkText(p.art)}{p.bezeichnung ? ` – ${p.bezeichnung}` : ""} · {formatEUR(parseBetrag(p.betrag) ?? 0)}</span>
          </label>
        ))
      )}
    </fieldset>
  );
}

function neueEinheit(): EinheitEntwurf {
  return { schluessel: neuerSchluessel(), typ: "Wohnung", bezeichnung: "", flaeche: "", zimmer: "", anteil: "" };
}
function neuesObjekt(id?: number): ObjektEntwurf {
  return { schluessel: neuerSchluessel(), id, name: "", adresse: "", bundesland: "", einheiten: id ? [] : [neueEinheit()] };
}
function neuerEigentuemer(): EigentumEntwurf {
  return { schluessel: neuerSchluessel(), eigentuemer: "", name: "", anteil: "1", alle: true, einheiten: [] };
}

function anfrageId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function standObjekte(stand: AssistentStand): ObjektEntwurf[] {
  return stand.objekte.map((o) => ({
    schluessel: `objekt-${o.id}`, id: o.id, name: o.name, adresse: o.adresse, bundesland: o.bundesland ?? "",
    einheiten: stand.einheiten.filter((e) => e.immobilie_id === o.id).map((e) => ({
      schluessel: `einheit-${e.id}`, id: e.id, gespeichert: true, typ: e.typ, bezeichnung: e.bezeichnung ?? "",
      flaeche: betragAlsText(e.flaeche), zimmer: zimmerText(e.zimmeranzahl), anteil: betragAlsText(e.kaufpreisanteil),
    })),
  }));
}

function standEigentum(stand?: AssistentStand): EigentumEntwurf[] {
  const gruppen = new Map<string, EigentumEntwurf>();
  const gesperrt = new Set(stand?.eigentum_gesperrte_einheit_ids);
  for (const a of stand?.eigentum ?? []) {
    if (a.erwerb_id !== stand?.erwerb.id || gesperrt.has(a.einheit_id)) continue;
    const schluessel = `eigentuemer-${a.eigentuemer_id}-${a.zaehler}-${a.nenner}`;
    const gruppe = gruppen.get(schluessel) ?? {
      schluessel, eigentuemer: String(a.eigentuemer_id), name: "", anteil: a.anteil, alle: false, einheiten: [],
    };
    gruppe.einheiten.push(`einheit-${a.einheit_id}`);
    gruppen.set(schluessel, gruppe);
  }
  return gruppen.size ? [...gruppen.values()] : [{ ...neuerEigentuemer(), schluessel: "eigentuemer-erster" }];
}

function neuerEntwurf(objekt?: number, stand?: AssistentStand) {
  const e = stand?.erwerb;
  return {
    schritt: 0,
    erwerbId: e?.id ?? null,
    anfrage: e ? "" : anfrageId(),
    v: {
      art: e?.art ?? "kauf", bezeichnung: e?.bezeichnung ?? "", vertragsdatum: e?.vertragsdatum ?? "",
      datum: e?.datum ?? "", datum_vorlaeufig: e?.datum_vorlaeufig ?? false, kaufpreis: betragAlsText(e?.kaufpreis),
      mieten_ab: e?.mieten_ab ?? "", lasten_ab: e?.lasten_ab ?? "", notiz: e?.notiz ?? "",
      vorgaenger_afa_basis: betragAlsText(e?.vorgaenger_afa_basis), vorgaenger_afa_bisher: betragAlsText(e?.vorgaenger_afa_bisher),
      vorgaenger_anschaffung_am: e?.vorgaenger_anschaffung_am ?? "",
    },
    objekte: stand ? standObjekte(stand) : [neuesObjekt(objekt)],
    eigentum: standEigentum(stand),
    positionen: e?.nebenkosten_positionen?.map(positionAusApi) ?? [],
    vorschlagHinweise: null as { hinweise: string[]; quellen: string[] } | null,
    steuer: { gebaeudeanteil: betragAlsText(e?.gebaeudeanteil), afa_satz: betragAlsText(e?.afa_satz),
      afa_beginn: e?.afa_beginn ?? "", baujahr: e?.baujahr?.toString() ?? "" },
    darlehen: stand?.darlehen.map((d) => d.id) ?? [],
    neueDarlehen: [] as DarlehenEntwurf[],
  };
}

function schluesselUebernehmen(vorher: ObjektEntwurf[], gespeichert: ObjektEntwurf[]) {
  const objektIds = new Set(vorher.map((o) => o.id));
  const neueObjekte = gespeichert.filter((o) => !objektIds.has(o.id));
  const einheiten = new Map<string, string>();
  const objektIndizes = vorher.map((objekt) => {
    const ziel = objekt.id ? gespeichert.find((o) => o.id === objekt.id) : neueObjekte.shift();
    if (!ziel) throw new Error("Der gespeicherte Entwurf konnte keinem Objekt zugeordnet werden.");
    const einheitIds = new Set(objekt.einheiten.map((e) => e.id));
    const neueEinheiten = ziel.einheiten.filter((e) => !einheitIds.has(e.id));
    for (const einheit of objekt.einheiten) {
      const zielEinheit = einheit.id ? ziel.einheiten.find((e) => e.id === einheit.id) : neueEinheiten.shift();
      if (!zielEinheit) throw new Error("Der gespeicherte Entwurf konnte keiner Einheit zugeordnet werden.");
      einheiten.set(einheit.schluessel, zielEinheit.schluessel);
    }
    return gespeichert.indexOf(ziel);
  });
  return { einheiten, objektIndizes };
}

export default function ErwerbNeu() {
  const { id: routeId } = useParams();
  const id = Number(routeId ?? 0);
  const query = useErwerbAssistentStand(id);
  if (!routeId) return <ErwerbAssistentFormular key="neu" />;
  if (!Number.isSafeInteger(id) || id < 1) return <Panel><Hinweis art="fehler">Erwerb nicht gefunden.</Hinweis></Panel>;
  if (query.data) return <ErwerbAssistentFormular key={id} stand={query.data} />;
  return <Panel>{query.isError
    ? <FehlerAnzeige fehler={query.error} erneut={() => void query.refetch()} />
    : <Laden />}</Panel>;
}

function ErwerbAssistentFormular({ stand }: { stand?: AssistentStand }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const immobilien = useImmobilien();
  const einheitenAlle = useEinheiten();
  const eigentuemerListe = useEigentuemer();
  const darlehenAlle = useDarlehen();
  const speichern = useErwerbAssistent();
  const aendern = useErwerbAendern();
  const eigentumSpeichern = useErwerbsEigentumSpeichern();
  const finanzierungSpeichern = useErwerbsFinanzierungSpeichern();
  const dokumente = useDokumente("erwerb", stand?.erwerb.id ?? 0);
  const sperre = useRef(false);
  const [laedt, setLaedt] = useState(false);
  const [meldung, setMeldung] = useState("");
  const vorschlag = useNebenkostenVorschlag();

  const { benutzername } = useZugriff();
  const erwerbId = stand?.erwerb.id ?? null;
  const [start, setStart] = useState(() => neuerEntwurf(Number(params.get("objekt")) || undefined, stand));
  const [entwurf, setEntwurf] = useState(() => {
    const lokal = erwerbsentwurfLesen<ReturnType<typeof neuerEntwurf>>(benutzername);
    return lokal && (lokal.erwerbId ?? null) === erwerbId ? lokal : null;
  });
  const [anfrage, setAnfrage] = useState(start.anfrage);
  const [lokalerSchritt, setLokalerSchritt] = useState(start.schritt);
  const gewuenschterSchritt = Number(params.get("schritt"));
  const schrittInUrl = Number.isInteger(gewuenschterSchritt) && gewuenschterSchritt >= 1 && gewuenschterSchritt <= SCHRITTE.length;
  const schritt = stand ? (schrittInUrl
    ? gewuenschterSchritt : (stand.erwerb.offene_punkte?.[0]?.schritt ?? 6)) - 1 : lokalerSchritt;
  useEffect(() => {
    if (erwerbId && !schrittInUrl) setParams({ schritt: String(schritt + 1) }, { replace: true });
  }, [erwerbId, schrittInUrl, schritt, setParams]);
  const setSchritt = (index: number) => {
    setFehler(null);
    setMeldung("");
    if (stand) setParams({ schritt: String(index + 1) });
    else setLokalerSchritt(index);
  };
  const [fehler, setFehler] = useState<string | null>(null);
  const [v, setV] = useState(start.v);
  const [objekte, setObjekte] = useState(start.objekte);
  const [eigentum, setEigentum] = useState(start.eigentum);
  const [positionen, setPositionen] = useState(start.positionen);
  const [vorschlagHinweise, setVorschlagHinweise] = useState(start.vorschlagHinweise);
  const [steuer, setSteuer] = useState(start.steuer);
  const [darlehen, setDarlehen] = useState(start.darlehen);
  const [neueDarlehen, setNeueDarlehen] = useState(start.neueDarlehen);
  const [umgehaengt, setUmgehaengt] = useState<string | null>(null);

  useEffect(() => {
    if (entwurf) return;
    // Bei vorhandenen Erwerben genügt die URL, um die Schrittauswahl zu merken.
    const daten = { schritt: erwerbId ? 0 : schritt, erwerbId, anfrage, v, objekte, eigentum, positionen, vorschlagHinweise, steuer, darlehen, neueDarlehen };
    if (JSON.stringify(daten) === JSON.stringify(start)) {
      const lokal = erwerbsentwurfLesen<ReturnType<typeof neuerEntwurf>>(benutzername);
      if (lokal && (lokal.erwerbId ?? null) === erwerbId) erwerbsentwurfEntfernen();
    } else erwerbsentwurfSichern(benutzername, { ...daten, schritt });
  }, [benutzername, entwurf, erwerbId, anfrage, schritt, v, objekte, eigentum, positionen, vorschlagHinweise, steuer, darlehen, neueDarlehen, start]);

  const entwurfFortsetzen = () => {
    if (!entwurf) return;
    setSchritt(stand ? entwurf.schritt : Math.min(entwurf.schritt, 1));
    setAnfrage(entwurf.anfrage ?? anfrage);
    setV({ ...start.v, ...entwurf.v });
    setObjekte(entwurf.objekte);
    setEigentum(entwurf.eigentum);
    setPositionen(entwurf.positionen);
    setVorschlagHinweise(entwurf.vorschlagHinweise);
    setSteuer(entwurf.steuer);
    setDarlehen(entwurf.darlehen);
    setNeueDarlehen(entwurf.neueDarlehen.map((d) => /^[0-9a-f]{32}$/.test(d.schluessel) ? d : { ...d, schluessel: anfrageId() }));
    setEntwurf(null);
  };

  const darlehenAendern = (schluessel: string, werte: Partial<DarlehenEntwurf>) =>
    setNeueDarlehen(neueDarlehen.map((d) => (d.schluessel === schluessel ? { ...d, ...werte } : d)));
  // Alle gespeicherten Einheiten des Kaufs; umfasst er mehrere Objekte, darf ein Darlehen alle finanzieren.
  const kaufEinheiten = objekte.flatMap((o) => o.einheiten.flatMap((e) => (o.id && e.id
    ? [{ id: e.id, immobilie_id: o.id, kaufpreisanteil: parseBetrag(e.anteil) }] : [])));
  const neuesDarlehen = (): DarlehenEntwurf => ({
    schluessel: anfrageId(), objekt: 0,
    werte: { ...startWerte(), laufzeit_beginn: v.datum, einheit_ids: kaufEinheitenVorgabe(kaufEinheiten).join(",") },
  });
  // Führendes Objekt ist das erste mit einer gewählten Einheit. Sind genau die Einheiten des Kaufs bei
  // einem Objekt gewählt, genügt der Standard ohne ausdrückliche Zuordnung.
  const darlehenZuordnung = (d: DarlehenEntwurf): { immobilie_id: number; einheit_ids: number[] } => {
    const gewaehlt = kaufEinheiten.filter((e) => einheitIds(d.werte).includes(e.id));
    const [erste] = gewaehlt;
    if (!erste) return { immobilie_id: objekte[d.objekt].id!, einheit_ids: [] };
    const einObjekt = gewaehlt.every((e) => e.immobilie_id === erste.immobilie_id);
    const vollstaendig = gewaehlt.length === kaufEinheiten.filter((e) => e.immobilie_id === erste.immobilie_id).length;
    return { immobilie_id: erste.immobilie_id, einheit_ids: einObjekt && vollstaendig ? [] : gewaehlt.map((e) => e.id) };
  };
  const darlehenUmschalten = (id: number) => {
    const gewaehlt = darlehen.includes(id);
    setDarlehen(gewaehlt ? darlehen.filter((x) => x !== id) : [...darlehen, id]);
    if (gewaehlt) setPositionen(positionen.map((p) => (p.darlehen_id === id ? { ...p, darlehen_id: null } : p)));
  };
  const neuesDarlehenEntfernen = (schluessel: string) => {
    const i = neueDarlehen.findIndex((d) => d.schluessel === schluessel);
    setNeueDarlehen(neueDarlehen.filter((d) => d.schluessel !== schluessel));
    if (i >= 0) {
      setPositionen(positionen.map((p) => {
        if (p.darlehen_neu_index === null) return p;
        if (p.darlehen_neu_index === i) return { ...p, darlehen_neu_index: null };
        return { ...p, darlehen_neu_index: p.darlehen_neu_index > i ? p.darlehen_neu_index - 1 : p.darlehen_neu_index };
      }));
    }
    setUmgehaengt(null);
  };

  const kaufpreis = parseBetrag(v.kaufpreis);
  const unentgeltlich = UNENTGELTLICH.includes(v.art);
  const einheitenEntwurf = objekte.flatMap((o) => o.einheiten);
  const eigentumGesperrt = new Set(stand?.eigentum_gesperrte_einheit_ids);
  const eigentumEinheiten = (stand?.einheiten ?? []).filter((e) => !eigentumGesperrt.has(e.id));
  const anderesEigentum = stand?.eigentum.filter((a) => a.erwerb_id !== erwerbId || eigentumGesperrt.has(a.einheit_id)) ?? [];
  const bundeslandVon = (o: ObjektEntwurf | undefined) => o?.id ? immobilien.data?.find((i) => i.id === o.id)?.bundesland ?? "" : o?.bundesland ?? "";
  const objektName = (o: ObjektEntwurf) => (o.id ? immobilien.data?.find((i) => i.id === o.id)?.name ?? `Objekt ${o.id}` : o.name || "Neues Objekt");
  const einheitText = (e: EinheitEntwurf) => {
    if (e.id) return einheitName(einheitenAlle.data?.find((x) => x.id === e.id));
    return e.bezeichnung ? `${e.bezeichnung} (${e.typ})` : e.typ;
  };
  const vorhandeneObjektIds = objekte.filter((o) => o.id).map((o) => o.id!);
  const passendeDarlehen = (darlehenAlle.data ?? []).filter((d) => vorhandeneObjektIds.includes(d.immobilie_id));
  const anteileSumme = einheitenEntwurf.reduce((s, e) => s + (parseBetrag(e.anteil) ?? 0), 0);
  const mehrereObjekte = objekte.length > 1;
  const finanzierungPositionen = positionen.filter((p) => p.steuer === "finanzierung");
  const summePositionen = (ps: PositionEntwurf[]) => ps.reduce((s, p) => s + (parseBetrag(p.betrag) ?? 0), 0);
  const darlehenName = (darlehenId: number | null, neuIndex: number | null): string => {
    if (darlehenId !== null) {
      const d = darlehenAlle.data?.find((x) => x.id === darlehenId);
      return d ? `${d.kreditgeber} · ${formatEUR(d.ursprungsbetrag)}` : `Darlehen ${darlehenId}`;
    }
    if (neuIndex !== null) {
      const d = neueDarlehen[neuIndex];
      return d ? `${d.werte.kreditgeber.trim() || `Neues Darlehen ${neuIndex + 1}`} · ${formatEUR(parseBetrag(d.werte.ursprungsbetrag) ?? 0)}` : `Neues Darlehen ${neuIndex + 1}`;
    }
    return "";
  };
  const zuordnen = (schluessel: string, ziel: ZuordnungZiel) => {
    const p = positionen.find((x) => x.schluessel === schluessel);
    if (!p) return;
    if (!stand?.erwerb.nebenkosten_positionen?.some((alt) => alt.id === p.id && alt.steuer === "finanzierung")) {
      setFehler("Bitte die Finanzierungskosten zuerst im Schritt Nebenkosten zwischenspeichern.");
      return;
    }
    setFehler(null);
    const schon = (ziel.darlehenId !== null && p.darlehen_id === ziel.darlehenId) || (ziel.neuIndex !== null && p.darlehen_neu_index === ziel.neuIndex);
    const alt = p.darlehen_id !== null || p.darlehen_neu_index !== null ? darlehenName(p.darlehen_id, p.darlehen_neu_index) : null;
    const neu = schon ? null : darlehenName(ziel.darlehenId, ziel.neuIndex);
    setPositionen(positionen.map((x) => (x.schluessel === schluessel ? { ...x, darlehen_id: schon ? null : ziel.darlehenId, darlehen_neu_index: schon ? null : ziel.neuIndex } : x)));
    if (alt && neu && alt !== neu) {
      setUmgehaengt(`„${nkText(p.art)}${p.bezeichnung ? ` – ${p.bezeichnung}` : ""}“ wurde von ${alt} zu ${neu} verschoben. Eine Position kann nur einem Darlehen zugeordnet sein.`);
    } else {
      setUmgehaengt(null);
    }
  };
  const darlehenMarker = [
    ...darlehen.map((id) => ({ key: `id-${id}`, name: darlehenName(id, null), ziel: { darlehenId: id, neuIndex: null } as ZuordnungZiel })),
    ...neueDarlehen.map((d, i) => ({
      key: d.schluessel, name: `neu: ${d.werte.kreditgeber.trim() || `Darlehen ${i + 1}`} · ${formatEUR(parseBetrag(d.werte.ursprungsbetrag) ?? 0)}`, ziel: { darlehenId: null, neuIndex: i } as ZuordnungZiel,
    })),
  ];

  const objektAendern = (schluessel: string, werte: Partial<ObjektEntwurf>) => setObjekte(objekte.map((o) => (o.schluessel === schluessel ? { ...o, ...werte } : o)));
  const einheitAendern = (os: string, es: string, werte: Partial<EinheitEntwurf>) =>
    setObjekte(objekte.map((o) => (o.schluessel === os ? { ...o, einheiten: o.einheiten.map((e) => (e.schluessel === es ? { ...e, ...werte } : e)) } : o)));
  const eigentumAendern = (schluessel: string, werte: Partial<EigentumEntwurf>) => setEigentum(eigentum.map((x) => (x.schluessel === schluessel ? { ...x, ...werte } : x)));

  const nachFlaeche = () => {
    const mitFlaeche = einheitenEntwurf.map((e) => ({ e, f: e.id ? einheitenAlle.data?.find((x) => x.id === e.id)?.flaeche ?? 0 : parseBetrag(e.flaeche) ?? 0 }));
    const summe = mitFlaeche.reduce((s, x) => s + x.f, 0);
    if (!kaufpreis || !summe) return;
    let rest = Math.round(kaufpreis * 100);
    const anteile = new Map<string, string>();
    mitFlaeche.forEach((x, i) => {
      const cent = i === mitFlaeche.length - 1 ? rest : Math.round((kaufpreis * 100 * x.f) / summe);
      rest -= cent;
      anteile.set(x.e.schluessel, betragAlsText(cent / 100));
    });
    setObjekte(objekte.map((o) => ({ ...o, einheiten: o.einheiten.map((e) => ({ ...e, anteil: anteile.get(e.schluessel) ?? e.anteil })) })));
  };

  const vorschlaegeHolen = async () => {
    if (kaufpreis === null || !DATUM.test(v.datum)) return;
    const r = await vorschlag.mutateAsync({ kaufpreis, datum: v.datum, bundesland: bundeslandVon(objekte[0]) || null, art: v.art }).catch(() => null);
    if (!r) return;
    const vorhanden = new Set(positionen.map((p) => p.art));
    const neu = r.positionen.filter((p) => !vorhanden.has(p.art)).map((p, i) => positionAusApi({ ...p, id: -(i + 1), steuer: p.steuer ?? "anschaffung", steuer_vorschlag: p.steuer ?? "anschaffung", status: p.status ?? "schaetzung", traeger: p.traeger ?? "kaeufer", bezahlt_am: null, bank_bezahlt: 0, bank_zuordnungen: [] }));
    setPositionen([...positionen, ...neu.map((p) => ({ ...p, id: undefined, schluessel: neuerSchluessel() }))]);
    const laender = new Set(objekte.map(bundeslandVon));
    const hinweise = [...r.hinweise];
    if (laender.size > 1) hinweise.push("Die Objekte liegen in verschiedenen Bundesländern; der Vorschlag nutzt das Land des ersten Objekts. Bitte die Grunderwerbsteuer laut Bescheid prüfen.");
    setVorschlagHinweise({ hinweise, quellen: r.quellen ?? [] });
  };

  const pruefeSchritt = (s: number): string | null => {
    if (s === 0) {
      if (!DATUM.test(v.datum)) return "Bitte den Übergang von Nutzen und Lasten eintragen.";
      if (kaufpreis === null || kaufpreis < 0) return "Bitte einen Kaufpreis eintragen (bei Erbschaft oder Schenkung 0).";
      // Ungültige Angaben nicht still verwerfen
      if (unentgeltlich && !betragGueltig(v.vorgaenger_afa_basis)) return "AfA-Bemessungsgrundlage des Rechtsvorgängers: Bitte einen Betrag eingeben, z. B. 150.000,00.";
      if (unentgeltlich && !betragGueltig(v.vorgaenger_afa_bisher)) return "Bisher abgeschrieben: Bitte einen Betrag eingeben, z. B. 12.000,00.";
    }
    if (s === 1) {
      if (!objekte.length) return "Bitte mindestens ein Objekt mit einer Einheit hinzufügen.";
      for (const [i, o] of objekte.entries()) {
        if (!o.id && (!o.name.trim() || !o.adresse.trim())) return `Objekt ${i + 1}: Name und Adresse sind nötig.`;
        if (o.einheiten.length === 0) return `${objektName(o)}: Bitte mindestens eine Einheit wählen oder anlegen.`;
        // Ungültige Eingaben nicht still verwerfen
        for (const e of o.einheiten.filter((x) => !x.id)) {
          const name = `${objektName(o)}, ${e.bezeichnung.trim() || e.typ}`;
          if (e.flaeche.trim() && (parseBetrag(e.flaeche) ?? -1) < 0) return `${name}: Fläche als Zahl, z. B. 62,5.`;
          if (zimmerParsen(e.zimmer) === "fehler") return `${name}: ${ZIMMER_FEHLER}.`;
        }
      }
    }
    if (s === 2 && eigentumEinheiten.length) {
      for (const [i, x] of eigentum.entries()) {
        if (!x.eigentuemer && !x.name.trim() && x.anteil === "1" && eigentum.length === 1) continue; // Schritt übersprungen
        if (!x.eigentuemer || (x.eigentuemer === "neu" && !x.name.trim())) return `Eigentümer ${i + 1}: Bitte wählen oder einen Namen eintragen.`;
        if (!/^\s*\d+\s*(\/\s*\d+\s*)?$/.test(x.anteil)) return `Eigentümer ${i + 1}: Anteil als Bruch, z. B. 1/2.`;
        if (!x.alle && !eigentumEinheiten.some((e) => x.einheiten.includes(`einheit-${e.id}`))) {
          return `Eigentümer ${i + 1}: Bitte mindestens eine bearbeitbare Einheit wählen.`;
        }
      }
    }
    if (s === 3) return positionenFuerApi(positionen).fehler;
    if (s === 4) {
      if (!betragGueltig(steuer.gebaeudeanteil)) return "Gebäudeanteil: Bitte einen Betrag eingeben.";
      if (!betragGueltig(steuer.afa_satz)) return "AfA-Satz: Bitte eine Zahl eingeben, z. B. 2 oder 2,5.";
      if (steuer.baujahr.trim() && !/^\d{4}$/.test(steuer.baujahr.trim())) return "Baujahr: Bitte vierstellig eingeben, z. B. 1965.";
      for (const [i, d] of neueDarlehen.entries()) {
        if (!objekte[d.objekt]?.id) return "Bitte das Objekt des Darlehens zuerst im Schritt Objekte und Einheiten speichern.";
        if (!d.werte.kreditgeber.trim()) return `Neues Darlehen ${i + 1}: Kreditgeber fehlt.`;
        if (!(parseBetrag(d.werte.ursprungsbetrag) ?? 0)) return `Neues Darlehen ${i + 1}: Darlehensbetrag fehlt.`;
        const gewaehlt = kaufEinheiten.filter((e) => einheitIds(d.werte).includes(e.id));
        if (objekte.length > 1 && !gewaehlt.length) return `Neues Darlehen ${i + 1}: Bitte mindestens eine finanzierte Einheit wählen.`;
        if (new Set(gewaehlt.map((e) => e.immobilie_id)).size > 1 && gewaehlt.some((e) => !e.kaufpreisanteil)) {
          return `Neues Darlehen ${i + 1}: Für Einheiten aus mehreren Objekten bitte zuerst im Schritt Objekte und Einheiten die Kaufpreisanteile eintragen. Danach teilt Vermetris das Darlehen auf.`;
        }
      }
    }
    return null;
  };

  const vertragFuerApi = () => ({
    art: v.art as Schemas["ErwerbBase"]["art"], bezeichnung: v.bezeichnung.trim() || null,
    vertragsdatum: v.vertragsdatum || null, datum: v.datum, datum_vorlaeufig: v.datum_vorlaeufig,
    mieten_ab: v.mieten_ab || null, lasten_ab: v.lasten_ab || null, kaufpreis: kaufpreis ?? 0, notiz: v.notiz.trim() || null,
    vorgaenger_afa_basis: unentgeltlich ? parseBetrag(v.vorgaenger_afa_basis) : null,
    vorgaenger_afa_bisher: unentgeltlich ? parseBetrag(v.vorgaenger_afa_bisher) : null,
    vorgaenger_anschaffung_am: unentgeltlich ? v.vorgaenger_anschaffung_am || null : null,
  });

  const objekteFuerApi = () => objekte.map((o) => ({
    ...(o.id ? { id: o.id } : { name: o.name.trim(), adresse: o.adresse.trim(), bundesland: o.bundesland || null }),
    einheiten: o.einheiten.map((e) => ({
      ...(e.id ? { id: e.id } : { typ: e.typ, bezeichnung: e.bezeichnung.trim() || null, flaeche: parseBetrag(e.flaeche), zimmeranzahl: zimmerParsen(e.zimmer) as number | null }),
      kaufpreisanteil: parseBetrag(e.anteil),
    })),
  }));

  const schrittSpeichern = async (ziel: ZielNachSpeichern) => {
    if (sperre.current) return;
    const f = pruefeSchritt(schritt);
    setFehler(f);
    setMeldung("");
    if (f) return;
    if (!stand && schritt === 0) {
      setSchritt(1);
      return;
    }
    sperre.current = true;
    setLaedt(true);
    try {
      if (!stand) {
        const vertragFehler = pruefeSchritt(0);
        if (vertragFehler) {
          setSchritt(0);
          setFehler(vertragFehler);
          return;
        }
        const erwerb = await speichern.mutateAsync({ anfrage_id: anfrage, erwerb: vertragFuerApi(), objekte: objekteFuerApi() });
        if (eigentum.some((x) => x.eigentuemer) || positionen.length || darlehen.length || neueDarlehen.length || Object.values(steuer).some(Boolean)) {
          // Ältere Browserentwürfe konnten bereits Eingaben aus späteren Schritten enthalten.
          const neu = await erwerbAssistentLaden(erwerb.id);
          const grundlage = neuerEntwurf(undefined, neu);
          const schluessel = schluesselUebernehmen(objekte, grundlage.objekte);
          erwerbsentwurfSichern(benutzername, {
            ...grundlage, schritt: 2, positionen, vorschlagHinweise, steuer, darlehen,
            eigentum: eigentum.map((x) => ({ ...x, einheiten: x.einheiten.flatMap((id) => schluessel.einheiten.get(id) ?? []) })),
            neueDarlehen: neueDarlehen.map((d) => ({ ...d, objekt: schluessel.objektIndizes[d.objekt] })),
          });
        } else {
          erwerbsentwurfEntfernen();
        }
        navigate(ziel === "objekt" ? `/objekte/${erwerb.immobilie_ids[0]}#block-erwerbe-titel` : `/erwerbe/${erwerb.id}/assistent?schritt=3`, { replace: true });
        return;
      }

      const id = stand.erwerb.id;
      if (schritt === 0) await aendern.mutateAsync({ id, body: vertragFuerApi() });
      if (schritt === 1) await aendern.mutateAsync({ id, body: {
        objekte: objekteFuerApi(),
        basis_einheit_ids: einheitenEntwurf.flatMap((e) => e.gespeichert && e.id ? [e.id] : []),
      } });
      if (schritt === 2 && eigentumEinheiten.length) await eigentumSpeichern.mutateAsync({ id, body: {
        einheit_ids: eigentumEinheiten.map((e) => e.id),
        anteile: eigentum.filter((x) => x.eigentuemer).map((x) => ({
          ...(x.eigentuemer === "neu" ? { neuer_name: x.name.trim() } : { eigentuemer_id: Number(x.eigentuemer) }),
          anteil: x.anteil,
          einheit_ids: eigentumEinheiten.filter((e) => x.alle || x.einheiten.includes(`einheit-${e.id}`)).map((e) => e.id),
        })),
      } });
      if (schritt === 3) {
        const bisher = stand.erwerb.nebenkosten_positionen ?? [];
        await aendern.mutateAsync({ id, body: {
          nebenkosten_positionen: positionenFuerApi(positionen).werte.map((p) => ({
            ...p, darlehen_neu_index: null,
            darlehen_id: p.steuer === "finanzierung" ? bisher.find((alt) => alt.id === p.id)?.darlehen_id ?? null : null,
          })),
        } });
      }
      if (schritt === 4) {
        const gebaeudeanteil = parseBetrag(steuer.gebaeudeanteil);
        await aendern.mutateAsync({ id, body: {
          gebaeudeanteil, gebaeudeanteil_methode: gebaeudeanteil === null ? null : stand.erwerb.gebaeudeanteil_methode ?? "frei",
          afa_satz: parseBetrag(steuer.afa_satz), afa_beginn: steuer.afa_beginn || null, baujahr: steuer.baujahr.trim() ? Number(steuer.baujahr.trim()) : null,
        } });
        await finanzierungSpeichern.mutateAsync({ id, body: {
          darlehen_ids: darlehen,
          darlehen_neu: neueDarlehen.map((d) => ({
            ...darlehenBody(d.werte), ...darlehenZuordnung(d), erwerb_id: id, anfrage_id: d.schluessel,
          })),
          zuordnungen: positionen.flatMap((p) => p.id && (
            p.darlehen_neu_index !== null || p.darlehen_id !== (stand.erwerb.nebenkosten_positionen?.find((alt) => alt.id === p.id)?.darlehen_id ?? null)
          ) ? [{ id: p.id, darlehen_id: p.darlehen_id, darlehen_neu_index: p.darlehen_neu_index }] : []),
        } });
      }
      const neu = await erwerbAssistentLaden(id);
      qc.setQueryData(erwerbAssistentSchluessel(id), neu);
      const grundlage = neuerEntwurf(undefined, neu);
      setStart(grundlage);
      if (schritt === 0) setV(grundlage.v);
      if (schritt === 1) {
        const schluessel = schluesselUebernehmen(objekte, grundlage.objekte);
        setObjekte(grundlage.objekte);
        setEigentum(eigentum.map((x) => ({ ...x, einheiten: x.einheiten.flatMap((id) => schluessel.einheiten.get(id) ?? []) })));
        setNeueDarlehen(neueDarlehen.map((d) => ({ ...d, objekt: schluessel.objektIndizes[d.objekt] })));
      }
      if (schritt === 2) setEigentum(grundlage.eigentum);
      if (schritt === 3) {
        const neuePositionen = positionen.filter((p) => !p.id);
        setPositionen(grundlage.positionen.map((p) => {
          const entwurfPosition = positionen.find((alt) => alt.id === p.id)
            ?? (stand.erwerb.nebenkosten_positionen?.some((alt) => alt.id === p.id) ? undefined : neuePositionen.shift());
          return p.steuer === "finanzierung" && entwurfPosition
            ? { ...p, darlehen_id: entwurfPosition.darlehen_id, darlehen_neu_index: entwurfPosition.darlehen_neu_index }
            : p;
        }));
        setVorschlagHinweise(null);
      }
      if (schritt === 4) {
        setPositionen(positionen.map((p) => {
          const gespeichert = grundlage.positionen.find((alt) => alt.id === p.id);
          return p.id
            ? { ...p, darlehen_id: gespeichert?.darlehen_id ?? null, darlehen_neu_index: null }
            : { ...p, darlehen_neu_index: null };
        }));
        setSteuer(grundlage.steuer);
        setDarlehen(grundlage.darlehen);
        setNeueDarlehen([]);
        setUmgehaengt(null);
      }
      if (ziel === "weiter") setSchritt(schritt + 1);
      else setMeldung("Schritt gespeichert.");
    } catch (error) {
      setFehler(error instanceof Error ? error.message : "Speichern fehlgeschlagen.");
    } finally {
      sperre.current = false;
      setLaedt(false);
    }
  };

  const summeNk = useMemo(() => anschaffungsnebenkosten(positionen), [positionen]);
  if (immobilien.isPending || einheitenAlle.isPending) return <Panel><Laden /></Panel>;

  const kopf = (
    <SeitenKopf
      zurueck={<Link to={erwerbId ? `/erwerbe/${erwerbId}` : "/erwerbe"} className="text-[13px] text-muted no-underline hover:text-ink">{erwerbId ? "← Zum Erwerb" : "← Erwerbe"}</Link>}
      titel="Erwerb erfassen"
      unter={stand ? stand.erwerb.bezeichnung || "Gespeicherten Erwerb vervollständigen"
        : "Vertrag, Objekte und Einheiten zuerst anlegen. Weitere Angaben kannst du später ergänzen."}
    />
  );
  if (entwurf) return (
    <>
      {kopf}
      <Panel titel="Erwerbsentwurf">
        <div className="flex flex-col gap-3 px-4 pb-4">
          <p className="m-0 text-sm">In diesem Tab ist ein ungespeicherter Entwurf vorhanden.</p>
          <div className="flex gap-2">
            <Button onClick={entwurfFortsetzen}>Fortsetzen</Button>
            <Button variante="leise" onClick={() => {
              erwerbsentwurfEntfernen();
              setEntwurf(null);
            }}>Verwerfen</Button>
          </div>
        </div>
      </Panel>
    </>
  );

  return (
    <>
      {kopf}
      <ol aria-label="Schritte" className="m-0 flex list-none flex-wrap gap-2 p-0">
        {SCHRITTE.map((t, i) => (
          <li key={t}>
            <button type="button" aria-current={i === schritt ? "step" : undefined} disabled={laedt || (!stand && i > schritt)} onClick={() => setSchritt(i)}
              className={`rounded-full border px-3 py-1 text-[13px] ${i === schritt ? "border-accent bg-sel text-ink" : "border-line text-muted"} disabled:opacity-50`}>
              {i + 1}. {t}
            </button>
          </li>
        ))}
      </ol>

      <Panel titel={SCHRITTE[schritt]}>
        <div className="flex flex-col gap-4 px-4 pb-4">
          {schritt === 0 ? (
            <div className="flex flex-col gap-3">
              <div className="grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3">
                <Feld label="Art des Erwerbs"><Auswahl value={v.art} onChange={(e) => setV({ ...v, art: e.target.value as typeof v.art })}>{ERWERB_ARTEN.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</Auswahl></Feld>
                <Feld label="Bezeichnung" hinweis="optional, z. B. Kauf WE 3"><Eingabe value={v.bezeichnung} onChange={(e) => setV({ ...v, bezeichnung: e.target.value })} /></Feld>
                <Feld label="Vertragsdatum (Beurkundung)" hinweis="optional"><Eingabe type="date" value={v.vertragsdatum} onChange={(e) => setV({ ...v, vertragsdatum: e.target.value })} /></Feld>
                <Feld label="Übergang (Nutzen und Lasten)" hinweis="Stichtag für Eigentum, Mieten und AfA"><Eingabe type="date" value={v.datum} onChange={(e) => setV({ ...v, datum: e.target.value })} /></Feld>
                <Feld label={v.art === "neubau" ? "Herstellungskosten (€)" : "Kaufpreis (€)"} hinweis={unentgeltlich ? "bei Erbschaft oder Schenkung 0" : undefined}>
                  <BetragEingabe value={v.kaufpreis} onChange={(e) => setV({ ...v, kaufpreis: e.target.value })} placeholder="0,00" />
                </Feld>
              </div>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={v.datum_vorlaeufig} onChange={(e) => setV({ ...v, datum_vorlaeufig: e.target.checked })} />
                Übergang noch nicht sicher (voraussichtlich)
              </label>
              {erwerbId && <DokumenteBereich typ="erwerb" id={erwerbId}
                titel={v.art === "kauf" ? "Kaufvertrag und Unterlagen" : "Unterlagen zum Erwerb"}
                vorschlagKategorie={v.art === "kauf" ? "kaufvertrag" : "sonstiges"} />}
              <details className="text-sm">
                <summary className="cursor-pointer text-[13px] text-muted">Abweichungen laut Notarvertrag</summary>
                <div className="mt-2 grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3">
                  <Feld label="Mieten stehen zu ab" hinweis="leer = Übergang"><Eingabe type="date" value={v.mieten_ab} onChange={(e) => setV({ ...v, mieten_ab: e.target.value })} /></Feld>
                  <Feld label="Lasten und Kosten trägt ab" hinweis="leer = Übergang"><Eingabe type="date" value={v.lasten_ab} onChange={(e) => setV({ ...v, lasten_ab: e.target.value })} /></Feld>
                </div>
              </details>
              {unentgeltlich ? (
                <fieldset className="m-0 grid grid-cols-[repeat(auto-fit,minmax(220px,1fr))] gap-3 border-0 p-0">
                  <legend className="mb-1 text-[12.5px] text-muted">Werte des Rechtsvorgängers – für die Fortführung der AfA (Vorschlag, bitte mit Steuerberatung prüfen)</legend>
                  <Feld label="AfA-Bemessungsgrundlage des Rechtsvorgängers (€)"><BetragEingabe value={v.vorgaenger_afa_basis} onChange={(e) => setV({ ...v, vorgaenger_afa_basis: e.target.value })} placeholder="optional" /></Feld>
                  <Feld label="Bisher abgeschrieben (€)"><BetragEingabe value={v.vorgaenger_afa_bisher} onChange={(e) => setV({ ...v, vorgaenger_afa_bisher: e.target.value })} placeholder="optional" /></Feld>
                  <Feld label="Angeschafft vom Rechtsvorgänger am"><Eingabe type="date" value={v.vorgaenger_anschaffung_am} onChange={(e) => setV({ ...v, vorgaenger_anschaffung_am: e.target.value })} /></Feld>
                </fieldset>
              ) : null}
            </div>
          ) : null}

          {schritt === 1 ? (
            <div className="flex flex-col gap-3">
              {stand && <Hinweis art="info">Hier kannst du Einheiten ergänzen. Bereits zugeordnete Einheiten verwaltest du auf der Objektseite.</Hinweis>}
              {objekte.map((o, oi) => {
                const vorhanden = stand?.objekte.some((bestand) => bestand.id === o.id);
                const vorhandene = (einheitenAlle.data ?? []).filter((e) => e.immobilie_id === o.id);
                return (
                  <div key={o.schluessel} role="group" aria-label={`Objekt ${oi + 1}`} className="flex flex-col gap-2 rounded-lg border border-line-soft p-3">
                    <div className="flex flex-wrap items-end gap-2">
                      <Feld label={`Objekt ${oi + 1}`}>
                        <Auswahl value={o.id ?? ""} disabled={vorhanden} onChange={(e) => objektAendern(o.schluessel, { id: e.target.value ? Number(e.target.value) : undefined, einheiten: e.target.value ? [] : [neueEinheit()] })}>
                          <option value="">Neues Objekt anlegen</option>
                          {(immobilien.data ?? []).filter((i) => i.id === o.id || !objekte.some((x) => x.id === i.id)).map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
                        </Auswahl>
                      </Feld>
                      {objekte.length > 1 && !vorhanden ? <Button groesse="klein" variante="leise" onClick={() => setObjekte(objekte.filter((x) => x.schluessel !== o.schluessel))}>Objekt entfernen</Button> : null}
                    </div>
                    {!o.id ? (
                      <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-2">
                        <Feld label="Name"><Eingabe value={o.name} onChange={(e) => objektAendern(o.schluessel, { name: e.target.value })} placeholder="z. B. Lindenhof 12" /></Feld>
                        <Feld label="Adresse"><Eingabe value={o.adresse} onChange={(e) => objektAendern(o.schluessel, { adresse: e.target.value })} placeholder="Straße, PLZ Ort" /></Feld>
                        <Feld label="Bundesland" hinweis="für Grunderwerbsteuer und Feiertage">
                          <Auswahl value={o.bundesland} onChange={(e) => objektAendern(o.schluessel, { bundesland: e.target.value })}>
                            <option value="">nicht angegeben</option>
                            {BUNDESLAENDER.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
                          </Auswahl>
                        </Feld>
                      </div>
                    ) : vorhandene.length ? (
                      <fieldset className="m-0 flex flex-wrap gap-x-4 gap-y-1 border-0 p-0">
                        <legend className="mb-1 text-[12.5px] text-muted">Vorhandene Einheiten, die zu diesem Erwerb gehören</legend>
                        {vorhandene.map((e) => {
                          const gewaehlt = o.einheiten.some((x) => x.id === e.id);
                          return (
                            <label key={e.id} className="flex items-center gap-1.5 text-sm">
                              <input type="checkbox" disabled={!!e.erwerb_id} checked={gewaehlt}
                                onChange={() => objektAendern(o.schluessel, { einheiten: gewaehlt ? o.einheiten.filter((x) => x.id !== e.id) : [...o.einheiten, { ...neueEinheit(), id: e.id }] })} />
                              {einheitName(e)}{e.erwerb_id && e.erwerb_id !== erwerbId ? <span className="text-[12px] text-muted"> · gehört zu einem anderen Erwerb</span> : null}
                            </label>
                          );
                        })}
                      </fieldset>
                    ) : <span className="text-[13px] text-muted">Dieses Objekt hat noch keine Einheiten.</span>}
                    {o.einheiten.filter((e) => !e.id).map((e) => (
                      <div key={e.schluessel} role="group" aria-label={`Neue Einheit in Objekt ${oi + 1}`} className="flex flex-wrap items-end gap-2 border-t border-line-soft pt-2">
                        <Feld label="Typ"><Auswahl value={e.typ} onChange={(x) => einheitAendern(o.schluessel, e.schluessel, { typ: x.target.value })}>{EINHEIT_TYPEN.map((t) => <option key={t}>{t}</option>)}</Auswahl></Feld>
                        <Feld label="Bezeichnung"><Eingabe value={e.bezeichnung} onChange={(x) => einheitAendern(o.schluessel, e.schluessel, { bezeichnung: x.target.value })} placeholder="z. B. WE 3" className="w-36" /></Feld>
                        <Feld label="Fläche (m²)"><BetragEingabe value={e.flaeche} onChange={(x) => einheitAendern(o.schluessel, e.schluessel, { flaeche: x.target.value })} placeholder="optional" className="w-24" /></Feld>
                        <Feld label="Zimmer"><Eingabe value={e.zimmer} onChange={(x) => einheitAendern(o.schluessel, e.schluessel, { zimmer: x.target.value })} inputMode="decimal" placeholder="optional" className="w-20" /></Feld>
                        <Button groesse="klein" variante="leise" onClick={() => objektAendern(o.schluessel, { einheiten: o.einheiten.filter((x) => x.schluessel !== e.schluessel) })}>Entfernen</Button>
                      </div>
                    ))}
                    <Button groesse="klein" className="self-start" onClick={() => objektAendern(o.schluessel, { einheiten: [...o.einheiten, neueEinheit()] })}>Neue Einheit</Button>
                  </div>
                );
              })}
              <Button className="self-start" onClick={() => setObjekte([...objekte, neuesObjekt()])}>Weiteres Objekt</Button>
              {einheitenEntwurf.length > 1 ? (
                <fieldset className="m-0 flex flex-col gap-2 border-0 p-0" aria-label="Kaufpreisanteile">
                  <legend className="mb-1 text-[12.5px] text-muted">Kaufpreisanteile je Einheit {mehrereObjekte ? "(nötig bei mehreren Objekten)" : "(optional)"}</legend>
                  {objekte.flatMap((o) => o.einheiten.map((e) => (
                    <label key={e.schluessel} className="flex items-center justify-between gap-2 text-sm">
                      <span>{objektName(o)} · {einheitText(e)}</span>
                      <BetragEingabe aria-label={`Kaufpreisanteil ${einheitText(e)}`} value={e.anteil} onChange={(x) => einheitAendern(o.schluessel, e.schluessel, { anteil: x.target.value })} className="w-36" placeholder="0,00" />
                    </label>
                  )))}
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                    <Button groesse="klein" variante="leise" onClick={nachFlaeche}>Nach Fläche verteilen</Button>
                    <span className={kaufpreis !== null && Math.abs(anteileSumme - kaufpreis) > 0.004 && anteileSumme > 0 ? "text-warn" : "text-muted"}>
                      Summe {formatEUR(anteileSumme)} von {formatEUR(kaufpreis ?? 0)}
                    </span>
                  </div>
                  <span className="text-[12.5px] text-muted">Wurde im Vertrag ein fester Betrag vereinbart, etwa für einen Stellplatz auf einem anderen Flurstück, trage die Anteile laut Vertrag ein; die Verteilung nach Fläche ist nur ein Vorschlag.</span>
                </fieldset>
              ) : null}
            </div>
          ) : null}

          {schritt === 2 ? (
            <div className="flex flex-col gap-3">
              <p className="m-0 text-[13px] text-muted">Wem gehören die Einheiten ab dem Übergang? Anteile als Bruch, z. B. 1/2. Du kannst den Schritt auch überspringen und das Eigentum später je Einheit erfassen.</p>
              {anderesEigentum.length > 0 && <ul aria-label="Weitere gespeicherte Anteile" className="m-0 list-disc pl-5 text-sm">
                {anderesEigentum.map((a) => <li key={a.id}>
                  {eigentuemerListe.data?.find((p) => p.id === a.eigentuemer_id)?.name ?? `Eigentümer ${a.eigentuemer_id}`} · {a.anteil} · {einheitName(stand?.einheiten.find((e) => e.id === a.einheit_id))}
                </li>)}
              </ul>}
              {eigentumGesperrt.size > 0 && <Hinweis art="info">Einheiten mit späterer Eigentumshistorie bearbeitest du auf der Objektseite.</Hinweis>}
              {eigentumEinheiten.length > 0 && eigentum.map((x, i) => (
                <div key={x.schluessel} role="group" aria-label={`Eigentümer ${i + 1}`} className="flex flex-col gap-2 rounded-lg border border-line-soft p-3">
                  <div className="flex flex-wrap items-end gap-2">
                    <Feld label="Eigentümer">
                      <Auswahl value={x.eigentuemer} onChange={(e) => eigentumAendern(x.schluessel, { eigentuemer: e.target.value })}>
                        <option value="">Bitte wählen</option>
                        {eigentuemerListe.data?.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
                        <option value="neu">Neuer Eigentümer …</option>
                      </Auswahl>
                    </Feld>
                    {x.eigentuemer === "neu" ? <Feld label="Name"><Eingabe value={x.name} onChange={(e) => eigentumAendern(x.schluessel, { name: e.target.value })} className="w-44" /></Feld> : null}
                    <Feld label="Anteil" hinweis="1 = allein"><Eingabe value={x.anteil} onChange={(e) => eigentumAendern(x.schluessel, { anteil: e.target.value })} className="w-24" /></Feld>
                    {(eigentum.length > 1 || x.eigentuemer) && <Button groesse="klein" variante="leise" onClick={() => setEigentum(
                      eigentum.length === 1 ? standEigentum() : eigentum.filter((y) => y.schluessel !== x.schluessel)
                    )}>Entfernen</Button>}
                  </div>
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={x.alle} onChange={() => eigentumAendern(x.schluessel, { alle: !x.alle, einheiten: eigentumEinheiten.map((e) => `einheit-${e.id}`) })} /> {eigentumGesperrt.size ? "für alle bearbeitbaren Einheiten" : "für alle Einheiten dieses Erwerbs"}
                  </label>
                  {!x.alle ? (
                    <div className="flex flex-wrap gap-x-4 gap-y-1 pl-6">
                      {eigentumEinheiten.map((e) => {
                        const schluessel = `einheit-${e.id}`;
                        return (
                          <label key={schluessel} className="flex items-center gap-1.5 text-sm">
                            <input type="checkbox" checked={x.einheiten.includes(schluessel)}
                              onChange={() => eigentumAendern(x.schluessel, { einheiten: x.einheiten.includes(schluessel) ? x.einheiten.filter((s) => s !== schluessel) : [...x.einheiten, schluessel] })} />
                            {einheitName(e)}
                          </label>
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              ))}
              {eigentumEinheiten.length > 0 && <Button className="self-start" onClick={() => setEigentum([...eigentum, neuerEigentuemer()])}>Weiterer Eigentümer</Button>}
            </div>
          ) : null}

          {schritt === 3 ? (
            <div className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <Button onClick={() => void vorschlaegeHolen()} disabled={vorschlag.isPending || kaufpreis === null}>Vorschläge übernehmen</Button>
                <span className="text-[13px] text-muted">Grunderwerbsteuer nach Bundesland und Datum, Notar und Grundbuch als Schätzung. Alles bleibt änderbar.</span>
              </div>
              {vorschlagHinweise ? (
                <Hinweis art="info">
                  {vorschlagHinweise.hinweise.join(" ")}
                  {vorschlagHinweise.quellen.length ? <span className="block text-[12px] text-muted">Quellen der Steuersätze: {vorschlagHinweise.quellen.join("; ")}</span> : null}
                </Hinweis>
              ) : null}
              {vorschlag.isError ? <Hinweis art="fehler">{vorschlag.error.message}</Hinweis> : null}
              <NebenkostenEditor positionen={positionen} setPositionen={(ps) => setPositionen(zuordnungBereinigen(ps))} kaufpreis={kaufpreis} belege={stand ? dokumente.data ?? [] : null} erwerbId={stand?.erwerb.id}
                darlehenHinweis="Die Zuordnung zu einem Darlehen erfolgt im nächsten Schritt „Steuer und Darlehen“." />
            </div>
          ) : null}

          {schritt === 4 ? (
            <div className="flex flex-col gap-3">
              <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-3">
                <Feld label="Gebäudeanteil (%)" hinweis="optional; Details später am Erwerb"><BetragEingabe value={steuer.gebaeudeanteil} onChange={(e) => setSteuer({ ...steuer, gebaeudeanteil: e.target.value })} /></Feld>
                <Feld label="AfA-Satz (%)" hinweis="optional"><BetragEingabe value={steuer.afa_satz} onChange={(e) => setSteuer({ ...steuer, afa_satz: e.target.value })} /></Feld>
                <Feld label="AfA-Beginn" hinweis="leer = Übergang"><Eingabe type="date" value={steuer.afa_beginn} onChange={(e) => setSteuer({ ...steuer, afa_beginn: e.target.value })} /></Feld>
                <Feld label="Baujahr" hinweis="optional"><Eingabe inputMode="numeric" value={steuer.baujahr} onChange={(e) => setSteuer({ ...steuer, baujahr: e.target.value })} /></Feld>
              </div>
              <fieldset className="m-0 flex flex-col gap-1 border-0 p-0">
                <legend className="mb-1 text-[12.5px] text-muted">Darlehen, die diesen Erwerb finanzieren</legend>
                {passendeDarlehen.length ? passendeDarlehen.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={darlehen.includes(d.id)} onChange={() => darlehenUmschalten(d.id)} />
                    {d.kreditgeber} · {formatEUR(d.ursprungsbetrag)}{d.erwerb_id && d.erwerb_id !== erwerbId ? <span className="text-[12px] text-muted"> · bisher einem anderen Erwerb zugeordnet</span> : null}
                  </label>
                )) : <span className="text-[13px] text-muted">Keine vorhandenen Darlehen bei den gewählten Objekten.</span>}
              </fieldset>
              <p className="m-0 text-[12.5px] text-muted">Finanzierungskosten werden im Schritt „Nebenkosten“ erfasst und hier nur einem Darlehen zugeordnet. Sie zählen nicht zu den Anschaffungskosten.</p>
              {darlehen.map((id) => {
                const d = passendeDarlehen.find((x) => x.id === id);
                if (!d) return null;
                return (
                  <div key={id} role="group" aria-label={`Darlehen ${d.kreditgeber}`} className="flex flex-col gap-2 rounded-lg border border-line-soft p-3">
                    <span className="text-sm font-semibold">{d.kreditgeber} · {formatEUR(d.ursprungsbetrag)}</span>
                    <Zuordnungsliste titel="Finanzierungskosten diesem Darlehen zuordnen" positionen={positionen}
                      ziel={{ darlehenId: id, neuIndex: null }} zuordnen={zuordnen} nachNebenkosten={() => setSchritt(3)} />
                  </div>
                );
              })}
              {neueDarlehen.map((d, i) => (
                <div key={d.schluessel} role="group" aria-label={`Neues Darlehen ${i + 1}`} className="flex flex-col gap-3 rounded-lg border border-line-soft p-3">
                  <div className="flex flex-wrap items-end justify-between gap-2">
                    <span className="text-sm font-semibold">Neues Darlehen {i + 1}</span>
                    <Button groesse="klein" variante="leise" onClick={() => neuesDarlehenEntfernen(d.schluessel)}>Entfernen</Button>
                  </div>
                  <Konditionen w={d.werte} setW={(w) => darlehenAendern(d.schluessel, { werte: w })} objektWaehlbar={false} ohneErwerb />
                  {objekte.length > 1 ? (
                    <EinheitenWahl gewaehlt={einheitIds(d.werte)}
                      gruppen={objekte.map((o) => ({ objekt: objektName(o), einheiten: o.einheiten.flatMap((e): [number, string][] => (e.id ? [[e.id, einheitText(e)]] : [])) }))}
                      setze={(ids) => darlehenAendern(d.schluessel, { werte: { ...d.werte, einheit_ids: ids.join(",") } })} />
                  ) : null}
                  <Zuordnungsliste titel="Finanzierungskosten diesem Darlehen zuordnen" positionen={positionen}
                    ziel={{ darlehenId: null, neuIndex: i }} zuordnen={zuordnen} nachNebenkosten={() => setSchritt(3)} />
                </div>
              ))}
              <Button className="self-start" onClick={() => setNeueDarlehen([...neueDarlehen, neuesDarlehen()])}>
                Neues Darlehen anlegen
              </Button>
              {umgehaengt ? <Hinweis art="info">{umgehaengt}</Hinweis> : null}
            </div>
          ) : null}

          {schritt === 5 ? (
            <dl className="m-0 grid grid-cols-[minmax(160px,auto)_1fr] gap-x-4 gap-y-1.5 text-sm" aria-label="Zusammenfassung">
              <dt className="text-muted">Erwerb</dt>
              <dd className="m-0">{ERWERB_ARTEN.find(([k]) => k === v.art)?.[1]} · Übergang {v.datum} · {formatEUR(kaufpreis ?? 0)}</dd>
              <dt className="text-muted">Objekte und Einheiten</dt>
              <dd className="m-0">{objekte.map((o) => `${objektName(o)}: ${o.einheiten.map(einheitText).join(", ")}`).join(" · ")}</dd>
              <dt className="text-muted">Eigentümer</dt>
              <dd className="m-0">{eigentum.filter((x) => x.eigentuemer).map((x) => `${x.eigentuemer === "neu" ? x.name : eigentuemerListe.data?.find((e) => String(e.id) === x.eigentuemer)?.name} ${x.anteil}${x.alle ? "" : " (einzelne Einheiten)"}`).join(" · ") || "später erfassen"}</dd>
              <dt className="text-muted">Nebenkosten</dt>
              <dd className="m-0">{positionen.length ? `${positionen.map((p) => nkText(p.art)).join(", ")} · Anschaffungsnebenkosten ${formatEUR(summeNk)}` : "keine erfasst"}</dd>
              <dt className="text-muted">Darlehen</dt>
              <dd className="m-0">{[darlehen.length ? `${darlehen.length} vorhandene zugeordnet` : "", ...neueDarlehen.map((d) => `neu: ${d.werte.kreditgeber} ${formatEUR(parseBetrag(d.werte.ursprungsbetrag) ?? 0)}`)].filter(Boolean).join(" · ") || "keine"}</dd>
              <dt className="text-muted">Finanzierungskosten je Darlehen</dt>
              <dd className="m-0 flex flex-col gap-1">
                {darlehenMarker.length === 0 ? <span>keine Darlehen</span> : darlehenMarker.map((m) => {
                  const ps = finanzierungPositionen.filter((p) =>
                    (m.ziel.darlehenId !== null && p.darlehen_id === m.ziel.darlehenId) || (m.ziel.neuIndex !== null && p.darlehen_neu_index === m.ziel.neuIndex));
                  return (
                    <span key={m.key}>
                      {m.name}: {ps.length ? `${ps.map((p) => `${nkText(p.art)}${p.bezeichnung ? ` (${p.bezeichnung})` : ""} ${formatEUR(parseBetrag(p.betrag) ?? 0)}`).join(", ")} · Summe ${formatEUR(summePositionen(ps))}` : "keine zugeordnet"}
                    </span>
                  );
                })}
                {(() => {
                  const offen = finanzierungPositionen.filter((p) => p.darlehen_id === null && p.darlehen_neu_index === null);
                  return offen.length ? (
                    <span>Nicht zugeordnet: {offen.map((p) => `${nkText(p.art)}${p.bezeichnung ? ` (${p.bezeichnung})` : ""} ${formatEUR(parseBetrag(p.betrag) ?? 0)}`).join(", ")} · Summe {formatEUR(summePositionen(offen))}</span>
                  ) : null;
                })()}
              </dd>
            </dl>
          ) : null}

          {schritt === 5 && stand && <div className="flex flex-col gap-2">
            <h2 className="m-0 text-base font-semibold">Offene Punkte</h2>
            {stand.erwerb.offene_punkte?.length ? <ul className="m-0 list-disc pl-5 text-sm">
              {stand.erwerb.offene_punkte.map((p) => <li key={p.schluessel}>
                <button type="button" className="text-accent-text underline" onClick={() => setSchritt(p.schritt - 1)}>{p.text}</button>
              </li>)}
            </ul> : <p className="m-0 text-sm">Der Erwerb ist vollständig.</p>}
          </div>}
          {fehler && <Hinweis art="fehler" titel="Nicht gespeichert">{fehler}</Hinweis>}
          {meldung && <Hinweis art="erfolg">{meldung}</Hinweis>}
          <div className="flex flex-wrap justify-between gap-2">
            <Button variante="leise" disabled={laedt} onClick={() => (schritt === 0 ? navigate("/objekte") : setSchritt(schritt - 1))}>{schritt === 0 ? "Zurück zu Objekten" : "Zurück"}</Button>
            <div className="flex flex-wrap gap-2">
              {!stand && schritt === 1 && <Button disabled={laedt} onClick={() => void schrittSpeichern("objekt")}>Erwerb anlegen und später fortsetzen</Button>}
              {stand && schritt < 5 && <Button disabled={laedt} onClick={() => void schrittSpeichern("bleiben")}>Zwischenspeichern</Button>}
              {schritt < 5 ? <Button variante="primaer" disabled={laedt} onClick={() => void schrittSpeichern("weiter")}>{laedt ? "Wird gespeichert …" : "Weiter"}</Button>
                : <Button variante="primaer" onClick={() => navigate(`/objekte/${stand?.erwerb.immobilie_ids[0] ?? ""}`)}>Erwerb abschließen</Button>}
            </div>
          </div>
        </div>
      </Panel>
    </>
  );
}
