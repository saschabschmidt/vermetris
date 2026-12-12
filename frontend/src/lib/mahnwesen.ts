export const MAHNSTATUS = { offen: "Offen", ruhend: "Ruhend", erledigt: "Erledigt" };
export const MAHNSTUFEN = {
  mahnung: "Mahnung", mahnbescheid: "Mahnbescheid", vollstreckungsbescheid: "Vollstreckungsbescheid",
  urteil: "Urteil", vergleich: "Vergleich", sonstiger_titel: "Sonstiger Titel",
};
export const POSTENARTEN = { hauptforderung: "Hauptforderung", zinsen: "Zinsen", kosten: "Kosten", sonstiges: "Sonstiges" };
export const ZINSMETHODEN = ["30/360", "30/360 US", "act/365", "act/act"];
export const BASISZINSQUELLEN = { mitgeliefert: "Mitgeliefert", bundesbank: "Deutsche Bundesbank", manuell: "Manuell" };
export const mahndetailPfad = (vorgangId: number) => `/mahnwesen/vorgaenge/${vorgangId}`;
