import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, auspacken } from "../api/client";
import type { Schemas } from "../api/client";
import type { NavEintrag } from "./navigation";

export type Befehl = { id: string; titel: string; hinweis?: string; stichworte?: string; ausfuehren: () => void | Promise<void> };
type Suchtreffer = Schemas["Suchtreffer"];

/**
 * Befehlspalette (Strg+K oder ⌘K): Seiten und Aktionen per Tastatur finden.
 * Basiert auf dem nativen <dialog>; Esc schließt.
 */
export function Befehlspalette({ offen, setOffen, seiten, befehle }: {
  offen: boolean;
  setOffen: (o: boolean) => void;
  seiten: NavEintrag[];
  befehle: Befehl[];
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const eingabe = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const [suche, setSuche] = useState("");
  const [aktiv, setAktiv] = useState(0);
  const [ergebnis, setErgebnis] = useState<{ text: string; daten: Suchtreffer[] | null } | null>(null);
  const [aktionFehler, setAktionFehler] = useState(false);
  const [inAktion, setInAktion] = useState(false);
  const suchtext = suche.trim();
  const laufendeSuche = offen && suchtext.length >= 2 && ergebnis?.text !== suchtext;

  useEffect(() => {
    if (!offen || suchtext.length < 2) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void auspacken(api.POST("/suche", { body: { text: suchtext, limit: 20, offset: 0 }, signal: controller.signal, cache: "no-store" }))
        .then((daten) => {
          if (!controller.signal.aborted) setErgebnis({ text: suchtext, daten });
        })
        .catch(() => {
          if (!controller.signal.aborted) setErgebnis({ text: suchtext, daten: null });
        });
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [offen, suchtext]);

  const alle = useMemo<Befehl[]>(
    () => [
      ...seiten.map((n) => ({ id: n.pfad, titel: n.titel, hinweis: "Seite", stichworte: n.stichworte, ausfuehren: () => navigate(n.pfad) })),
      ...befehle,
    ],
    [befehle, navigate, seiten],
  );

  const worte = suchtext.toLowerCase().split(/\s+/).filter(Boolean);
  const lokaleTreffer = alle.filter((b) => {
    const text = `${b.titel} ${b.stichworte ?? ""}`.toLowerCase();
    return worte.every((w) => text.includes(w));
  });

  const bestandTreffer = ergebnis?.text === suchtext ? ergebnis.daten : null;
  // Seiten, die nur über ein Stichwort passen, stehen hinter dem Bestand: Ein Mieter namens „Buche“ geht vor „Mieten (buchen)“.
  const imTitel = (b: Befehl) => worte.every((w) => b.titel.toLowerCase().includes(w));
  const treffer: Befehl[] = [
    ...lokaleTreffer.filter(imTitel),
    ...(bestandTreffer ?? []).map((t) => ({
      id: `${t.art}-${t.id}`,
      titel: t.titel,
      hinweis: t.hinweis,
      ausfuehren: async () => {
        if (t.art === "dokument") {
          window.location.assign(`/api/dokumente/${t.id}/datei`);
        } else if (t.art === "objekt") {
          const objekt = await auspacken(api.GET("/immobilien/{immobilie_id}", {
            params: { path: { immobilie_id: t.id } }, cache: "no-store",
          }));
          navigate(`/objekte/${objekt.id}`);
        } else if (t.art === "vertrag") {
          navigate(`/vertraege/${t.id}`);
        } else if (t.art === "erwerb") {
          navigate(`/erwerbe/${t.id}`);
        } else if (t.art === "darlehen") {
          navigate(`/finanzierung?darlehen=${t.id}`);
        } else {
          const einheit = await auspacken(api.GET("/einheiten/{einheit_id}", {
            params: { path: { einheit_id: t.id } }, cache: "no-store",
          }));
          navigate(`/einheiten/${einheit.id}`);
        }
      },
    })),
    ...lokaleTreffer.filter((b) => !imTitel(b)),
  ];

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (offen && !dialog.open) {
      dialog.showModal();
      eingabe.current?.focus();
    }
    if (!offen && dialog.open) dialog.close();
  }, [offen]);

  useEffect(() => {
    const taste = (e: globalThis.KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOffen(true);
      }
    };
    window.addEventListener("keydown", taste);
    return () => window.removeEventListener("keydown", taste);
  }, [setOffen]);

  const schliessen = () => {
    setSuche("");
    setAktiv(0);
    setErgebnis(null);
    setAktionFehler(false);
    setOffen(false);
  };

  const waehlen = async (b: Befehl | undefined) => {
    if (!b || inAktion) return;
    setAktionFehler(false);
    setInAktion(true);
    try {
      await b.ausfuehren();
      schliessen();
    } catch {
      setAktionFehler(true);
    } finally {
      setInAktion(false);
    }
  };

  const beiTaste = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setAktiv((a) => Math.min(a + 1, Math.max(0, treffer.length - 1)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setAktiv((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      void waehlen(treffer[aktiv]);
    }
  };

  return (
    <dialog
      ref={ref}
      onCancel={(event) => {
        event.preventDefault();
        schliessen();
      }}
      aria-label="Befehlspalette"
      className="mx-auto mt-[12vh] w-[min(560px,calc(100vw-32px))] rounded-xl border border-line bg-surface p-0 text-ink backdrop:bg-black/40"
    >
      <input
        ref={eingabe}
        value={suche}
        onChange={(e) => {
          setSuche(e.target.value);
          setAktiv(0);
          setErgebnis(null);
          setAktionFehler(false);
        }}
        onKeyDown={beiTaste}
        placeholder="Mieter, Einheit, Darlehen, Dokument oder Seite …"
        maxLength={120}
        aria-label="Suche"
        aria-controls="befehlspalette-liste"
        className="h-12 w-full border-0 border-b border-line bg-transparent px-4 text-[15px] text-ink placeholder:text-faint focus:outline-none"
      />
      {aktionFehler && <p role="status" className="mx-4 my-2 text-sm text-danger">Der Treffer ist nicht mehr verfügbar.</p>}
      <ul id="befehlspalette-liste" role="listbox" className="m-0 max-h-[50vh] list-none overflow-y-auto p-1.5">
        {laufendeSuche && <li role="status" className="px-3 py-2 text-sm text-muted">Bestand wird durchsucht …</li>}
        {ergebnis?.text === suchtext && ergebnis.daten === null &&
          <li role="status" className="px-3 py-2 text-sm text-muted">Die Bestandssuche ist gerade nicht verfügbar.</li>}
        {treffer.length === 0 && !laufendeSuche && (ergebnis?.text !== suchtext || ergebnis.daten !== null) &&
          <li className="px-3 py-4 text-sm text-muted">Nichts gefunden.</li>}
        {treffer.map((b, i) => (
          <li key={b.id} role="option" aria-selected={i === aktiv}>
            <button
              type="button"
              onMouseEnter={() => setAktiv(i)}
              onClick={() => void waehlen(b)}
              disabled={inAktion}
              className={`flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-sm ${i === aktiv ? "bg-sel text-ink" : "text-ink"}`}
            >
              <span>{b.titel}</span>
              {b.hinweis ? <span className="text-[12.5px] text-muted">{b.hinweis}</span> : null}
            </button>
          </li>
        ))}
      </ul>
    </dialog>
  );
}
