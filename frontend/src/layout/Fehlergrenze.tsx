// Fängt Darstellungsfehler einer Seite ab. Statt einer weißen Seite bleiben
// Navigation und Abmelden bedienbar, und die Fehlermeldung ist sichtbar,
// damit sie gemeldet werden kann. Beim Seitenwechsel wird die Grenze über
// ihren key zurückgesetzt (siehe AppRahmen).
import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";
import { Button, Hinweis, Panel } from "../design";

type Props = { children: ReactNode };
type State = { fehler: Error | null; stapel: string };

export class Fehlergrenze extends Component<Props, State> {
  state: State = { fehler: null, stapel: "" };

  static getDerivedStateFromError(fehler: Error): Partial<State> {
    return { fehler };
  }

  componentDidCatch(fehler: Error, info: ErrorInfo) {
    console.error("Vermetris: Darstellungsfehler", fehler, info.componentStack);
    this.setState({ stapel: info.componentStack ?? "" });
  }

  render() {
    const { fehler, stapel } = this.state;
    if (!fehler) return this.props.children;
    return (
      <Panel titel="Diese Seite konnte nicht angezeigt werden">
        <div className="flex flex-col gap-3 px-4 pb-4">
          <Hinweis art="fehler" titel="Fehler in der Oberfläche">
            Deine Daten sind davon nicht betroffen; gespeichert wird nur, was vorher bestätigt wurde.
            Bitte melde den folgenden Text zusammen mit dem, was du zuletzt getan hast.
          </Hinweis>
          <details className="text-[13px]" open>
            <summary className="cursor-pointer text-muted">Technische Angaben</summary>
            <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-raised p-3 font-mono text-[12px]">
              {`${location.pathname}\n${fehler.name}: ${fehler.message}${stapel}`}
            </pre>
          </details>
          <div className="flex gap-2">
            <Button variante="primaer" onClick={() => window.location.reload()}>Seite neu laden</Button>
            <Button variante="leise" onClick={() => window.location.assign("/")}>Zur Startseite</Button>
          </div>
        </div>
      </Panel>
    );
  }
}
