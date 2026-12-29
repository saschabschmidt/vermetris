import { Link, useLocation, useNavigate } from "react-router-dom";
import { vorherigeSeite } from "../lib/verlauf";

/**
 * Rückweg über der Überschrift: führt zur Seite, von der man kam, samt Scrollposition. Ohne
 * bekannten Vorgänger (Lesezeichen, Neuladen, nach einem Formular) führt er zur übergeordneten Liste.
 */
export function ZurueckLink({ zu, titel }: { zu: string; titel: string }) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const vorher = vorherigeSeite(pathname);
  return (
    <Link
      to={vorher?.adresse ?? zu}
      className="self-start text-[13px] text-muted no-underline hover:text-ink"
      onClick={(e) => {
        if (!vorher || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        navigate(vorher.schritte);
      }}
    >
      ← {vorher?.titel ?? titel}
    </Link>
  );
}
