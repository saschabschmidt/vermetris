import { useQuery } from "@tanstack/react-query";
import { api, auspacken } from "./client";
import type { Schemas } from "./client";

export type Benutzer = Schemas["BenutzerOut"];
export type Rolle = Schemas["RollenIn"]["rolle"];
export type Ruecksetzung = Schemas["RuecksetzungOut"];

export const benutzerSchluessel = ["benutzer"] as const;
const konto = (benutzer_id: number) => ({ path: { benutzer_id } });

export function useBenutzer() {
  return useQuery({ queryKey: benutzerSchluessel, queryFn: ({ signal }) => auspacken(api.GET("/benutzer", { signal })) });
}

export function useBenutzerZuordnungen(benutzerId: number) {
  return useQuery({
    queryKey: [...benutzerSchluessel, benutzerId, "eigentuemer"],
    queryFn: ({ signal }) => auspacken(api.GET("/benutzer/{benutzer_id}/eigentuemer", { params: konto(benutzerId), signal })),
  });
}

export const benutzerAnlegen = (body: Schemas["BenutzerAnlegenIn"]) => auspacken(api.POST("/benutzer", { body }));
export const benutzerAendern = (id: number, body: Schemas["BenutzerIn"]) =>
  auspacken(api.PUT("/benutzer/{benutzer_id}", { params: konto(id), body }));
export const benutzerRolleSetzen = (id: number, rolle: Rolle) =>
  auspacken(api.PUT("/benutzer/{benutzer_id}/rolle", { params: konto(id), body: { rolle } }));
export const benutzerRuecksetzen = (id: number) => auspacken(api.POST("/benutzer/{benutzer_id}/ruecksetzung", { params: konto(id) }));

const kontowege = {
  deaktivieren: "/benutzer/{benutzer_id}/deaktivieren",
  entsperren: "/benutzer/{benutzer_id}/entsperren",
  sitzungen: "/benutzer/{benutzer_id}/sitzungen/beenden",
} as const;

export const benutzerAktion = (id: number, aktion: keyof typeof kontowege) =>
  auspacken(api.POST(kontowege[aktion], { params: konto(id) }));

export const benutzerZuordnen = (id: number, body: Schemas["app__api__benutzer__ZuordnungIn"]) =>
  auspacken(api.POST("/benutzer/{benutzer_id}/eigentuemer", { params: konto(id), body }));
export const benutzerZuordnungWiderrufen = (benutzer_id: number, zuordnung_id: number) =>
  auspacken(api.POST("/benutzer/{benutzer_id}/eigentuemer/{zuordnung_id}/widerrufen", { params: { path: { benutzer_id, zuordnung_id } } }));
