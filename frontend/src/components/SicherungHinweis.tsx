// Hinweis auf der Übersicht, solange die Datensicherung fehlt oder Probleme meldet (23.11.2026).
import { Link } from "react-router-dom";
import { Hinweis } from "../design";
import { useSicherung } from "../api/einstellungen";

export function SicherungHinweis() {
  const st = useSicherung();
  const d = st.data;
  if (!d) return null;
  const verbunden = d.ziele.some((z) => z.aktiv && z.verbunden_am);
  const link = <Link to="/einstellungen?reiter=sicherung" className="text-accent-text underline">Einstellungen → Datensicherung</Link>;
  if (!d.passwort_vorhanden || !verbunden) {
    return <Hinweis art="warnung" titel="Datensicherung noch nicht eingerichtet">Die Daten liegen bisher nur auf diesem Gerät. Einrichten unter {link}.</Hinweis>;
  }
  if (!d.hinweise.length) return null;
  return (
    <Hinweis art="warnung" titel="Datensicherung">
      {d.hinweise.join(" ")} Details unter {link}.
    </Hinweis>
  );
}
