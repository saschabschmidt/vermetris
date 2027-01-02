import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Uebergabe = Schemas["UebergabeRead"];
export type UebergabeIn = Schemas["UebergabeIn"];
export type UebergabeInhalt = Uebergabe["inhalt"];
export type Raum = UebergabeInhalt["raeume"][number];
export type Schluessel = UebergabeInhalt["schluessel"][number];
export type Zaehler = UebergabeInhalt["zaehler"][number];

export const UEBERGABE_ART: Record<Uebergabe["art"], string> = { einzug: "Einzug", auszug: "Auszug" };
export const RAUM_STATUS: Record<Raum["status"], string> = {
  offen: "noch keine Angabe", nichts_aufgefallen: "nichts aufgefallen", feststellung: "Feststellung", nicht_besichtigt: "nicht besichtigt",
  nicht_erwaehnt: "im alten Protokoll nicht erwähnt",
};
export const WAENDE: Record<NonNullable<Raum["waende"]>, string> = {
  frisch: "frisch gestrichen", gebraucht: "Gebrauchsspuren", stark_abgenutzt: "stark abgenutzt oder beschädigt",
  renovierungsbeduerftig: "renovierungsbedürftig",  // nur noch in älteren Protokollen
};
export const VORSCHADEN: Record<NonNullable<Raum["vorschaden"]>, string> = {
  unveraendert: "unverändert", verschlimmert: "verschlimmert", beseitigt: "beseitigt",
};
export const UNTERSCHRIFT: Record<Uebergabe["unterschrift"], string> = {
  offen: "noch keine Angabe", beide: "Beide Seiten haben unterschrieben", verweigert: "Eine Seite hat nicht unterschrieben",
  nicht_erschienen: "Nur eine Seite war da",
};

export const protokollUrl = (id: number, zumAusfuellen = false) => `/api/miete/uebergaben/${id}/protokoll.pdf${zumAusfuellen ? "?zum_ausfuellen=true" : ""}`;

const LISTE = "uebergaben";
const FRISTEN = "uebergabe-fristen";

export function useUebergaben(vertragId: number) {
  return useQuery({
    queryKey: [LISTE, vertragId],
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/uebergaben", { params: { path: { vertrag_id: vertragId } } })),
  });
}

export function useUebergabeFristen() {
  return useQuery({ queryKey: [FRISTEN], queryFn: () => auspacken(api.GET("/miete/uebergabe-fristen")) });
}

/** Alle Änderungen an einer Übergabe; danach werden Liste und Fristen neu geladen. */
function useAenderung<E, A>(mutationFn: (eingabe: E) => Promise<A>, weitere: string[] = []) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: () => Promise.all([LISTE, FRISTEN, ...weitere].map((k) => qc.invalidateQueries({ queryKey: [k] }))),
  });
}

const pfad = (id: number) => ({ path: { uebergabe_id: id } });

export const useUebergabeAnlegen = (vertragId: number) => useAenderung((body: { art: Uebergabe["art"]; nachgetragen: boolean }) =>
  auspacken(api.POST("/miete/vertraege/{vertrag_id}/uebergaben", { params: { path: { vertrag_id: vertragId } }, body })));

export const useUebergabeSpeichern = (id: number) => useAenderung(async ({ body, abschliessen }: { body: UebergabeIn; abschliessen: boolean }) => {
  const gespeichert = await auspacken(api.PUT("/miete/uebergaben/{uebergabe_id}", { params: pfad(id), body }));
  return abschliessen ? auspacken(api.POST("/miete/uebergaben/{uebergabe_id}/abschliessen", { params: pfad(id) })) : gespeichert;
});

export const useUebergabeLoeschen = () => useAenderung(({ id, grund }: { id: number; grund: string }) =>
  auspacken(api.DELETE("/miete/uebergaben/{uebergabe_id}", { params: { ...pfad(id), query: { grund } } })));

export const useNachtragAnlegen = (id: number) => useAenderung((text: string) =>
  auspacken(api.POST("/miete/uebergaben/{uebergabe_id}/nachtraege", { params: pfad(id), body: { text } })));

export const useScanSetzen = (id: number) => useAenderung((dokument_id: number | null) =>
  auspacken(api.PUT("/miete/uebergaben/{uebergabe_id}/scan", { params: pfad(id), body: { dokument_id } })));

export const useFotoZuordnen = (id: number) => useAenderung((body: Schemas["FotoIn"]) =>
  auspacken(api.POST("/miete/uebergaben/{uebergabe_id}/fotos", { params: pfad(id), body })));

export const useFotoUmordnen = (id: number) => useAenderung(({ fotoId, raum_id }: { fotoId: number; raum_id: string | null }) =>
  auspacken(api.PUT("/miete/uebergaben/{uebergabe_id}/fotos/{foto_id}", { params: { path: { uebergabe_id: id, foto_id: fotoId } }, body: { raum_id } })), ["dokumente"]);

export const useFotoLoeschen = (id: number) => useAenderung(({ fotoId, grund }: { fotoId: number; grund: string }) =>
  auspacken(api.DELETE("/miete/uebergaben/{uebergabe_id}/fotos/{foto_id}", {
    params: { path: { uebergabe_id: id, foto_id: fotoId }, query: { grund } },
  })), ["dokumente"]);

export const useFristAbhaken = (id: number) => useAenderung((erledigt: boolean) =>
  auspacken(api.PUT("/miete/uebergaben/{uebergabe_id}/frist", { params: pfad(id), body: { erledigt } })));

export type EinheitZaehler = Schemas["EinheitZaehlerEintrag"];
const ZAEHLER = "einheit-zaehler";

export function useEinheitZaehler(einheitId: number) {
  return useQuery({
    queryKey: [ZAEHLER, einheitId],
    queryFn: () => auspacken(api.GET("/einheiten/{einheit_id}/zaehler", { params: { path: { einheit_id: einheitId } } })),
    staleTime: 0,  // der Vorschlag ändert sich mit jedem abgeschlossenen Protokoll
  });
}

export function useEinheitZaehlerSetzen(einheitId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (zaehler: EinheitZaehler[]) =>
      auspacken(api.PUT("/einheiten/{einheit_id}/zaehler", { params: { path: { einheit_id: einheitId } }, body: { zaehler } })),
    onSuccess: (daten) => qc.setQueryData([ZAEHLER, einheitId], daten),
  });
}
