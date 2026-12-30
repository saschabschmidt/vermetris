// Bankumsatzimport: Konten, Vorschau, Import, Umsätze.
// Nur lokal exportierte Dateien, keine Bankzugangsdaten; Umsätze werden hier nicht gebucht.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiFehler, auspacken, csrfLesen, fehlertext, sitzungsFetch } from "./client";
import type { Schemas } from "./client";

export type Bankkonto = Schemas["BankkontoRead"];
export type BankkontoIn = Schemas["BankkontoIn"];
export const ENTGELT_GRUNDLAGEN = { gleich: "gleich", flaeche: "Fläche", mea: "MEA" } satisfies Record<Bankkonto["entgelt_grundlage"], string>;
export type BankVorschau = Schemas["BankVorschau"];
export type BankProfil = Schemas["BankProfil"];
export type BankUmsatz = Schemas["BankUmsatzRead"];
export type BankImportLauf = Schemas["BankImportLaufRead"];

export const FELDER: [string, string][] = [
  ["buchungstag", "Buchungstag"],
  ["valuta", "Valuta"],
  ["betrag", "Betrag (mit Vorzeichen)"],
  ["soll", "Soll (Ausgang)"],
  ["haben", "Haben (Eingang)"],
  ["kennzeichen", "Soll/Haben-Kennzeichen"],
  ["waehrung", "Währung"],
  ["gegenpartei", "Name Gegenseite"],
  ["gegen_iban", "IBAN Gegenseite"],
  ["verwendungszweck", "Verwendungszweck"],
  ["bank_id", "Transaktions-ID (eindeutig)"],
  ["saldo", "Saldo nach Buchung"],
];

function neu(qc: ReturnType<typeof useQueryClient>) {
  for (const k of ["bankkonten", "bankumsaetze", "bankimporte", "kostenserien", "grundsteuerbescheid", "analytics"]) void qc.invalidateQueries({ queryKey: [k] });
}

export function useBankkonten(enabled = true) {
  return useQuery({ enabled, queryKey: ["bankkonten"], queryFn: () => auspacken(api.GET("/bankkonten")) });
}
export function useEigeneBankkonten(enabled = true) {
  return useQuery({
    queryKey: ["eigene-bankkonten"], enabled,
    queryFn: () => auspacken(api.GET("/bankkonten/eigene", { cache: "no-store" })),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
  });
}
export function useBankkontoAnlegen() {
  const qc = useQueryClient();
  return useMutation({ mutationFn: (body: BankkontoIn) => auspacken(api.POST("/bankkonten", { body })), onSuccess: () => neu(qc) });
}
export function useBankkontoAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["BankkontoUpdate"] }) =>
      auspacken(api.PATCH("/bankkonten/{konto_id}", { params: { path: { konto_id: id } }, body })),
    onSuccess: (konto) => {
      qc.setQueryData<Bankkonto[]>(["bankkonten"], (alt) => alt?.map((k) => k.id === konto.id ? konto : k));
      neu(qc);
    },
  });
}

export function useBankentgeltHinweise(konto: Bankkonto | undefined, stichtag: string, ids: number[]) {
  return useQuery({
    queryKey: ["bankkonten", "entgelt-hinweise", konto?.id, konto?.inhaber_ids, stichtag, ids],
    enabled: !!konto?.inhaber_ids.length && ids.length > 0,
    queryFn: () => auspacken(api.GET("/bankkonten/{konto_id}/entgelt-hinweise", {
      params: { path: { konto_id: konto!.id }, query: { stichtag, einheit_ids: ids } },
    })),
  });
}

export type BankumsaetzeFilter = {
  status?: string;
  suche?: string;
  von?: string;
  bis?: string;
  limit?: number;
  skip?: number;
  enabled?: boolean;
};

export function useBankumsaetze(kontoId: number | null, filter?: BankumsaetzeFilter) {
  const { status, suche, von, bis, limit, skip, enabled = true } = filter ?? {};
  return useQuery({
    queryKey: ["bankumsaetze", kontoId, status ?? "", suche ?? "", von ?? "", bis ?? "", limit ?? "", skip ?? ""],
    enabled: kontoId !== null && enabled,
    queryFn: () => auspacken(api.GET("/bankumsaetze", {
      params: { query: {
        bankkonto_id: kontoId ?? undefined,
        status: status || undefined,
        suche: suche || undefined,
        von: von || undefined,
        bis: bis || undefined,
        limit,
        skip,
      } },
    })),
  });
}
export function useBankimporte(kontoId: number | null) {
  return useQuery({
    queryKey: ["bankimporte", kontoId],
    enabled: kontoId !== null,
    queryFn: () => auspacken(api.GET("/bankimporte", { params: { query: { bankkonto_id: kontoId ?? undefined } } })),
  });
}

/** Multipart-Aufruf (Datei), daher ohne openapi-fetch. */
async function senden<T>(pfad: string, felder: Record<string, string | Blob>): Promise<T> {
  const form = new FormData();
  for (const [k, v] of Object.entries(felder)) form.append(k, v);
  let antwort: Response;
  try {
    antwort = await sitzungsFetch(`/api${pfad}`, { method: "POST", headers: { "X-Vermetris-CSRF": csrfLesen() }, body: form });
  } catch {
    throw new ApiFehler(0, fehlertext(0, undefined));
  }
  const daten: unknown = await antwort.json().catch(() => undefined);
  if (!antwort.ok) throw new ApiFehler(antwort.status, fehlertext(antwort.status, daten));
  return daten as T;
}

export function useBankVorschau() {
  return useMutation({
    mutationFn: ({ kontoId, datei, profil }: { kontoId: number; datei: File; profil?: BankProfil }) =>
      senden<BankVorschau>("/bankimporte/vorschau", { bankkonto_id: String(kontoId), datei, ...(profil ? { profil: JSON.stringify(profil) } : {}) }),
  });
}

export function useBankImport() {
  const qc = useQueryClient();
  const { mutateAsync } = useMutation({
    mutationFn: ({ kontoId, datei, profil, fehlerhafteAuslassen, dubletten }: { kontoId: number; datei: File; profil: BankProfil; fehlerhafteAuslassen: boolean; dubletten: number[] }) =>
      senden<BankImportLauf>("/bankimporte", {
        bankkonto_id: String(kontoId), datei, profil: JSON.stringify(profil),
        fehlerhafte_auslassen: fehlerhafteAuslassen ? "true" : "false", dubletten_uebernehmen: JSON.stringify(dubletten),
      }),
  });
  return { dateiImportieren: mutateAsync, bankdatenAktualisieren: () => neu(qc) };
}

// --- Zuordnung ---
export type BankUmsatzDetail = Schemas["BankUmsatzDetail"];
export type BankAnteilIn = Schemas["BankAnteilIn"];
export type BankZiel = BankAnteilIn["ziel"];

export const ZIELE: { ziel: BankZiel; text: string; richtung: "eingang" | "ausgang" | "beide" }[] = [
  { ziel: "mietzahlung", text: "Mietzahlung", richtung: "eingang" },
  { ziel: "kaution", text: "Kaution", richtung: "eingang" },
  { ziel: "mieter_sonstiges", text: "Sonstige Zahlung des Mieters", richtung: "eingang" },
  { ziel: "nk_nachzahlung", text: "Betriebskostennachzahlung", richtung: "eingang" },
  { ziel: "mietrueckzahlung", text: "Rückzahlung an Mieter", richtung: "ausgang" },
  { ziel: "nk_erstattung", text: "Betriebskostenerstattung", richtung: "ausgang" },
  { ziel: "nk_ruecklastschrift", text: "Rücklastschrift einer Betriebskostennachzahlung", richtung: "ausgang" },
  { ziel: "ausgabe", text: "Ausgabe", richtung: "beide" },
  { ziel: "darlehensrate", text: "Darlehensrate", richtung: "ausgang" },
  { ziel: "kaution_rueckzahlung", text: "Kautionsrückzahlung", richtung: "ausgang" },
  { ziel: "ruecklastschrift", text: "Rücklastschrift (frühere Gutschrift zurückgebucht)", richtung: "ausgang" },
  { ziel: "ruecklage", text: "Rücklage", richtung: "beide" },
  { ziel: "tilgungsersatz", text: "Tilgungsersatz (Versicherung zum Darlehen)", richtung: "beide" },
  { ziel: "umbuchung", text: "Umbuchung zwischen eigenen Konten", richtung: "beide" },
  { ziel: "privat", text: "privat (nicht Immobilie)", richtung: "beide" },
  { ziel: "sonstiges", text: "sonstiges", richtung: "beide" },
  // Neue Ziele
  { ziel: "erwerb", text: "Kauf / Erwerbsnebenkosten", richtung: "beide" },
  { ziel: "darlehen_auszahlung", text: "Darlehensauszahlung", richtung: "eingang" },
  { ziel: "bankentgelt", text: "Bankentgelt (Kontoführung, Zinsen, ...)", richtung: "ausgang" },
  { ziel: "kapitalertrag", text: "Kapitalertrag – nicht Anlage V", richtung: "eingang" },
];

export function zielText(ziel: string): string {
  if (ziel === "zurueckgebucht") return "durch Rücklastschrift zurückgebucht";
  return ZIELE.find((z) => z.ziel === ziel)?.text ?? ziel;
}

/** Nach einer Zuordnung ändern sich Mietkonten, Ausgaben, Kaution und Auswertungen: alles neu laden. */
function allesNeu(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries();
}

export function useBankumsatz(id: number | null) {
  return useQuery({
    queryKey: ["bankumsaetze", "detail", id],
    enabled: id !== null,
    queryFn: () => auspacken(api.GET("/bankumsaetze/{umsatz_id}", { params: { path: { umsatz_id: id ?? 0 } } })),
  });
}
export function useBankZuordnen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, anteile }: { id: number; anteile: BankAnteilIn[] }) =>
      auspacken(api.POST("/bankumsaetze/{umsatz_id}/zuordnungen", { params: { path: { umsatz_id: id } }, body: { anteile } })),
    onSuccess: () => allesNeu(qc),
  });
}
export function useBankStornieren() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, grund }: { id: number; grund: string }) =>
      auspacken(api.POST("/bankzuordnungen/{zuordnung_id}/stornieren", { params: { path: { zuordnung_id: id } }, body: { grund } })),
    onSuccess: () => allesNeu(qc),
  });
}

export function useBankMietmonatAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, mietmonat }: { id: number; mietmonat: string }) =>
      auspacken(api.POST("/bankzuordnungen/{zuordnung_id}/mietmonat", { params: { path: { zuordnung_id: id } }, body: { mietmonat } })),
    onSuccess: () => allesNeu(qc),
  });
}

// --- Mietzahlung-Vorschau: Zielmonat, Deckung, Überschuss, Verrechnungsvorschlag ---
export type MietzahlungVorschau = Schemas["MietzahlungVorschau"];
export type MietzahlungVorschauIn = Schemas["MietzahlungVorschauIn"];

// --- Vorschläge und Abgleich ---
export type BankVorschlag = Schemas["BankVorschlag"];
export type BankBelegvorschlag = Schemas["BankBelegvorschlag"];
export type BankAbgleich = Schemas["BankAbgleich"];

export function useBankVorschlaege(id: number | null) {
  return useQuery({
    queryKey: ["bankumsaetze", "vorschlaege", id],
    enabled: id !== null,
    queryFn: () => auspacken(api.GET("/bankumsaetze/{umsatz_id}/vorschlaege", { params: { path: { umsatz_id: id ?? 0 } } })),
  });
}
export function useBankBelegvorschlaege(id: number | null) {
  return useQuery({
    queryKey: ["bankumsaetze", "belege", id],
    enabled: id !== null,
    queryFn: () => auspacken(api.GET("/bankumsaetze/{umsatz_id}/belege", { params: { path: { umsatz_id: id ?? 0 } } })),
  });
}
export function useBankAbgleich(kontoId: number | null) {
  return useQuery({
    queryKey: ["bankumsaetze", "abgleich", kontoId],
    enabled: kontoId !== null,
    queryFn: () => auspacken(api.GET("/bankkonten/{konto_id}/abgleich", { params: { path: { konto_id: kontoId ?? 0 } } })),
  });
}
export function useBankAbgleichSetzen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, bis }: { id: number; bis: string | null }) =>
      auspacken(api.POST("/bankkonten/{konto_id}/abgleich", { params: { path: { konto_id: id } }, body: { bis } })),
    onSuccess: () => neu(qc),
  });
}

// --- Sammelpruefung: alle offenen Umsaetze mit bestem Vorschlag, ein Klick bucht die markierten ---
export type BankSammelEintrag = Schemas["BankSammelEintrag"];
export type BankSammelErgebnis = Schemas["BankSammelErgebnis"];

export function useBankSammelvorschlaege(kontoId: number | null, importlaufId: number | null) {
  return useQuery({
    queryKey: ["bankumsaetze", "sammelvorschlaege", kontoId, importlaufId ?? null],
    enabled: kontoId !== null,
    queryFn: () => auspacken(api.GET("/bankumsaetze/sammelvorschlaege", {
      params: { query: { bankkonto_id: kontoId ?? 0, importlauf_id: importlaufId ?? undefined } },
    })),
  });
}

export function useBankSammelUebernehmen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (eintraege: { umsatz_id: number; vorschlag_hash: string }[]) =>
      auspacken(api.POST("/bankumsaetze/sammelvorschlaege/uebernehmen", { body: eintraege })),
    onSuccess: () => allesNeu(qc), // Bank-, Miet- und Ausgabendaten neu laden
  });
}
