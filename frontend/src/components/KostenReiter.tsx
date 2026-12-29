import { SeitenReiter } from "./SeitenReiter";

const REITER = [
  { pfad: "/ausgaben", titel: "Ausgaben" },
  { pfad: "/ausgaben/wiederkehrend", titel: "Wiederkehrende Kosten" },
  { pfad: "/ausgaben/grundsteuer", titel: "Grundsteuer" },
  { pfad: "/instandhaltung", titel: "Instandhaltung" },
];

/** Reiter des Menüpunkts „Ausgaben“. */
export function KostenReiter() {
  return <SeitenReiter label="Kosten" reiter={REITER} />;
}
