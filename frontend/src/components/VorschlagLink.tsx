import { Link } from "react-router-dom";
import { useVorschlagsoptionen } from "../api/objektaenderungen";

const link = "inline-flex min-h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised focus-visible:ring-2 focus-visible:ring-accent";

export function VorschlagLink({ objektId, darlehenId, vorgang }: { objektId: number; darlehenId?: number; vorgang?: "auszahlungen" }) {
  const { data } = useVorschlagsoptionen(objektId);
  if (!data?.berechtigt) return null;
  const erstzuordnung = vorgang === "auszahlungen" && data.altdarlehen.some((d) => d.id === darlehenId);
  if (darlehenId != null && !erstzuordnung && !data.darlehen.some((d) => d.id === darlehenId)) return null;
  if (vorgang === "auszahlungen" && !erstzuordnung && !data.vollstaendiges_eigentum) return null;
  const params = new URLSearchParams({ objekt: String(objektId) });
  if (darlehenId != null) {
    params.set("art", "finanzierung");
    params.set("darlehen", String(darlehenId));
  }
  if (vorgang) params.set("vorgang", erstzuordnung ? "erstzuordnung" : vorgang);
  return <Link className={link} to={`/aenderungen/neu?${params}`}>
    {erstzuordnung ? "Einheiten und Auszahlungen vorschlagen" : vorgang ? "Auszahlungen vorschlagen" : "Änderung vorschlagen"}
  </Link>;
}

export function FinanzierungsvorschlagLink() {
  return <Link className={link} to="/aenderungen/neu?art=finanzierung">Darlehensvorschlag erfassen</Link>;
}
