import { Link } from "react-router-dom";
import { useObjektaenderungen } from "../api/objektaenderungen";
import { Hinweis } from "../design";

export function OffeneBestaetigungen() {
  const offene = useObjektaenderungen({ nur_eigene_bestaetigungen: true, limit: 1 });
  if (!offene.isError && !offene.data?.length) return null;
  return <Hinweis art={offene.isError ? "warnung" : "info"} titel={offene.isError
    ? "Offene Bestätigungen konnten nicht geprüft werden"
    : "Änderungen warten auf deine Bestätigung"}>
    <Link to="/aenderungen?ansicht=eigene" className="text-accent-text underline">Meine offenen Bestätigungen ansehen</Link>
  </Hinweis>;
}
