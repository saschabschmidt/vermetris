// BlockSeite/BlockListe/Block (03.12.2026, Fachentscheidung): Blöcke einer Seite je Benutzer
// anordnen und einklappen. BlockSeite stellt Kontext und Speicherung bereit, BlockListe ist
// der sortierbare Container (entpackt auch Fragmente), Block ist ein schlichter Wrapper -
// das äußere Panel zeichnet Rahmen und Kopf (siehe Panel in Struktur.tsx).
import { Children, Fragment, createContext, isValidElement, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactElement, ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors } from "@dnd-kit/core";
import type { Announcements, DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { Button } from "./Button";
import { Hinweis } from "./Anzeigen";
import { kontoEinstellungSpeichern, useKontoEinstellung } from "../../api/konto";
import type { BlockEinstellung } from "../../api/konto";
import { bloeckeZusammenfuehren } from "../bloecke";

type BlockInfo = { id: string; titel: string };

type BlockSeiteKontextWert = {
  anordnen: boolean;
  anzahl: number;
  reihenfolge: string[];
  eingeklappt: ReadonlySet<string>;
  umschaltenEingeklappt: (id: string) => void;
  beiVerschoben: (neu: string[]) => void;
  anordnenUmschalten: (an: boolean) => void;
  standardWiederherstellen: () => void;
  titelVon: (id: string) => string;
  setBlockInfo: (info: BlockInfo[]) => void;
  fehler: string | null;
};

const BlockSeiteKontext = createContext<BlockSeiteKontextWert | null>(null);

import { BlockKontext } from "./blockKontext";
import type { BlockKontextWert } from "./blockKontext";

export type BlockProps = { id: string; titel: string; frei?: boolean; children?: ReactNode };

function istBlock(kind: ReactNode): kind is ReactElement<BlockProps> {
  return isValidElement(kind) && kind.type === Block;
}

function fragmentKinder(kind: ReactElement): ReactNode {
  return (kind.props as { children?: ReactNode }).children;
}

/** Sammelt alle Block-Elemente, auch in (verschachtelten) Fragmenten. */
function sammleBloecke(kinder: ReactNode, out: ReactElement<BlockProps>[]): void {
  Children.forEach(kinder, (kind) => {
    if (istBlock(kind)) out.push(kind);
    else if (isValidElement(kind) && kind.type === Fragment) sammleBloecke(fragmentKinder(kind), out);
  });
}

/** Rendert die Kinder; Block-Elemente werden in sortierter Reihenfolge an ihre Position gesetzt. */
function rendern(kinder: ReactNode, sortiert: ReactElement<BlockProps>[]): ReactNode {
  let i = 0;
  return Children.map(kinder, (kind) => {
    if (istBlock(kind)) return sortiert[i++];
    if (isValidElement(kind) && kind.type === Fragment) {
      return <Fragment key={kind.key}>{rendern(fragmentKinder(kind), sortiert)}</Fragment>;
    }
    return kind;
  });
}

export function Griff({ titelId, block: blockProp }: { titelId: string; block?: BlockKontextWert | null }) {
  const kontext = useContext(BlockKontext);
  const block = blockProp ?? kontext;
  if (!block?.anordnen) return null;
  return (
    <button
      type="button"
      {...block.griff.attributes}
      {...block.griff.listeners}
      aria-label="Block verschieben"
      aria-describedby={titelId}
      className="cursor-grab touch-none rounded p-1 text-muted hover:bg-raised hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent active:cursor-grabbing"
    >
      <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
        {[3, 7, 11].map((y) => (
          <g key={y}>
            <circle cx="4.5" cy={y} r="1.3" fill="currentColor" />
            <circle cx="9.5" cy={y} r="1.3" fill="currentColor" />
          </g>
        ))}
      </svg>
    </button>
  );
}

export function Chevron({ titelId, block: blockProp }: { titelId: string; block?: BlockKontextWert | null }) {
  const kontext = useContext(BlockKontext);
  const block = blockProp ?? kontext;
  if (!block) return null;
  return (
    <button
      type="button"
      aria-expanded={!block.eingeklappt}
      aria-label={block.eingeklappt ? "Block aufklappen" : "Block einklappen"}
      aria-describedby={titelId}
      onClick={block.umschalten}
      className="rounded p-1 text-muted hover:bg-raised hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" className={`transition-transform ${block.eingeklappt ? "-rotate-90" : ""}`}>
        <path d="M3.5 5.5 7 9l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </button>
  );
}

/**
 * Ein Block: schlichter sortierbarer Wrapper (data-block=<id>). Ohne eigenes äußeres Panel
 * zeichnet der Block selbst eine schlanke Kopfzeile (frei), sonst übernimmt das Panel den Kopf.
 */
export function Block({ id, titel, frei = false, children }: BlockProps) {
  const seite = useContext(BlockSeiteKontext);
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id, disabled: !seite?.anordnen });
  const titelId = `block-${id}-titel`;
  const eingeklappt = seite ? seite.eingeklappt.has(id) : false;
  const kontext: BlockKontextWert = {
    titel,
    titelId,
    frei,
    eingeklappt,
    umschalten: () => seite?.umschaltenEingeklappt(id),
    anordnen: seite?.anordnen ?? false,
    griff: { attributes, listeners },
  };
  return (
    <BlockKontext.Provider value={kontext}>
      <div
        ref={setNodeRef}
        data-block={id}
        style={transform ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)`, transition } : undefined}
        className={isDragging ? "relative z-10 opacity-70" : undefined}
      >
        {frei ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3 px-1 pb-2.5">
              <span className="flex min-w-0 items-center gap-2">
                <Griff titelId={titelId} />
                <h2 id={titelId} className="m-0 truncate text-[15px] font-semibold text-ink">{titel}</h2>
              </span>
              <Chevron titelId={titelId} />
            </div>
            {eingeklappt ? null : children}
          </>
        ) : (
          children
        )}
      </div>
    </BlockKontext.Provider>
  );
}

/**
 * Sortierbarer Container der Blöcke. Entpackt Fragmente, damit auch Blöcke in bedingten
 * Zweigen (z. B. {bedingung ? <>…</> : …}) gefunden und verschoben werden.
 */
export function BlockListe({ children }: { children: ReactNode }) {
  const seite = useContext(BlockSeiteKontext);
  const bloecke = useMemo(() => {
    const out: ReactElement<BlockProps>[] = [];
    sammleBloecke(children, out);
    return out;
  }, [children]);
  const info = useMemo<BlockInfo[]>(() => bloecke.map((b) => ({ id: b.props.id, titel: b.props.titel })), [bloecke]);
  useEffect(() => {
    seite?.setBlockInfo(info);
  }, [seite, info]);

  const sensoren = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const beiDragEnde = ({ active, over }: DragEndEvent) => {
    if (!seite || !over || active.id === over.id) return;
    const alt = seite.reihenfolge;
    seite.beiVerschoben(arrayMove(alt, alt.indexOf(String(active.id)), alt.indexOf(String(over.id))));
  };
  const titelVon = (id: string) => seite?.titelVon(id) ?? String(id);
  const ansagen: Announcements = {
    onDragStart: ({ active }) => `Block „${titelVon(String(active.id))}“ angehoben. Pfeiltasten verschieben, Leertaste legt ab.`,
    onDragOver: ({ active, over }) =>
      over ? `Block „${titelVon(String(active.id))}“ über „${titelVon(String(over.id))}“.` : "",
    onDragEnd: ({ active, over }) =>
      over && active.id !== over.id
        ? `Block „${titelVon(String(active.id))}“ auf die Position von „${titelVon(String(over.id))}“ verschoben.`
        : `Block „${titelVon(String(active.id))}“ abgelegt.`,
    onDragCancel: ({ active }) => `Verschieben von „${titelVon(String(active.id))}“ abgebrochen.`,
  };

  const sortiert = useMemo(
    () => [...bloecke].sort((a, b) => (seite?.reihenfolge ?? []).indexOf(a.props.id) - (seite?.reihenfolge ?? []).indexOf(b.props.id)),
    [bloecke, seite?.reihenfolge],
  );

  return (
    <DndContext
      sensors={sensoren}
      collisionDetection={closestCenter}
      onDragEnd={beiDragEnde}
      accessibility={{ announcements: ansagen }}
    >
      <SortableContext items={seite?.reihenfolge ?? []} strategy={verticalListSortingStrategy}>
        <div className="flex min-w-0 flex-col gap-6">{rendern(children, sortiert)}</div>
      </SortableContext>
    </DndContext>
  );
}

/**
 * Seite mit anordbaren Blöcken: stellt Kontext und serverseitige Speicherung bereit.
 * Kinder: <SeitenKopf> mit <BlockAnordnenKnopf /> und die <BlockListe> mit den <Block>s.
 */
export function BlockSeite({ seite, children }: { seite: string; children: ReactNode }) {
  const schluessel = `seite.${seite}.bloecke`;
  const queryClient = useQueryClient();
  const abfrage = useKontoEinstellung(schluessel);
  const [wert, setWert] = useState<BlockEinstellung | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const [anordnen, setAnordnen] = useState(false);
  const [info, setInfo] = useState<BlockInfo[]>([]);
  const letzterGespeicherter = useRef<BlockEinstellung | null>(null);
  const inFlight = useRef(false);
  const pending = useRef<BlockEinstellung | null>(null);

  useEffect(() => {
    if (abfrage.data === undefined) return;
    const geladen = abfrage.data?.wert ?? null;
    setWert(geladen);
    letzterGespeicherter.current = geladen;
    setFehler(null);
  }, [abfrage.data]);

  // Inhaltsvergleich, damit das Melden der Blöcke aus BlockListe keine Endlosschleife auslöst
  const setBlockInfo = (neuInfo: BlockInfo[]) =>
    setInfo((alt) =>
      alt.length === neuInfo.length && alt.every((b, i) => b.id === neuInfo[i].id && b.titel === neuInfo[i].titel) ? alt : neuInfo,
    );
  const standard = useMemo(() => info.map((b) => b.id), [info]);
  const reihenfolge = useMemo(
    () => bloeckeZusammenfuehren(standard, wert?.reihenfolge),
    [standard, wert?.reihenfolge],
  );
  const titelVon = (id: string) => info.find((b) => b.id === id)?.titel ?? id;

  // PUTs serialisieren: läuft schon einer, wird danach nur der jeweils letzte Stand gesendet (S2).
  const speichern = (neu: BlockEinstellung) => {
    setWert(neu);
    setFehler(null);
    pending.current = neu;
    if (inFlight.current) return;
    inFlight.current = true;
    const pumpe = async () => {
      while (pending.current !== null) {
        const ziel = pending.current;
        pending.current = null;
        try {
          await kontoEinstellungSpeichern(schluessel, ziel);
          letzterGespeicherter.current = ziel;
          queryClient.setQueryData(["konto-einstellung", schluessel], { schluessel, wert: ziel });
        } catch (e: unknown) {
          setWert(letzterGespeicherter.current);
          setFehler(e instanceof Error ? e.message : "Speichern nicht möglich.");
        }
      }
      inFlight.current = false;
    };
    void pumpe();
  };

  const eingeklappt = useMemo(() => new Set(wert?.eingeklappt ?? []), [wert?.eingeklappt]);
  const umschaltenEingeklappt = (id: string) => {
    const alt = wert?.eingeklappt ?? [];
    const neu = alt.includes(id) ? alt.filter((x) => x !== id) : [...alt, id];
    speichern({ reihenfolge, eingeklappt: neu });
  };
  const beiVerschoben = (neu: string[]) => {
    speichern({ reihenfolge: neu, eingeklappt: wert?.eingeklappt ?? [] });
  };
  const standardWiederherstellen = () => {
    speichern({ reihenfolge: [...standard], eingeklappt: wert?.eingeklappt ?? [] });
  };

  const kontextWert: BlockSeiteKontextWert = {
    anordnen,
    anzahl: standard.length,
    reihenfolge,
    eingeklappt,
    umschaltenEingeklappt,
    beiVerschoben,
    anordnenUmschalten: setAnordnen,
    standardWiederherstellen,
    titelVon,
    setBlockInfo,
    fehler,
  };

  return (
    <BlockSeiteKontext.Provider value={kontextWert}>
      {fehler ? <Hinweis art="fehler" titel="Anordnung konnte nicht gespeichert werden">{fehler} – der letzte gespeicherte Stand bleibt aktiv.</Hinweis> : null}
      {children}
    </BlockSeiteKontext.Provider>
  );
}

/** Knopf im Seitenkopf: „Anordnen“ bzw. im Modus „Standard wiederherstellen“ und „Fertig“. */
export function BlockAnordnenKnopf() {
  const seite = useContext(BlockSeiteKontext);
  if (!seite || seite.anzahl < 2) return null;
  if (!seite.anordnen) {
    return <Button groesse="klein" variante="leise" onClick={() => seite.anordnenUmschalten(true)}>Anordnen</Button>;
  }
  return (
    <>
      <Button groesse="klein" variante="leise" onClick={seite.standardWiederherstellen}>Standard wiederherstellen</Button>
      <Button groesse="klein" variante="primaer" onClick={() => seite.anordnenUmschalten(false)}>Fertig</Button>
    </>
  );
}
