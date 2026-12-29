// Wiederkehrende Kosten und Grundsteuerbescheide als Reiter neben den Ausgaben.
import { useState } from "react";
import { Auswahl, SeitenKopf } from "../design";
import { useImmobilien } from "../api/stammdaten";
import { GrundsteuerbescheidDialog, Grundsteuerbescheide } from "../components/Grundsteuerbescheid";
import { KostenReiter } from "../components/KostenReiter";
import { WiederkehrendeKosten } from "../components/Wiederkehrend";

export function WiederkehrendeKostenSeite() {
  return (
    <>
      <SeitenKopf titel="Wiederkehrende Kosten" unter="Vorlagen für Hausgeld, Versicherungen und andere regelmäßige Zahlungen" />
      <KostenReiter />
      <WiederkehrendeKosten />
    </>
  );
}

export function GrundsteuerSeite() {
  const immobilien = useImmobilien();
  const [objekt, setObjekt] = useState("");
  const [bescheid, setBescheid] = useState<number | null>(null);
  return (
    <>
      <SeitenKopf titel="Grundsteuer" unter="Bescheide mit Raten, Zahlungen und Folgejahr"
        aktionen={
          <Auswahl aria-label="Objekt filtern" value={objekt} onChange={(e) => setObjekt(e.target.value)}>
            <option value="">Alle Objekte</option>
            {immobilien.data?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
          </Auswahl>
        } />
      <KostenReiter />
      <Grundsteuerbescheide objektId={Number(objekt)} oeffnen={setBescheid} />
      {bescheid !== null && <GrundsteuerbescheidDialog id={bescheid} schliessen={() => setBescheid(null)} />}
    </>
  );
}
