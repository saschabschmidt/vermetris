// „Mietkonto geführt ab“ anzeigen und ändern; Historie nachtragen = Stichtag vorverlegen
// oder auf volle Historie umstellen.
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { BetragEingabe, Button, Dialog, Eingabe, Feld, Hinweis, formatEUR } from "../design";
import { useVertrag, useVertragAendern } from "../api/stammdaten";
import { betragAlsText, parseBetrag } from "../lib/zahlen";
import { aktuellerMonat, monatAlsDatum, stichtagPruefen, stichtagText } from "../lib/stichtag";
import type { StichtagFehler } from "../lib/stichtag";

function saldoBeschreibung(saldo: number | null | undefined): string {
  if (!saldo) return "ausgeglichen";
  return `${formatEUR(Math.abs(saldo))} ${saldo > 0 ? "Rückstand" : "Guthaben"}`;
}

export function StichtagZeile({ vertragId }: { vertragId: number }) {
  const vertrag = useVertrag(vertragId);
  const [offen, setOffen] = useState(false);
  const v = vertrag.data;
  if (!v) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line-soft px-3 py-2 text-sm" role="group" aria-label="Kontoführung">
      <span>
        {v.konto_ab ? (
          <>Geführt ab <span className="font-mono">{stichtagText(v.konto_ab)}</span> · Anfangssaldo {saldoBeschreibung(v.anfangssaldo)}
            {v.anfangssaldo_kommentar ? <span className="text-muted"> · {v.anfangssaldo_kommentar}</span> : null}</>
        ) : (
          <>Geführt ab Vertragsbeginn (volle Historie)</>
        )}
      </span>
      <Button groesse="klein" variante="leise" onClick={() => setOffen(true)}>
        {v.konto_ab ? "Stichtag ändern oder Historie nachtragen" : "Stichtag ändern"}
      </Button>
      {offen ? <StichtagDialog vertragId={vertragId} schliessen={() => setOffen(false)} /> : null}
    </div>
  );
}

function StichtagDialog({ vertragId, schliessen }: { vertragId: number; schliessen: () => void }) {
  const qc = useQueryClient();
  const vertrag = useVertrag(vertragId);
  const aendern = useVertragAendern(vertragId);
  const v = vertrag.data!;
  const [modus, setModus] = useState<"voll" | "stichtag">(v.konto_ab ? "stichtag" : "voll");
  const [monat, setMonat] = useState(v.konto_ab ? v.konto_ab.slice(0, 7) : aktuellerMonat());
  const [saldo, setSaldo] = useState(v.konto_ab ? betragAlsText(v.anfangssaldo ?? 0) : "0,00");
  const [kommentar, setKommentar] = useState(v.anfangssaldo_kommentar ?? "");
  const [fehler, setFehler] = useState<StichtagFehler>({});

  const monatWechseln = (m: string) => {
    setMonat(m);
    // Stichtag im laufenden Monat: Saldo 0,00 vorschlagen
    if (m === aktuellerMonat() && !saldo.trim()) setSaldo("0,00");
  };

  const speichern = async () => {
    if (modus === "stichtag") {
      const f = stichtagPruefen(v.startdatum, monat, saldo);
      setFehler(f);
      if (f.monat || f.saldo) return;
    }
    await aendern.mutateAsync(
      modus === "voll"
        ? { konto_ab: null, anfangssaldo: null, anfangssaldo_kommentar: null }
        : { konto_ab: monatAlsDatum(monat), anfangssaldo: parseBetrag(saldo), anfangssaldo_kommentar: kommentar.trim() || null },
    );
    for (const k of ["mietkonto", "mietuebersicht", "zahlungen-offen"]) void qc.invalidateQueries({ queryKey: [k] });
    void vertrag.refetch();
    schliessen();
  };

  return (
    <Dialog
      offen
      titel="Mietkonto geführt ab"
      beiSchliessen={schliessen}
      aktionen={
        <>
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button variante="primaer" onClick={() => void speichern().catch(() => undefined)} disabled={aendern.isPending}>Speichern</Button>
        </>
      }
    >
      <form className="flex flex-col gap-3" aria-label="Stichtag des Mietkontos" onSubmit={(e) => { e.preventDefault(); void speichern().catch(() => undefined); }}>
        <fieldset className="m-0 flex flex-col gap-1.5 border-0 p-0">
          <legend className="mb-1 text-[12.5px] text-muted">Ab wann führt Vermetris das Mietkonto?</legend>
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" name="kontomodus" checked={modus === "voll"} onChange={() => setModus("voll")} /> Volle Historie ab Vertragsbeginn
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" name="kontomodus" checked={modus === "stichtag"} onChange={() => setModus("stichtag")} /> Ab einem Stichtag mit Anfangssaldo
          </label>
        </fieldset>
        {modus === "stichtag" ? (
          <div className="flex flex-wrap gap-3">
            <Feld label="Geführt ab (Monat)" fehler={fehler.monat}>
              <Eingabe type="month" value={monat} onChange={(e) => monatWechseln(e.target.value)} aria-invalid={!!fehler.monat} />
            </Feld>
            <Feld label="Saldo zum Stichtag (€)" fehler={fehler.saldo} hinweis="positiv = Rückstand, negativ = Guthaben">
              <BetragEingabe value={saldo} onChange={(e) => setSaldo(e.target.value)} className="w-36" aria-invalid={!!fehler.saldo} />
            </Feld>
            <Feld label="Kommentar zum Saldo" hinweis="optional, z. B. laut Altakte">
              <Eingabe value={kommentar} onChange={(e) => setKommentar(e.target.value)} />
            </Feld>
          </div>
        ) : null}
        <Hinweis art="info">
          Ein früherer Stichtag trägt Historie nach: Vermetris legt die Forderungen der zusätzlichen Monate an. Prüfe danach den
          Anfangssaldo zum neuen Stichtag. Ein bereits zugeordneter Anfangssaldo wird nicht still geändert.
        </Hinweis>
        {aendern.isError ? <Hinweis art="fehler" titel="Nicht gespeichert">{aendern.error.message}</Hinweis> : null}
      </form>
    </Dialog>
  );
}
