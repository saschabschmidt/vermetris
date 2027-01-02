import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiFehler, api, auspacken, csrfLesen, fehlertext, sitzungsFetch } from "./client";
import type { Schemas } from "./client";

export type Dokument = Schemas["DokumentRead"];
export type ZielTyp = "mietvertrag" | "immobilie" | "einheit" | "darlehen" | "erwerb" | "massnahme";

const k = {
  liste: (typ: ZielTyp, id: number, papierkorb: boolean) => ["dokumente", typ, id, papierkorb] as const,
  alle: ["dokumente"] as const,
  ablage: ["dokumente-ablage"] as const,
  kategorien: ["dokumente-kategorien"] as const,
};

function nachDokumentAenderung(qc: ReturnType<typeof useQueryClient>) {
  for (const queryKey of [k.alle, ["erwerbe"], ["erwerb-assistent"], ["bankcheckliste"]]) {
    void qc.invalidateQueries({ queryKey });
  }
}

function dokumenteAmZiel(typ: ZielTyp, id: number, papierkorb = false) {
  return {
    queryKey: k.liste(typ, id, papierkorb),
    enabled: id > 0,
    queryFn: () => auspacken(api.GET("/dokumente", { params: { query: { objekt_typ: typ, objekt_id: id, papierkorb } } })),
  };
}

export function useDokumente(typ: ZielTyp, id: number, papierkorb = false) {
  return useQuery(dokumenteAmZiel(typ, id, papierkorb));
}

export function useDokumenteAnZielen(ziele: { typ: ZielTyp; id: number }[]) {
  return useQueries({ queries: ziele.map(({ typ, id }) => dokumenteAmZiel(typ, id)) });
}

export function useAblage() {
  return useQuery({ queryKey: k.ablage, queryFn: () => auspacken(api.GET("/dokumente/ablage")), staleTime: 60_000 });
}

export function useKategorien() {
  return useQuery({ queryKey: k.kategorien, queryFn: () => auspacken(api.GET("/dokumente/kategorien")), staleTime: Infinity });
}

export type Upload = {
  datei: File;
  objekt_typ: ZielTyp;
  objekt_id: number;
  kategorie: string;
  dokument_datum?: string;
  beschreibung?: string;
};

/** Hochladen per multipart/form-data (ohne openapi-fetch, das hier JSON erwarten würde). */
export function useHochladen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (u: Upload): Promise<Dokument> => {
      const form = new FormData();
      form.append("datei", u.datei);
      form.append("objekt_typ", u.objekt_typ);
      form.append("objekt_id", String(u.objekt_id));
      form.append("kategorie", u.kategorie);
      if (u.dokument_datum) form.append("dokument_datum", u.dokument_datum);
      if (u.beschreibung) form.append("beschreibung", u.beschreibung);
      let antwort: Response;
      try {
        antwort = await sitzungsFetch("/api/dokumente", { method: "POST", headers: { "X-Vermetris-CSRF": csrfLesen() }, body: form });
      } catch {
        throw new ApiFehler(0, fehlertext(0, undefined));
      }
      const daten: unknown = await antwort.json().catch(() => undefined);
      if (!antwort.ok) throw new ApiFehler(antwort.status, fehlertext(antwort.status, daten));
      return daten as Dokument;
    },
    onSuccess: () => nachDokumentAenderung(qc),
  });
}

export function useDokumentAendern() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["DokumentUpdate"] }) =>
      auspacken(api.PATCH("/dokumente/{dokument_id}", { params: { path: { dokument_id: id } }, body })),
    onSuccess: () => nachDokumentAenderung(qc),
  });
}

export function useDokumentLoeschen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.DELETE("/dokumente/{dokument_id}", { params: { path: { dokument_id: id } } })),
    onSuccess: () => nachDokumentAenderung(qc),
  });
}

export function useWiederherstellen() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => auspacken(api.POST("/dokumente/{dokument_id}/wiederherstellen", { params: { path: { dokument_id: id } } })),
    onSuccess: () => nachDokumentAenderung(qc),
  });
}

export function usePruefen() {
  return useMutation({
    mutationFn: (id: number) => auspacken(api.POST("/dokumente/{dokument_id}/pruefen", { params: { path: { dokument_id: id } } })),
  });
}

/** Verkleinerte JPEG-Vorschau eines Bildes (Bilder und Grundrisse). */
export const vorschauUrl = (id: number, breite = 320) => `/api/dokumente/${id}/vorschau?breite=${breite}`;

export function dateiUrl(id: number, download = false): string {
  return `/api/dokumente/${id}/datei${download ? "?download=true" : ""}`;
}

export const objektbelegFreigeben = (dokument_id: number, datum: string, grundlage: string) => auspacken(api.POST(
  "/dokumente/{dokument_id}/freigabe", {
    params: { path: { dokument_id } },
    body: { von: datum, bis: datum, grundlage, objektweiter_inhalt_geprueft: true, nur_erstfreigabe: true },
  },
));

export function groesseText(bytes: number | null | undefined): string {
  if (!bytes) return "–";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
}
