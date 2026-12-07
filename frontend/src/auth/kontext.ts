import { createContext, useContext } from "react";

export type Kontext = {
  enabled: boolean;
  istAdmin: boolean;
  benutzername: string | null;
  abmelden: () => Promise<void>;
  sitzungBeendet: (grund?: "passwort_geaendert") => void;
};
export const ZugriffKontext = createContext<Kontext>({
  enabled: false, istAdmin: false, benutzername: null, abmelden: async () => undefined, sitzungBeendet: () => undefined,
});
export const useZugriff = () => useContext(ZugriffKontext);
