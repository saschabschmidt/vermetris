import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, auspacken } from "../api/client";
import { useBankkonten } from "../api/bank";
import type { Mietvertrag } from "../api/stammdaten";
import { Auswahl, Button, Datum, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel } from "../design";

// Vertraglich vorgesehenes Empfangskonto der Miete (Banktabelle 2). Vermetris leitet es nicht aus Umsätzen ab.
export function EmpfangskontoBereich({ vertrag }: { vertrag: Mietvertrag }) {
  const qc = useQueryClient();
  const schluessel = ["empfangskonten", vertrag.id];
  const liste = useQuery({
    queryKey: schluessel,
    queryFn: () => auspacken(api.GET("/miete/vertraege/{vertrag_id}/empfangskonten", { params: { path: { vertrag_id: vertrag.id } } })),
  });
  const konten = useBankkonten();
  const [kontoId, setKontoId] = useState("");
  const [ab, setAb] = useState(vertrag.startdatum);
  const [bis, setBis] = useState("");
  const anlegen = useMutation({
    mutationFn: () => auspacken(api.POST("/miete/vertraege/{vertrag_id}/empfangskonten", {
      params: { path: { vertrag_id: vertrag.id } },
      body: { bankkonto_id: Number(kontoId), gueltig_ab: ab, gueltig_bis: bis || null },
    })),
    onSuccess: async () => {
      setKontoId("");
      setBis("");
      await qc.invalidateQueries({ queryKey: schluessel });
    },
  });
  const loeschen = useMutation({
    mutationFn: (eintragId: number) => auspacken(api.DELETE("/miete/vertraege/{vertrag_id}/empfangskonten/{eintrag_id}", {
      params: { path: { vertrag_id: vertrag.id, eintrag_id: eintragId } },
    })),
    onSuccess: () => qc.invalidateQueries({ queryKey: schluessel }),
  });

  return <Panel titel="Empfangskonto der Miete">
    <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
      <p className="m-0 text-muted">Das laut Vertrag vorgesehene Konto für den Mieteingang. Die Banktabellen verwenden ausschließlich diese Angabe.</p>
      {liste.isPending ? <Laden /> : liste.isError ? <FehlerAnzeige fehler={liste.error} erneut={() => liste.refetch()} /> : liste.data.length === 0 ? (
        <p className="m-0">Noch kein Empfangskonto hinterlegt.</p>
      ) : (
        <ul className="m-0 list-none divide-y divide-line p-0">
          {liste.data.map((z) => <li key={z.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-2">
            <span className="font-medium">{z.bankkonto_name}</span>
            <span className="text-muted">ab <Datum iso={z.gueltig_ab} />{z.gueltig_bis ? <> bis <Datum iso={z.gueltig_bis} /></> : null}</span>
            <Button groesse="klein" variante="leise" disabled={loeschen.isPending} onClick={() => loeschen.mutate(z.id)}>Entfernen</Button>
          </li>)}
        </ul>
      )}
      <form className="flex flex-wrap items-end gap-2 border-t border-line pt-3" onSubmit={(e) => { e.preventDefault(); anlegen.mutate(); }}>
        <Feld label="Bankkonto">
          <Auswahl value={kontoId} onChange={(e) => setKontoId(e.target.value)}>
            <option value="">Bitte wählen</option>
            {(konten.data ?? []).map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
          </Auswahl>
        </Feld>
        <Feld label="Gültig ab"><Eingabe type="date" min={vertrag.startdatum} max={vertrag.enddatum ?? undefined} value={ab} onChange={(e) => setAb(e.target.value)} /></Feld>
        <Feld label="Gültig bis (optional)"><Eingabe type="date" min={ab} max={vertrag.enddatum ?? undefined} value={bis} onChange={(e) => setBis(e.target.value)} /></Feld>
        <Button type="submit" variante="primaer" disabled={!kontoId || !ab || anlegen.isPending}>Empfangskonto hinzufügen</Button>
      </form>
      {konten.isError && <FehlerAnzeige fehler={konten.error} erneut={() => konten.refetch()} />}
      {anlegen.isError && <Hinweis art="fehler">{anlegen.error.message}</Hinweis>}
      {loeschen.isError && <Hinweis art="fehler">{loeschen.error.message}</Hinweis>}
    </div>
  </Panel>;
}
