import type { ReactNode } from "react";

export type NavEintrag = {
  pfad: string;
  titel: string;
  stichworte: string;
  icon: ReactNode;
  /** Weitere Adressen, auf denen der Menüpunkt als aktiv gilt (z. B. Reiter-Seiten). */
  auchAktiv?: string[];
};

export type NavGruppe = {
  /** Gruppenname als dezente Zwischenüberschrift; fehlt, wird keine Überschrift gerendert. */
  name?: string;
  eintraege: NavEintrag[];
};

const strich = { fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round", strokeLinejoin: "round" } as const;

// Bewusst eine Funktion statt Komponente: Die Datei exportiert nur Daten.
function icon(children: ReactNode) {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" className="shrink-0">
      {children}
    </svg>
  );
}

/** Objekte stehen nicht im Hauptmenü der Verwaltung, sondern führen über Einheiten und Erwerbe; Eigentümer sehen den Punkt weiter. */
export const objekteSeite: NavEintrag = {
  pfad: "/objekte",
  titel: "Objekte",
  stichworte: "immobilien objekt einheiten bankbericht pdf",
  icon: icon(
    <>
      <path d="M2.5 15.5h13M4 15.5V7l5-3.5L14 7v8.5" {...strich} />
      <path d="M7.5 15.5v-4h3v4" {...strich} />
    </>,
  ),
};

/** Hauptnavigation in Gruppen; dieselbe Liste speist die Befehlspalette. */
export const navigation: NavGruppe[] = [
  {
    eintraege: [
      {
        pfad: "/",
        titel: "Übersicht",
        stichworte: "start startseite portfolio dashboard kennzahlen",
        icon: icon(
          <>
            <rect x="2.5" y="2.5" width="5.5" height="6" rx="1.2" {...strich} />
            <rect x="10" y="2.5" width="5.5" height="4" rx="1.2" {...strich} />
            <rect x="2.5" y="10.5" width="5.5" height="5" rx="1.2" {...strich} />
            <rect x="10" y="8.5" width="5.5" height="7" rx="1.2" {...strich} />
          </>,
        ),
      },
    ],
  },
  {
    name: "Bestand",
    eintraege: [
      {
        pfad: "/einheiten",
        titel: "Einheiten",
        stichworte: "einheit wohnung stellplatz mieter frei vermietet gekündigt",
        auchAktiv: ["/objekte"],
        icon: icon(
          <>
            <rect x="3" y="3" width="5" height="5" rx="1" {...strich} />
            <rect x="10" y="3" width="5" height="5" rx="1" {...strich} />
            <rect x="3" y="10" width="5" height="5" rx="1" {...strich} />
            <rect x="10" y="10" width="5" height="5" rx="1" {...strich} />
          </>,
        ),
      },
      {
        pfad: "/erwerbe",
        titel: "Erwerbe",
        stichworte: "erwerb kauf kaufvertrag notar nebenkosten übergang erbschaft schenkung",
        icon: icon(
          <>
            <circle cx="6" cy="6.5" r="3" {...strich} />
            <path d="M8.2 8.7l6.3 6.3M12.5 13l1.8-1.8M10.5 11l1.8-1.8" {...strich} />
          </>,
        ),
      },
      {
        pfad: "/vertraege",
        titel: "Verträge",
        stichworte: "mietvertrag mieter kondition einheit",
        icon: icon(
          <>
            <path d="M5 2.5h5.5L13.5 5.5v10h-8.5z" {...strich} />
            <path d="M10.5 2.5v3h3M7 9h4.5M7 12h4.5" {...strich} />
          </>,
        ),
      },
    ],
  },
  {
    name: "Laufend",
    eintraege: [
      {
        pfad: "/mieten",
        titel: "Mieten",
        stichworte: "miete mieteingang monat zahlung buchen offen soll ist",
        icon: icon(
          <>
            <rect x="2.5" y="3.5" width="13" height="11" rx="2" {...strich} />
            <path d="M2.5 7h13M6 10.5h3" {...strich} />
          </>,
        ),
      },
      {
        pfad: "/ausgaben",
        titel: "Ausgaben",
        stichworte: "rechnung ausgabe kosten grundsteuer versicherung hausgeld beleg",
        auchAktiv: ["/instandhaltung"],
        icon: icon(
          <>
            <path d="M4.5 2.5h9v13l-2-1.3-2.5 1.3-2.5-1.3-2 1.3z" {...strich} />
            <path d="M7 6.5h4M7 9.5h4" {...strich} />
          </>,
        ),
      },
      {
        pfad: "/bank",
        titel: "Bankumsätze",
        stichworte: "bank konto umsatz kontoauszug csv import",
        icon: icon(
          <>
            <path d="M3 7.5L9 4l6 3.5" {...strich} />
            <path d="M4.5 8.5v5M9 8.5v5M13.5 8.5v5M3 15h12" {...strich} />
          </>,
        ),
      },
    ],
  },
  {
    name: "Auswertung",
    eintraege: [
      {
        pfad: "/finanzierung",
        titel: "Finanzierung",
        stichworte: "darlehen kredit zins tilgung restschuld ltv banktabellen bankbericht zinsszenario anschlussfinanzierung",
        icon: icon(
          <>
            <path d="M3 14.5l4-4 3 2.5 5-6" {...strich} />
            <path d="M11.5 7h3.5v3.5" {...strich} />
          </>,
        ),
      },
      {
        pfad: "/steuer",
        titel: "Steuer",
        stichworte: "anlage v steuererklärung afa werbungskosten finanzamt export",
        auchAktiv: ["/steuer/beteiligte"],
        icon: icon(
          <>
            <path d="M4 2.5h6l2.5 2.5v8.5h-8.5z" {...strich} />
            <path d="M6 8h4.5M6 10.5h4.5M6 5.5h2" {...strich} />
          </>,
        ),
      },
      {
        pfad: "/szenarien",
        titel: "Szenarien",
        stichworte: "szenario prognose zukunft annahmen inflation anschlusszins leerstand überschuss cashflow vorschau",
        icon: icon(
          <>
            <path d="M2.5 12h4l8.5-7" {...strich} />
            <path d="M6.5 12L15 9.5M6.5 12l8.5 2.5" {...strich} />
          </>,
        ),
      },
    ],
  },
];

/** Fußzeile der Seitenleiste: Befehlspalette über einen Knopf, der Rest als Links. */
export const fussNavigation: NavEintrag[] = [
  {
    pfad: "/aenderungen",
    titel: "Änderungen",
    stichworte: "objektänderung bestätigung beleg vorschlag",
    icon: icon(<><path d="M5 3.5h8v11H5zM7 9l1.4 1.4L11 7.5" {...strich} /></>),
  },
  {
    pfad: "/einstellungen",
    titel: "Einstellungen",
    stichworte: "einstellungen datensicherung backup sicherung restic nextcloud webdav notfallblatt darstellung system",
    icon: icon(
      <>
        <circle cx="9" cy="9" r="2.5" {...strich} />
        <path d="M9 2.5v2M9 13.5v2M2.5 9h2M13.5 9h2M4.4 4.4l1.4 1.4M12.2 12.2l1.4 1.4M4.4 13.6l1.4-1.4M12.2 5.8l1.4-1.4" {...strich} />
      </>,
    ),
  },
  {
    pfad: "/konto",
    titel: "Mein Konto",
    stichworte: "konto passwort anmeldung sitzungen",
    icon: icon(<><circle cx="9" cy="6" r="2.7" {...strich} /><path d="M3.5 15v-1a5.5 5.5 0 0 1 11 0v1" {...strich} /></>),
  },
];

/** Seiten ohne eigenen Menüpunkt; sie bleiben in der Befehlspalette auffindbar. */
export const reiterSeiten: NavEintrag[] = [
  objekteSeite,
  {
    pfad: "/ausgaben/wiederkehrend",
    titel: "Wiederkehrende Kosten",
    stichworte: "vorlage serie regelmäßig hausgeld versicherung abo",
    icon: icon(<><path d="M14.5 9a5.5 5.5 0 1 1-1.6-3.9" {...strich} /><path d="M14.5 2.5v3h-3" {...strich} /></>),
  },
  {
    pfad: "/ausgaben/grundsteuer",
    titel: "Grundsteuer",
    stichworte: "bescheid raten gemeinde hebesatz messbetrag",
    icon: icon(<><path d="M3 8l6-5 6 5" {...strich} /><path d="M4.5 7v8h9V7M7 11h4" {...strich} /></>),
  },
  {
    pfad: "/instandhaltung",
    titel: "Instandhaltung",
    stichworte: "reparatur schaden sanierung maßnahme handwerker angebot",
    icon: icon(
      <path d="M11.5 3a3 3 0 0 0-3.6 3.9L3 11.8 5.2 14l4.9-4.9A3 3 0 0 0 14 5.5l-1.8 1.8-1.7-.4-.4-1.7z" {...strich} />,
    ),
  },
  {
    pfad: "/steuer/beteiligte",
    titel: "Steuer je Beteiligtem",
    stichworte: "q5 steuer feststellung gemeinschaft beteiligung",
    icon: icon(<><circle cx="5" cy="6" r="2" {...strich} /><circle cx="13" cy="6" r="2" {...strich} /><path d="M2 15v-3l3-2 3 2v3M10 15v-3l3-2 3 2v3" {...strich} /></>),
  },
];

/** Flache Liste aller Seiten (Hauptmenü + Fußzeile + Reiter-Seiten) für die Befehlspalette. */
export const alleSeiten: NavEintrag[] = [...navigation.flatMap((g) => g.eintraege), ...reiterSeiten, ...fussNavigation];
