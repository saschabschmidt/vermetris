// Typisierter API-Client. Die Typen in ./schema.d.ts werden aus der
// OpenAPI-Beschreibung des Backends erzeugt (npm run api-typen); die CI prüft,
// dass sie zum Backend passen.
import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

let csrfToken = "";
let sitzungAbgelaufen = false;
let sitzungsstand = 0;
let letzteAnfrage = 0;
let letzteFristenAnfrage = 0;
export function csrfSetzen(token: string | null) {
  const neu = token ?? "";
  if (neu !== csrfToken || sitzungAbgelaufen) sitzungsstand++;
  csrfToken = neu;
  sitzungAbgelaufen = false;
}
export function csrfLesen() { return csrfToken; }

export type Sitzungsfristen = { leerlaufBis: number; gueltigBis: number };

export function fristenLesen(antwort: Response): Sitzungsfristen | null {
  const leerlaufBis = Date.parse(antwort.headers.get("X-Sitzung-Leerlauf-Bis") ?? "");
  const gueltigBis = Date.parse(antwort.headers.get("X-Sitzung-Gueltig-Bis") ?? "");
  return Number.isFinite(leerlaufBis) && Number.isFinite(gueltigBis) ? { leerlaufBis, gueltigBis } : null;
}

/** Geschützte Browser-Aufrufe teilen die Fristen und pausieren während der Neuanmeldung. */
export async function sitzungsFetch(eingabe: RequestInfo | URL, optionen?: RequestInit): Promise<Response> {
  if (sitzungAbgelaufen) return Response.json({ detail: "Anmeldung erforderlich." }, { status: 401 });
  const stand = sitzungsstand;
  const laufendeAnfrage = ++letzteAnfrage;
  const antwort = await fetch(eingabe, optionen);
  if (stand === sitzungsstand && csrfToken) {
    if (antwort.status === 401) {
      sitzungAbgelaufen = true;
      sitzungsstand++;
      window.dispatchEvent(new Event("vermetris:unauthorized"));
    } else if (antwort.ok && laufendeAnfrage > letzteFristenAnfrage) {
      const fristen = fristenLesen(antwort);
      if (fristen) {
        // Antworten können in anderer Reihenfolge eintreffen als die Anfragen.
        letzteFristenAnfrage = laufendeAnfrage;
        window.dispatchEvent(new CustomEvent("vermetris:sitzungsfristen", { detail: fristen }));
      }
    }
  }
  return antwort;
}

/** Alle Aufrufe gehen über /api; der Entwicklungsserver leitet sie ans Backend weiter. */
export const api = createClient<paths>({ baseUrl: "/api", fetch: sitzungsFetch });

// Das HttpOnly-Session-Cookie wird vom Browser gesendet; der CSRF-Schutz
// steht ausschließlich im Arbeitsspeicher und wird bei Login/Status gesetzt.
api.use({
  onRequest({ request }) {
    if (!["GET", "HEAD", "OPTIONS"].includes(request.method) && csrfToken) {
      request.headers.set("X-Vermetris-CSRF", csrfToken);
    }
    return request;
  },
});

/** Fehler aus der API mit einer Meldung, die man anzeigen kann. */
export class ApiFehler extends Error {
  readonly status: number;
  constructor(status: number, meldung: string) {
    super(meldung);
    this.name = "ApiFehler";
    this.status = status;
  }
}

type Detail = string | { msg?: string; loc?: (string | number)[] }[] | undefined;

/** Macht aus einer FastAPI-Fehlerantwort einen lesbaren Text. */
export function fehlertext(status: number, body: unknown): string {
  const detail = (body as { detail?: Detail } | undefined)?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((d) => {
        const feld = d.loc?.filter((teil) => teil !== "body" && teil !== "query").join(".");
        return feld ? `${feld}: ${d.msg ?? "ungültig"}` : (d.msg ?? "ungültig");
      })
      .join(" · ");
  }
  if (status === 0) return "Keine Verbindung zum Server. Läuft das Backend?";
  if (status === 404) return "Nicht gefunden.";
  if (status >= 500) return `Serverfehler (${status}). Details stehen im Backend-Log.`;
  return `Anfrage fehlgeschlagen (${status}).`;
}

type Antwort<T> = { data?: T; error?: unknown; response: Response };

/**
 * Wartet auf einen openapi-fetch-Aufruf und gibt die Daten zurück oder wirft
 * einen ApiFehler. Netzwerkfehler werden ebenfalls zu einem ApiFehler.
 */
export async function auspacken<T>(aufruf: Promise<Antwort<T>>): Promise<T> {
  let antwort: Antwort<T>;
  try {
    antwort = await aufruf;
  } catch {
    throw new ApiFehler(0, fehlertext(0, undefined));
  }
  const { data, error, response } = antwort;
  if (!response.ok || error !== undefined) {
    throw new ApiFehler(response.status, fehlertext(response.status, error));
  }
  return data as T;
}
