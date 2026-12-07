import type { ReactNode } from "react";

export type Status = "bezahlt" | "ausgeglichen" | "offen" | "teilweise" | "ueberzahlt" | "hinweis" | "kondition_fehlt" | "teilmonat_offen" | "ueberfaellig";

const farben: Record<Status, string> = {
  bezahlt: "text-ok",
  ausgeglichen: "text-ok",
  offen: "text-warn",
  teilweise: "text-warn",
  ueberzahlt: "text-info",
  hinweis: "text-note",
  kondition_fehlt: "text-note",
  teilmonat_offen: "text-note",
  ueberfaellig: "text-danger",
};

const texte: Record<Status, string> = {
  bezahlt: "bezahlt",
  ausgeglichen: "ausgeglichen",
  offen: "offen",
  teilweise: "teilweise",
  ueberzahlt: "überzahlt",
  hinweis: "Hinweis",
  kondition_fehlt: "Kondition fehlt",
  teilmonat_offen: "Teilmonat offen",
  ueberfaellig: "überfällig",
};

/** Status mit Punkt und Text. Farbe trägt nie allein die Bedeutung: der Text steht immer dabei. */
export function StatusAnzeige({ status, children }: { status: Status; children?: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-[13px] font-medium ${farben[status]}`}>
      <svg width="8" height="8" viewBox="0 0 8 8" aria-hidden="true">
        <circle cx="4" cy="4" r="4" fill="currentColor" />
      </svg>
      {children ?? texte[status]}
    </span>
  );
}
