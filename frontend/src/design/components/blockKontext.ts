// React-Kontext des einzelnen Blocks für das äußere Panel (Rahmen, Kopf, Griff, Chevron).
// Eigene Datei, damit BlockSeite.tsx nur Komponenten exportiert (Fast Refresh).
import { createContext } from "react";
import type { DraggableAttributes } from "@dnd-kit/core";
import type { SyntheticListenerMap } from "@dnd-kit/core/dist/hooks/utilities";

export type BlockKontextWert = {
  titel: string;
  titelId: string;
  frei: boolean;
  eingeklappt: boolean;
  umschalten: () => void;
  anordnen: boolean;
  griff: { attributes: DraggableAttributes; listeners: SyntheticListenerMap | undefined };
};

export const BlockKontext = createContext<BlockKontextWert | null>(null);
