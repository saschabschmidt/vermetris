import { Link } from "react-router-dom";
import { Leer, Panel } from "../design";

export default function NichtGefunden() {
  return (
    <Panel>
      <Leer titel="Seite nicht gefunden" aktion={<Link to="/" className="text-accent-text underline">Zur Startseite</Link>}>
        Diese Adresse gibt es in Vermetris nicht (mehr).
      </Leer>
    </Panel>
  );
}
