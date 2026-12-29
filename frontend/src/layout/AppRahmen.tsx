import { lazy, Suspense, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Fehlergrenze } from "./Fehlergrenze";
import { useDarstellung, VermetrisLogo } from "../design";
import { AbmeldenKnopf } from "../auth/Zugriff";
import { useZugriff } from "../auth/kontext";
import { useEigeneBankkonten } from "../api/bank";
import { useObjektaenderungen } from "../api/objektaenderungen";
import { OffeneBestaetigungen } from "../components/OffeneBestaetigungen";
import { Befehlspalette } from "./Befehlspalette";
import type { Befehl } from "./Befehlspalette";
import { ErfassenMenue } from "./ErfassenMenue";
import { erfassenPunkte } from "./erfassen";
import type { ErfassenArt, ErfassenPunkt } from "./erfassen";
import { Verlustschutz } from "./Verlustschutz";
import { useScrollposition } from "../lib/verlauf";
import { navigation, fussNavigation, objekteSeite, reiterSeiten } from "./navigation";
import type { NavEintrag, NavGruppe } from "./navigation";

const ErfassenDialoge = lazy(() => import("../components/ErfassenDialoge"));

const fokus = "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

function linkKlasse(schmal: boolean, aktiv: boolean) {
  return [
    "flex items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-sm no-underline transition",
    schmal ? "md:justify-center md:px-0" : "",
    // Niedrige Notebook-Fenster: enger, damit alle Menüpunkte ohne Scrollen zu sehen sind
    "md:[@media(max-height:760px)_and_(hover:hover)]:py-[5px]",
    fokus,
    aktiv ? "bg-sel font-semibold text-ink" : "text-muted hover:bg-raised hover:text-ink",
  ].join(" ");
}

const strich = { fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round", strokeLinejoin: "round" } as const;

/** Beschriftung, die in der schmalen Leiste nur für Screenreader bleibt. */
function Text({ schmal, children }: { schmal: boolean; children: ReactNode }) {
  return <span className={schmal ? "md:sr-only" : ""}>{children}</span>;
}

/** Dezente Gruppenzwischenüberschrift; auf dem Handy (waagerechte Leiste) und in der schmalen Leiste als Trennstrich. */
function GruppenKopf({ name, schmal }: { name: string; schmal: boolean }) {
  return (
    <div className={`flex items-center md:mt-3 md:first:mt-0 ${schmal ? "md:px-2" : "md:px-3"}`}>
      <span className={`text-[11px] font-semibold uppercase tracking-wider text-faint max-md:hidden ${schmal ? "md:sr-only" : ""}`}>{name}</span>
      <span aria-hidden="true" className="mx-1 h-4 self-center border-l border-line md:hidden" />
      <span aria-hidden="true" className={`hidden md:block md:h-px md:flex-1 md:bg-line ${schmal ? "" : "md:hidden"}`} />
    </div>
  );
}

/** Öffnet die Befehlspalette; sieht aus wie ein Suchfeld, damit die Suche als solche erkennbar ist. */
function SuchKnopf({ onClick, kuerzel, schmal }: { onClick: () => void; kuerzel: string; schmal: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="Suchen (Befehlspalette öffnen)"
      title={schmal ? `Suchen (${kuerzel})` : undefined}
      className={`flex h-9 items-center gap-2 rounded-lg border border-line bg-bg px-3 text-sm text-muted transition hover:text-ink ${fokus} ${schmal ? "md:justify-center md:px-0" : ""}`}
    >
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="shrink-0">
        <circle cx="7" cy="7" r="4.2" {...strich} /><path d="M10.2 10.2l3.3 3.3" {...strich} />
      </svg>
      <Text schmal={schmal}>Suchen</Text>
      <kbd className={`ml-auto hidden font-mono text-[11px] text-muted ${schmal ? "" : "md:inline"}`}>{kuerzel}</kbd>
    </button>
  );
}

/** Schmaler Griff mittig auf der Trennlinie zwischen Leiste und Inhalt (ab Tablet-Breite). */
function EinklappGriff({ schmal, onClick }: { schmal: boolean; onClick: () => void }) {
  const label = schmal ? "Navigation ausklappen" : "Navigation einklappen";
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      aria-expanded={!schmal}
      title={label}
      className={`absolute -right-3 top-1/2 z-10 hidden h-8 w-6 -translate-y-1/2 items-center justify-center rounded-full border border-line bg-side text-muted opacity-0 transition hover:bg-raised hover:text-ink focus-visible:opacity-100 [@media(hover:none)]:opacity-100 md:flex md:group-hover/leiste:opacity-100 ${fokus}`}
    >
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
        <path d={schmal ? "M4.5 2.5l3.5 3.5-3.5 3.5" : "M7.5 2.5L4 6l3.5 3.5"} {...strich} />
      </svg>
    </button>
  );
}

/** App-Rahmen: Seitenleiste mit Navigation in Gruppen und Fußzeile; darunter die Seite. */
export function AppRahmen() {
  const { thema, dichte, leiste, themaWechseln, dichteWechseln, leisteWechseln, attribute } = useDarstellung();
  const [paletteOffen, setPaletteOffen] = useState(false);
  const ort = useLocation();
  const navigate = useNavigate();
  const [erfassen, setErfassen] = useState<ErfassenArt | null>(null);
  useScrollposition();
  const mac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
  const schmal = leiste === "schmal";
  const { istAdmin } = useZugriff();
  const bankkonten = useEigeneBankkonten(!istAdmin);
  const bankSichtbar = bankkonten.isSuccess && bankkonten.data.length > 0;
  const offeneBestaetigungen = useObjektaenderungen({ nur_eigene_bestaetigungen: true, limit: 200 });
  const zaehlerOffen = offeneBestaetigungen.data?.length ?? 0;

  const gruppen: NavGruppe[] = istAdmin ? navigation : navigation
    .map((g) => ({
      ...g,
      // Für Eigentümer bleiben die Objekte Startseite und eigener Menüpunkt.
      eintraege: g.eintraege.flatMap((n) => n.pfad === "/einheiten" ? [objekteSeite, { ...n, auchAktiv: undefined }] : [n])
        .filter((n) => n.pfad === "/bank" ? bankSichtbar : ["/objekte", "/einheiten", "/mieten", "/ausgaben", "/finanzierung"].includes(n.pfad))
        .map((n) => {
          if (n.pfad === "/mieten") return { ...n, titel: "Mietauswertung", stichworte: "miete mietkonto forderung zahlungsanteil" };
          if (n.pfad === "/ausgaben") return { ...n, titel: "Ausgabenauswertung", stichworte: "ausgabe kosten zahlung" };
          if (n.pfad === "/finanzierung") return { ...n, stichworte: "finanzierung darlehen zins" };
          if (n.pfad === "/bank") return { ...n, stichworte: "bank konto buchung umsatz csv" };
          return { ...n, stichworte: n.pfad === "/objekte" ? "immobilien objekt" : "einheit wohnung stellplatz" };
        }),
    }))
    .filter((g) => g.eintraege.length > 0);

  // Eigentümer dürfen „Einstellungen“ nicht sehen (Route nur für Admins): Fußzeile, Handy-Leiste und Palette teilen die gefilterte Liste.
  const fuss = fussNavigation.filter((n) => istAdmin || n.pfad !== "/einstellungen");
  const seiten: NavEintrag[] = [
    ...gruppen.flatMap((g) => g.eintraege),
    ...(istAdmin ? reiterSeiten : []),
    ...fuss,
  ];
  const passt = (p: string) => (p === "/" ? ort.pathname === "/" : ort.pathname === p || ort.pathname.startsWith(`${p}/`));
  const aktiv = (n: NavEintrag) => passt(n.pfad) || (n.auchAktiv ?? []).some(passt);

  const befehle = useMemo<Befehl[]>(
    () => [
      ...(istAdmin ? erfassenPunkte.map((p) => ({ id: `erfassen-${p.titel}`, titel: p.befehl, hinweis: "Erfassen", stichworte: p.stichworte,
        ausfuehren: () => { if ("pfad" in p) void navigate(p.pfad); else setErfassen(p.art); } })) : []),
      { id: "thema", titel: thema === "hell" ? "Dunkles Design" : "Helles Design", hinweis: "Darstellung", stichworte: "thema farbe dunkel hell", ausfuehren: themaWechseln },
      { id: "dichte", titel: dichte === "standard" ? "Kompakte Dichte" : "Standard-Dichte", hinweis: "Darstellung", stichworte: "dichte kompakt", ausfuehren: dichteWechseln },
      { id: "leiste", titel: schmal ? "Navigation ausklappen" : "Navigation einklappen", hinweis: "Darstellung", stichworte: "seitenleiste schmal breit menü", ausfuehren: leisteWechseln },
    ],
    [istAdmin, navigate, thema, dichte, schmal, themaWechseln, dichteWechseln, leisteWechseln],
  );

  const erfassenStarten = (p: ErfassenPunkt) => { if ("pfad" in p) void navigate(p.pfad); else setErfassen(p.art); };

  // Fußzeilen-Link mit optionalem Bestätigungs-Zähler; wird in der Fußzeile (ab md) und in der waagerechten Leiste (nur mobil) gerendert.
  const fussLink = (n: NavEintrag, schmal: boolean) => (
    <Link
      key={n.pfad}
      to={n.pfad}
      className={linkKlasse(schmal, aktiv(n))}
      aria-current={aktiv(n) ? "page" : undefined}
      title={schmal ? n.titel : undefined}
    >
      {n.icon}
      <Text schmal={schmal}>{n.titel}</Text>
      {n.pfad === "/aenderungen" && zaehlerOffen > 0 ? (
        <span className={`rounded-full bg-accent/15 px-1.5 py-0.5 text-[11px] font-semibold text-accent-text ${schmal ? "md:sr-only" : ""}`} aria-label={`${zaehlerOffen} offen`}>{zaehlerOffen}</span>
      ) : null}
    </Link>
  );

  return (
    <div {...attribute} className="min-h-screen bg-bg font-sans text-ink md:flex">
      <a href="#inhalt" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2">
        Zum Inhalt springen
      </a>
      <aside
        data-leiste={leiste}
        className={`group/leiste relative z-30 border-b border-line bg-side md:sticky md:top-0 md:flex md:h-screen md:shrink-0 md:flex-col md:border-b-0 md:border-r ${schmal ? "md:w-[64px]" : "md:w-[232px]"}`}
      >
        <div className={`flex items-center gap-2.5 px-4 py-3 md:flex-col md:items-stretch md:pb-3 md:pt-4 ${schmal ? "md:px-2" : "md:px-3"}`}>
          <div className={`flex items-center md:mb-1.5 ${schmal ? "md:justify-center" : "md:px-1"}`}>
            <VermetrisLogo alt="" className={`h-8 w-auto shrink-0 ${schmal ? "md:hidden" : ""}`} />
            {schmal && <VermetrisLogo art="bildmarke" alt="" className="hidden h-8 w-8 shrink-0 md:block" />}
            <span className="sr-only">Vermetris</span>
          </div>
          <div className="ml-auto flex gap-2 md:ml-0 md:flex-col">
            <SuchKnopf schmal={schmal} kuerzel={mac ? "⌘K" : "Strg K"} onClick={() => setPaletteOffen(true)} />
            {istAdmin ? <ErfassenMenue schmal={schmal} waehlen={erfassenStarten} /> : null}
          </div>
        </div>
        <nav aria-label="Hauptnavigation" className={`flex gap-1 overflow-x-auto px-2 pb-2 md:min-h-0 md:flex-1 md:flex-col md:overflow-x-visible md:overflow-y-auto ${schmal ? "md:px-2" : "md:px-3"}`}>
          {gruppen.map((g, gi) => (
            <div key={g.name ?? `gruppe-${gi}`} role="group" aria-label={g.name ?? undefined} className="flex gap-1 md:flex-col md:gap-0">
              {g.name ? <GruppenKopf name={g.name} schmal={schmal} /> : null}
              {g.eintraege.map((n) => (
                <Link
                  key={n.pfad}
                  to={n.pfad}
                  className={linkKlasse(schmal, aktiv(n))}
                  aria-current={aktiv(n) ? "page" : undefined}
                  title={schmal ? n.titel : undefined}
                >
                  {n.icon}
                  <Text schmal={schmal}>{n.titel}</Text>
                </Link>
              ))}
            </div>
          ))}
          {/* Auf dem Handy (waagerechte Leiste) auch die Fußzeilen-Seiten, mit Trennstrich */}
          <div role="group" aria-label="Konto" className="flex gap-1 md:hidden">
            <span aria-hidden="true" className="mx-1 h-4 self-center border-l border-line" />
            {fuss.map((n) => fussLink(n, false))}
            <AbmeldenKnopf schmal={false} />
          </div>
        </nav>
        <div className={`mt-auto hidden flex-col gap-0.5 border-t border-line py-3 md:flex ${schmal ? "px-2" : "px-3"}`}>
          {fuss.map((n) => fussLink(n, schmal))}
          <AbmeldenKnopf schmal={schmal} />
        </div>
        <EinklappGriff schmal={schmal} onClick={leisteWechseln} />
      </aside>
      <main id="inhalt" className="min-w-0 flex-1 px-4 py-6 md:px-8 md:py-8">
        <div className="mx-auto flex max-w-[1240px] flex-col gap-6">
          {!istAdmin && <OffeneBestaetigungen />}
          <Fehlergrenze key={ort.pathname}>
            <Outlet />
          </Fehlergrenze>
        </div>
      </main>
      <Befehlspalette offen={paletteOffen} setOffen={setPaletteOffen} seiten={seiten} befehle={befehle} />
      {erfassen ? <Suspense fallback={null}><ErfassenDialoge art={erfassen} schliessen={() => setErfassen(null)} /></Suspense> : null}
      <Verlustschutz />
    </div>
  );
}
