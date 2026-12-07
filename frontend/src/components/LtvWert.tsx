// LTV-Wert mit Kürzel der verwendeten Grundlage (03.12.2026): E = Ertragswert, G = Gutachten,
// B = Bewertung, K = Kaufpreis. Tooltip/Popover über title mit der Grundlage aus ltv_details.
import { ltvKuerzel } from "../lib/ltv";

const QUELLE_TEXT: Record<string, string> = {
  ertragswert: "Ertragswert",
  gutachten: "Gutachten",
  bewertung: "Bewertung",
  kaufpreis: "Kaufpreis",
};

const prozent = new Intl.NumberFormat("de-DE", { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 });

export function LtvWert({ ltv, quelle, details, className }: {
  ltv: number | null | undefined;
  quelle?: string | null;
  details?: Record<string, unknown> | null;
  className?: string;
}) {
  if (ltv === null || ltv === undefined) return <span className={`font-mono tabular-nums text-faint ${className ?? ""}`}>–</span>;
  const k = ltvKuerzel(quelle);
  const titel = details && typeof details.text === "string" && details.text ? details.text : (quelle ? QUELLE_TEXT[quelle] ?? quelle : "");
  return (
    <span className={`font-mono tabular-nums ${className ?? ""}`} title={titel || undefined}>
      {prozent.format(ltv)}{k ? ` (${k})` : ""}
    </span>
  );
}

/** Einzeilige Legende der Kürzel unter jeder Tabelle mit LTV. */
export function LtvLegende() {
  return <p className="m-0 px-4 pb-2 text-[12px] text-muted">LTV-Kürzel: E = Ertragswert, G = Gutachten, B = Bewertung, K = Kaufpreis</p>;
}
