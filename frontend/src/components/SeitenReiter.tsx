import { NavLink } from "react-router-dom";

export type Reiter = { pfad: string; titel: string };

const fokus = "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Kleine Navigationsleiste unter dem Seitenkopf: untergeordnete Seiten einer Menügruppe (Adressen bleiben gleich). */
export function SeitenReiter({ reiter, label }: { reiter: Reiter[]; label: string }) {
  return (
    <nav aria-label={label} className="flex flex-wrap gap-1 border-b border-line pb-2">
      {reiter.map((r) => (
        <NavLink
          key={r.pfad}
          to={r.pfad}
          end
          className={({ isActive }) =>
            [
              "rounded-lg px-3 py-1.5 text-sm no-underline transition",
              fokus,
              isActive ? "bg-sel font-semibold text-ink" : "text-muted hover:bg-raised hover:text-ink",
            ].join(" ")
          }
        >
          {r.titel}
        </NavLink>
      ))}
    </nav>
  );
}
