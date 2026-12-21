import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiFehler, api, auspacken, csrfLesen, fehlertext, sitzungsFetch } from "./client";
import type { Schemas } from "./client";

export type Vorgang = Schemas["MahnvorgangAnsicht"];
export type VorgangKurz = Schemas["MahnvorgangKurz"];
export type Stufe = Schemas["MahnstufeAnsicht"];
export type Posten = Schemas["MahnpostenAnsicht"];
export type Mahnzahlung = Schemas["MahnzahlungAnsicht"];
export type Variante = "laut_titel" | "berichtigt";

export function useMahnvorgaenge(vertragId: number) {
  return useQuery({
    queryKey: ["mahnvorgaenge", vertragId],
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/mahnvorgaenge", { params: { path: { vertrag_id: vertragId } } })),
  });
}

export function useMahnvorgang(vorgangId: number) {
  return useQuery({
    queryKey: ["mahnvorgang", vorgangId],
    queryFn: () => auspacken(api.GET("/mahnwesen/vorgaenge/{vorgang_id}", { params: { path: { vorgang_id: vorgangId } } })),
  });
}

export function useForderungsaufstellung(vorgangId: number, stichtag: string, aktiviert: boolean) {
  return useQuery({
    queryKey: ["forderungsaufstellung", vorgangId, stichtag],
    enabled: aktiviert && Boolean(stichtag),
    queryFn: () => auspacken(api.GET("/mahnwesen/vorgaenge/{vorgang_id}/forderungsaufstellung", {
      params: { path: { vorgang_id: vorgangId }, query: { stichtag } },
    })),
  });
}

export function useMahndatenAendern<T, R>(speichern: (daten: T) => Promise<R>, fertig: (ergebnis: R) => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: speichern,
    onSuccess: (ergebnis) => {
      for (const bereich of ["mahnvorgaenge", "mahnvorgang", "forderungsaufstellung", "mietkonto", "kontoauszug", "mahnfristwarnungen", "betriebskosten", "mahnausgabe-kandidaten"]) {
        void qc.invalidateQueries({ queryKey: [bereich] });
      }
      fertig(ergebnis);
    },
  });
}

export function vorgangSpeichern(vertragId: number, id: number | undefined, body: Schemas["MahnvorgangEingabe"]) {
  return id === undefined
    ? auspacken(api.POST("/miete/vertraege/{vertrag_id}/mahnvorgaenge", { params: { path: { vertrag_id: vertragId } }, body }))
    : auspacken(api.PUT("/mahnwesen/vorgaenge/{vorgang_id}", { params: { path: { vorgang_id: id } }, body }));
}

export function stufeSpeichern(vorgangId: number, id: number | undefined, body: Schemas["MahnstufeEingabe"],
  gerichtskosten_anlegen = false, abgeglichen = false) {
  const query = { gerichtskosten_anlegen };
  return id === undefined
    ? auspacken(api.POST("/mahnwesen/vorgaenge/{vorgang_id}/stufen", { params: { path: { vorgang_id: vorgangId }, query }, body }))
    : auspacken(api.PUT("/mahnwesen/stufen/{stufe_id}", { params: { path: { stufe_id: id }, query: { ...query, abgeglichen } }, body }));
}

export function postenSpeichern(stufeId: number, id: number | undefined, body: Schemas["MahnpostenEingabe"]) {
  return id === undefined
    ? auspacken(api.POST("/mahnwesen/stufen/{stufe_id}/posten", { params: { path: { stufe_id: stufeId } }, body }))
    : auspacken(api.PUT("/mahnwesen/posten/{posten_id}", { params: { path: { posten_id: id } }, body }));
}

export function zahlungSpeichern(vorgangId: number, id: number | undefined, body: Schemas["MahnzahlungEingabe"]) {
  return id === undefined
    ? auspacken(api.POST("/mahnwesen/vorgaenge/{vorgang_id}/zahlungen", { params: { path: { vorgang_id: vorgangId } }, body }))
    : auspacken(api.PUT("/mahnwesen/zahlungen/{mahnzahlung_id}", { params: { path: { mahnzahlung_id: id } }, body }));
}

export function mahnobjektLoeschen(art: "vorgang" | "stufe" | "posten" | "zahlung", id: number) {
  switch (art) {
    case "vorgang": return auspacken(api.DELETE("/mahnwesen/vorgaenge/{vorgang_id}", { params: { path: { vorgang_id: id } } }));
    case "stufe": return auspacken(api.DELETE("/mahnwesen/stufen/{stufe_id}", { params: { path: { stufe_id: id } } }));
    case "posten": return auspacken(api.DELETE("/mahnwesen/posten/{posten_id}", { params: { path: { posten_id: id } } }));
    case "zahlung": return auspacken(api.DELETE("/mahnwesen/zahlungen/{mahnzahlung_id}", { params: { path: { mahnzahlung_id: id } } }));
  }
}

export function useFristwarnungen() {
  return useQuery({
    queryKey: ["mahnfristwarnungen"],
    queryFn: () => auspacken(api.GET("/mahnwesen/fristwarnungen")),
  });
}

export function useGerichtskosten(wert: string, antragsdatum: string, aktiv: boolean) {
  return useQuery({
    queryKey: ["gerichtskosten", wert, antragsdatum],
    enabled: aktiv && Boolean(antragsdatum),
    queryFn: () => auspacken(api.GET("/mahnwesen/gerichtskosten", { params: { query: { wert, antragsdatum } } })),
  });
}

export function postenAusMietkonto(posten_id: number) {
  return auspacken(api.POST("/mahnwesen/posten/{posten_id}/berechtigt-aus-mietkonto", { params: { path: { posten_id } } }));
}

export function mietzahlungUebernehmen(vorgang_id: number, zahlung_id: number) {
  return auspacken(api.POST("/mahnwesen/vorgaenge/{vorgang_id}/mietzahlungen/{zahlung_id}/uebernehmen", {
    params: { path: { vorgang_id, zahlung_id } },
  }));
}

export function folgestufeAnlegen(stufe_id: number, body: Schemas["FolgestufeEingabe"]) {
  return auspacken(api.POST("/mahnwesen/stufen/{stufe_id}/folgestufe", { params: { path: { stufe_id } }, body }));
}

export function mahnzahlungBuchen(mahnzahlung_id: number) {
  return auspacken(api.POST("/mahnwesen/zahlungen/{mahnzahlung_id}/buchen", { params: { path: { mahnzahlung_id } } }));
}

export function alleMahnzahlungenBuchen(vorgang_id: number) {
  return auspacken(api.POST("/mahnwesen/vorgaenge/{vorgang_id}/zahlungen/buchen", { params: { path: { vorgang_id } } }));
}

export function mahnzahlungBuchungLoeschen(mahnzahlung_id: number) {
  return auspacken(api.DELETE("/mahnwesen/zahlungen/{mahnzahlung_id}/buchen", { params: { path: { mahnzahlung_id } } }));
}

export function postenAusgabeAnlegen(posten_id: number, body: Schemas["MahnausgabeEingabe"]) {
  return auspacken(api.POST("/mahnwesen/posten/{posten_id}/ausgabe", { params: { path: { posten_id } }, body }));
}

export function postenAusgabeTrennen(posten_id: number) {
  return auspacken(api.DELETE("/mahnwesen/posten/{posten_id}/ausgabe", { params: { path: { posten_id } } }));
}

export function vollstreckungSpeichern(vorgang_id: number, massnahme_id: number | undefined, body: Schemas["VollstreckungsmassnahmeEingabe"]) {
  return massnahme_id === undefined
    ? auspacken(api.POST("/mahnwesen/vorgaenge/{vorgang_id}/vollstreckung", { params: { path: { vorgang_id } }, body }))
    : auspacken(api.PUT("/mahnwesen/vollstreckung/{massnahme_id}", { params: { path: { massnahme_id } }, body }));
}

export function vollstreckungLoeschen(massnahme_id: number) {
  return auspacken(api.DELETE("/mahnwesen/vollstreckung/{massnahme_id}", { params: { path: { massnahme_id } } }));
}

export function vollstreckungskostenSpeichern(massnahme_id: number, kosten_id: number | undefined, body: Schemas["VollstreckungskostenEingabe"]) {
  return kosten_id === undefined
    ? auspacken(api.POST("/mahnwesen/vollstreckung/{massnahme_id}/kosten", { params: { path: { massnahme_id } }, body }))
    : auspacken(api.PUT("/mahnwesen/vollstreckung/kosten/{kosten_id}", { params: { path: { kosten_id } }, body }));
}

export function vollstreckungskostenLoeschen(kosten_id: number) {
  return auspacken(api.DELETE("/mahnwesen/vollstreckung/kosten/{kosten_id}", { params: { path: { kosten_id } } }));
}

export function vollstreckungsausgabeAnlegen(kosten_id: number, body: Schemas["MahnausgabeEingabe"]) {
  return auspacken(api.POST("/mahnwesen/vollstreckung/kosten/{kosten_id}/ausgabe", { params: { path: { kosten_id } }, body }));
}

export function vollstreckungsausgabeTrennen(kosten_id: number) {
  return auspacken(api.DELETE("/mahnwesen/vollstreckung/kosten/{kosten_id}/ausgabe", { params: { path: { kosten_id } } }));
}

export function einbehaltErfassen(kosten_id: number, body: Schemas["EinbehaltEingabe"]) {
  return auspacken(api.POST("/mahnwesen/vollstreckung/kosten/{kosten_id}/einbehalt", { params: { path: { kosten_id } }, body }));
}

export function einbehaltEntfernen(kosten_id: number) {
  return auspacken(api.DELETE("/mahnwesen/vollstreckung/kosten/{kosten_id}/einbehalt", { params: { path: { kosten_id } } }));
}

export function useZahlungsverzug(vertragId: number, stichtag: string, aufschlag: string | null) {
  return useQuery({
    queryKey: ["mietkonto", "zahlungsverzug", vertragId, stichtag, aufschlag],
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/zahlungsverzug", {
      params: { path: { vertrag_id: vertragId }, query: { stichtag, ...(aufschlag ? { aufschlag } : {}) } },
    })),
  });
}

export function useRueckstandswarnungen() {
  return useQuery({
    queryKey: ["mietkonto", "rueckstandswarnungen"],
    queryFn: () => auspacken(api.GET("/mahnwesen/rueckstandswarnungen")),
  });
}

export function useMahnausgaben(vorgang_id: number, aktiv: boolean, gutschriften = false) {
  return useQuery({
    queryKey: ["mahnausgabe-kandidaten", vorgang_id, gutschriften],
    enabled: aktiv,
    queryFn: () => auspacken(api.GET("/mahnwesen/vorgaenge/{vorgang_id}/ausgabe-kandidaten", {
      params: { path: { vorgang_id }, query: { gutschriften } },
    })),
  });
}

export function useMahnausgabeBankumsaetze(datum: string, betrag: number | null, aktiv: boolean, eingang = false) {
  return useQuery({
    queryKey: ["mahnausgabe-bankumsaetze", datum, betrag, eingang],
    enabled: aktiv && Boolean(datum) && betrag !== null && betrag > 0,
    queryFn: () => auspacken(api.GET("/mahnwesen/ausgabe-bankumsaetze", {
      params: { query: { datum, betrag: betrag!, eingang } },
    })),
  });
}

export type Erstattungsziel = { art: "posten" | "vollstreckung"; id: number };

export function erstattungSpeichern(ziel: Erstattungsziel, body: Schemas["KostenerstattungEingabe"]) {
  return ziel.art === "posten"
    ? auspacken(api.PUT("/mahnwesen/posten/{posten_id}/erstattung", { params: { path: { posten_id: ziel.id } }, body }))
    : auspacken(api.PUT("/mahnwesen/vollstreckung/kosten/{kosten_id}/erstattung", {
      params: { path: { kosten_id: ziel.id } }, body,
    }));
}

export function erstattungEntfernen(ziel: Erstattungsziel) {
  return ziel.art === "posten"
    ? auspacken(api.DELETE("/mahnwesen/posten/{posten_id}/erstattung", { params: { path: { posten_id: ziel.id } } }))
    : auspacken(api.DELETE("/mahnwesen/vollstreckung/kosten/{kosten_id}/erstattung", {
      params: { path: { kosten_id: ziel.id } },
    }));
}

export function postenAusgabeVerknuepfen(posten_id: number, ausgabe_id: number) {
  return auspacken(api.POST("/mahnwesen/posten/{posten_id}/ausgabe/verknuepfen", {
    params: { path: { posten_id } }, body: { ausgabe_id },
  }));
}

export function vollstreckungsausgabeVerknuepfen(kosten_id: number, ausgabe_id: number) {
  return auspacken(api.POST("/mahnwesen/vollstreckung/kosten/{kosten_id}/ausgabe/verknuepfen", {
    params: { path: { kosten_id } }, body: { ausgabe_id },
  }));
}

export function gerichtskostenBerichtigen(posten_id: number) {
  return auspacken(api.POST("/mahnwesen/posten/{posten_id}/gerichtskosten-berichtigen", { params: { path: { posten_id } } }));
}

export function useAufrechnungVorschlag(mahnzahlung_id: number, erklaert_am: string, aktiv: boolean) {
  return useQuery({
    queryKey: ["aufrechnung-vorschlag", mahnzahlung_id, erklaert_am],
    enabled: aktiv && Boolean(erklaert_am),
    queryFn: () => auspacken(api.GET("/mahnwesen/zahlungen/{mahnzahlung_id}/aufrechnung-vorschlag", {
      params: { path: { mahnzahlung_id }, query: { erklaert_am } },
    })),
  });
}

export function aufrechnungErklaeren(mahnzahlung_id: number, body: Schemas["AufrechnungEingabe"]) {
  return auspacken(api.POST("/mahnwesen/zahlungen/{mahnzahlung_id}/aufrechnungen", {
    params: { path: { mahnzahlung_id } }, body,
  }));
}

export function aufrechnungEntfernen(aufrechnung_id: number) {
  return auspacken(api.DELETE("/mahnwesen/aufrechnungen/{aufrechnung_id}", { params: { path: { aufrechnung_id } } }));
}

export function useMieterabrechnungVorbelegung(vorgang_id: number, stichtag: string, aktiv: boolean) {
  return useQuery({
    queryKey: ["mieterabrechnung-vorbelegung", vorgang_id, stichtag],
    enabled: aktiv && Boolean(stichtag),
    queryFn: () => auspacken(api.GET("/mahnwesen/vorgaenge/{vorgang_id}/mieterabrechnung/vorbelegung", {
      params: { path: { vorgang_id }, query: { stichtag } },
    })),
  });
}

/** Abrechnung für den Mieter als PDF herunterladen (POST mit den geprüften Texten, daher nicht über einen Link). */
export function useMieterabrechnungPdf(vorgang_id: number) {
  return useMutation({
    mutationFn: async (body: Schemas["MieterabrechnungEingabe"]) => {
      let antwort: Response;
      try {
        antwort = await sitzungsFetch(`/api/mahnwesen/vorgaenge/${vorgang_id}/mieterabrechnung.pdf`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Vermetris-CSRF": csrfLesen() },
          body: JSON.stringify(body),
          credentials: "same-origin",
        });
      } catch {
        throw new ApiFehler(0, fehlertext(0, undefined));
      }
      if (!antwort.ok) {
        const fehler: unknown = await antwort.json().catch(() => undefined);
        throw new ApiFehler(antwort.status, fehlertext(antwort.status, fehler));
      }
      const url = URL.createObjectURL(await antwort.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `Abrechnung_Titel_${vorgang_id}_${body.stichtag}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    },
  });
}
