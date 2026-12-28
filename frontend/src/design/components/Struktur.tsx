import { useContext, useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { Chevron, Griff } from "./BlockSeite";
import { BlockKontext } from "./blockKontext";

/**
 * Fläche mit Titelzeile und optionalen Aktionen. Ist das Panel das äußere Panel eines
 * Blocks (BlockSeite/Block, nicht „frei“), zeichnet es den Block-Kopf: Griff im
 * Anordnen-Modus, Titel (fehlt der eigene, der des Blocks) und Einklapp-Schalter;
 * eingeklappt bleibt nur die Kopfzeile. Verschachtelte Panels bleiben unberührt.
 */
export function Panel({ titel, aktionen, children, className = "" }: { titel?: string; aktionen?: ReactNode; children: ReactNode; className?: string }) {
  const block = useContext(BlockKontext);
  const alsBlock = block !== null && !block.frei;
  const effektiverTitel = titel ?? (alsBlock ? block.titel : undefined);
  return (
    <BlockKontext.Provider value={null}>
      <section className={`overflow-hidden rounded-xl border border-line bg-surface ${className}`}>
        {effektiverTitel || aktionen || alsBlock ? (
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 pb-2.5 pt-3.5">
            <span className="flex min-w-0 items-center gap-2">
              {alsBlock ? <Griff titelId={block.titelId} block={block} /> : null}
              {effektiverTitel ? (
                <h2 id={alsBlock ? block.titelId : undefined} className="m-0 truncate text-[15px] font-semibold text-ink">{effektiverTitel}</h2>
              ) : (
                <span />
              )}
            </span>
            <span className="flex items-center gap-2">
              {aktionen}
              {alsBlock ? <Chevron titelId={block.titelId} block={block} /> : null}
            </span>
          </div>
        ) : null}
        {alsBlock && block.eingeklappt ? null : children}
      </section>
    </BlockKontext.Provider>
  );
}

export type Spalte<T> = {
  kopf: string;
  /** CSS-Grid-Breite, z. B. "minmax(220px, 2fr)" */
  breite: string;
  rechts?: boolean;
  zelle: (zeile: T) => ReactNode;
};

type TabelleProps<T> = {
  spalten: Spalte<T>[];
  zeilen: T[];
  schluessel: (zeile: T) => string | number;
  hervorgehoben?: (zeile: T) => boolean;
  leer?: ReactNode;
  mindestbreite?: number;
};

/**
 * Datenliste als Raster. Zeilenhöhe folgt der Dichte (data-density),
 * bei schmalem Fenster scrollt die Liste waagerecht.
 */
export function Tabelle<T>({ spalten, zeilen, schluessel, hervorgehoben, leer, mindestbreite = 720 }: TabelleProps<T>) {
  const raster = { gridTemplateColumns: spalten.map((s) => s.breite).join(" ") };
  return (
    <div className="overflow-x-auto">
      <div style={{ minWidth: mindestbreite }} role="table">
        <div role="row" className="grid border-y border-line text-[12.5px] text-muted" style={raster}>
          {spalten.map((s, i) => (
            <span key={s.kopf} role="columnheader" className={`px-2.5 py-2.5 ${i === 0 ? "pl-4" : ""} ${s.rechts ? "text-right" : ""}`}>
              {s.kopf}
            </span>
          ))}
        </div>
        {zeilen.length === 0 ? (
          <div className="px-4 py-6 text-center text-sm text-muted">{leer ?? "Keine Einträge."}</div>
        ) : (
          zeilen.map((zeile) => (
            <div
              key={schluessel(zeile)}
              role="row"
              className={`grid items-center border-b border-line-soft text-sm text-ink ${hervorgehoben?.(zeile) ? "bg-sel" : ""}`}
              style={raster}
            >
              {spalten.map((s, i) => (
                // min-w-0 und overflow-wrap: lange Wörter (z. B. MT940-Verwendungszweck ohne Leerzeichen) bleiben in ihrer Spalte
                <div key={s.kopf} role="cell" className={`min-w-0 px-2.5 py-[var(--vm-row-py)] [overflow-wrap:anywhere] ${i === 0 ? "pl-4" : ""} ${s.rechts ? "text-right" : ""}`}>
                  {s.zelle(zeile)}
                </div>
              ))}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

type DialogProps = {
  offen: boolean;
  titel: string;
  beiSchliessen: () => void;
  schliessenGesperrt?: boolean;
  breit?: boolean;
  /** Für Tabellen-Erfassung (z. B. Betriebskosten): bis 1200 px. */
  sehrBreit?: boolean;
  /** Ohne Rückfrage beim Verlassen der Seite: für Dialoge, in denen nichts verloren gehen kann. */
  ohneVerlustschutz?: boolean;
  children: ReactNode;
  aktionen?: ReactNode;
};

/** Modaler Dialog auf Basis des nativen <dialog>: Fokusfalle und Esc kommen vom Browser. */
export function Dialog({ offen, titel, beiSchliessen, schliessenGesperrt, breit, sehrBreit, ohneVerlustschutz, children, aktionen }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  // Bei jedem Rendern abgleichen, nicht nur bei Änderung von `offen`: Wird der Dialog mit Esc
  // geschlossen und sofort wieder geöffnet, bleibt `offen` true, obwohl der Browser ihn schon
  // geschlossen hat.
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (offen && !dialog.open) dialog.showModal();
    if (!offen && dialog.open) dialog.close();
  });
  return (
    <dialog
      ref={ref}
      // Das close-Ereignis kommt verzögert. Ist der Dialog bis dahin schon wieder geöffnet,
      // gehört es zum vorherigen Schließen und wird ignoriert.
      onClose={() => { if (!ref.current?.open) beiSchliessen(); }}
      onCancel={(e) => { if (schliessenGesperrt) e.preventDefault(); }}
      aria-label={titel}
      data-verlustschutz={ohneVerlustschutz ? undefined : ""}
      className={`m-auto rounded-xl border border-line bg-surface p-0 text-ink backdrop:bg-black/40 ${sehrBreit ? "w-[min(1200px,calc(100vw-32px))]" : breit ? "w-[min(820px,calc(100vw-32px))]" : "w-[min(480px,calc(100vw-32px))]"}`}
    >
      <div className="relative flex flex-col gap-4 p-5">
        <h2 className="m-0 pr-8 text-base font-semibold">{titel}</h2>
        <div className="text-sm">{children}</div>
        {aktionen ? <div className="flex justify-end gap-2">{aktionen}</div> : null}
        {/* Jeder Dialog lässt sich auch ohne Esc schließen. Steht im DOM am Ende,
            damit der Browser beim Öffnen weiterhin das erste Formularfeld fokussiert. */}
        <button type="button" aria-label="Dialog schließen" title="Schließen" disabled={schliessenGesperrt}
          onClick={() => ref.current?.close()}
          className="absolute right-3 top-3 rounded-md px-2 py-0.5 text-lg leading-none text-muted hover:bg-raised hover:text-ink disabled:opacity-40">×</button>
      </div>
    </dialog>
  );
}
