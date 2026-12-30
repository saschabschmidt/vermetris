import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Auswahl, BetragEingabe, Button, Dialog, Eingabe, Feld, Hinweis } from "../design";
import { erwerbName, useEinheitAendern, useEinheiten, useImmobilien } from "../api/stammdaten";
import type { Einheit, Erwerb } from "../api/stammdaten";
import { betragAlsText, parseBetrag } from "../lib/zahlen";
import { meaFuerApi, meaText } from "../lib/mea";
import { EINHEIT_TYPEN, einheitSchema, weitereAdressen, zimmerParsen, zimmerText } from "../lib/einheit";
import type { EinheitFormular } from "../lib/einheit";

export function EinheitBearbeiten({ einheit, erwerbe, schliessen }: { einheit: Einheit; erwerbe: Erwerb[]; schliessen: () => void }) {
  const aendern = useEinheitAendern();
  const einheiten = useEinheiten();
  const objektadresse = useImmobilien().data?.find((i) => i.id === einheit.immobilie_id)?.adresse;
  const { register, handleSubmit, formState } = useForm<EinheitFormular>({
    resolver: zodResolver(einheitSchema),
    defaultValues: {
      typ: einheit.typ,
      bezeichnung: einheit.bezeichnung ?? "",
      nummer_im_haus: einheit.nummer_im_haus ?? "",
      adresse: einheit.adresse ?? "",
      flaeche: einheit.flaeche ? String(einheit.flaeche).replace(".", ",") : "",
      zimmeranzahl: zimmerText(einheit.zimmeranzahl),
      erwerb_id: einheit.erwerb_id ? String(einheit.erwerb_id) : "",
      kaufpreisanteil: betragAlsText(einheit.kaufpreisanteil),
      mea: meaText(einheit.mea_zaehler, einheit.mea_nenner),
      aktenzeichen: einheit.grundsteuer_aktenzeichen ?? "",
      besonderheit: einheit.besonderheit ?? "",
    },
  });
  const f = formState.errors;
  const absenden = handleSubmit(async (w) => {
    await aendern.mutateAsync({
      id: einheit.id,
      body: {
        typ: w.typ,
        bezeichnung: w.bezeichnung.trim() || null,
        nummer_im_haus: w.nummer_im_haus?.trim() || null,
        adresse: w.adresse?.trim() || null,
        flaeche: parseBetrag(w.flaeche),
        zimmeranzahl: zimmerParsen(w.zimmeranzahl) as number | null,
        erwerb_id: w.erwerb_id ? Number(w.erwerb_id) : null,
        kaufpreisanteil: parseBetrag(w.kaufpreisanteil),
        ...meaFuerApi(w.mea),
        grundsteuer_aktenzeichen: w.aktenzeichen.trim() || null,
        besonderheit: w.besonderheit?.trim() || null,
      },
    });
    schliessen();
  });
  return (
    <Dialog offen titel="Einheit bearbeiten" beiSchliessen={schliessen}>
      <form onSubmit={absenden} noValidate className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <Feld label="Typ">
            <Auswahl {...register("typ")}>
              {EINHEIT_TYPEN.map((t) => <option key={t} value={t}>{t}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Bezeichnung" fehler={f.bezeichnung?.message} hinweis="eigene Nummerierung, nur intern"><Eingabe {...register("bezeichnung")} /></Feld>
          <Feld label="Nummer im Haus" fehler={f.nummer_im_haus?.message} hinweis="laut Hausverwaltung, Klingel, Briefkasten; für Schreiben an Mieter"><Eingabe {...register("nummer_im_haus")} placeholder="z. B. Whg. 7" /></Feld>
          <Feld label="Fläche (m²)" fehler={f.flaeche?.message}><BetragEingabe {...register("flaeche")} /></Feld>
          <Feld label="Zimmer" fehler={f.zimmeranzahl?.message}><Eingabe {...register("zimmeranzahl")} inputMode="decimal" placeholder="z. B. 2,5" /></Feld>
          <Feld label="Erwerb">
            <Auswahl {...register("erwerb_id")}>
              <option value="">nicht zugeordnet</option>
              {erwerbe.map((e) => <option key={e.id} value={e.id}>{erwerbName(e)}</option>)}
            </Auswahl>
          </Feld>
          <Feld label="Kaufpreisanteil (€)" fehler={f.kaufpreisanteil?.message} hinweis="nötig, wenn der Erwerb mehrere Objekte umfasst"><BetragEingabe {...register("kaufpreisanteil")} /></Feld>
          <Feld label="Anteil am Objekt (MEA bzw. Miteigentumsanteil)" fehler={f.mea?.message} hinweis="laut Teilungserklärung oder Grundbuch (Bruchteil am Flurstück), z. B. 125/1000, 4,888/1000 oder 1/40; gewichtet Objektkosten je Eigentümer"><Eingabe {...register("mea")} /></Feld>
          <Feld label="Grundsteuer-Aktenzeichen" fehler={f.aktenzeichen?.message} hinweis="laut Grundsteuermessbescheid, bisher Einheitswert-Aktenzeichen (Anlage V, Zeile 6)"><Eingabe {...register("aktenzeichen")} /></Feld>
        </div>
        <Feld label="Abweichende Adresse" fehler={f.adresse?.message} hinweis="nur bei anderer Hausnummer als beim Objekt; für Schreiben an Mieter und Auswertungen zur Einheit">
          <Eingabe {...register("adresse")} list="einheit-adressen" autoComplete="off" placeholder={objektadresse ? `wie Objekt: ${objektadresse}` : "wie Objekt"} />
        </Feld>
        <datalist id="einheit-adressen">{weitereAdressen(einheiten.data, einheit.immobilie_id).map((a) => <option key={a} value={a} />)}</datalist>
        <Feld label="Besonderheit" fehler={f.besonderheit?.message} hinweis="erscheint in den Banktabellen, nur für die Verwaltung sichtbar"><Eingabe maxLength={500} {...register("besonderheit")} /></Feld>
        {aendern.isError ? <Hinweis art="fehler" titel="Speichern nicht möglich">{aendern.error.message}</Hinweis> : null}
        <div className="flex justify-end gap-2">
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button type="submit" variante="primaer" disabled={formState.isSubmitting}>Speichern</Button>
        </div>
      </form>
    </Dialog>
  );
}
