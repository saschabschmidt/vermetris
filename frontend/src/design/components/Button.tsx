import type { ButtonHTMLAttributes } from "react";

type Variante = "primaer" | "sekundaer" | "leise" | "gefahr";
type Groesse = "klein" | "normal";

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variante?: Variante;
  groesse?: Groesse;
};

const varianten: Record<Variante, string> = {
  primaer: "bg-accent text-accent-ink font-semibold hover:brightness-95",
  sekundaer: "border border-line bg-transparent text-ink hover:bg-raised",
  leise: "bg-transparent text-muted hover:bg-raised hover:text-ink",
  gefahr: "border border-danger bg-transparent text-danger hover:bg-raised",
};

const groessen: Record<Groesse, string> = {
  klein: "h-8 px-3 text-[13px]",
  normal: "h-10 px-4 text-sm",
};

/** Schaltfläche. Primär nur für die eine Hauptaktion einer Ansicht. */
export function Button({ variante = "sekundaer", groesse = "normal", className = "", type = "button", ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:cursor-not-allowed disabled:opacity-50 ${varianten[variante]} ${groessen[groesse]} ${className}`}
      {...rest}
    />
  );
}
