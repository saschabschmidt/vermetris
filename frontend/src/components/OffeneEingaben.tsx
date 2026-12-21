// Offene Eingaben einer Einheit nach dem nächsten Arbeitsschritt; jede Zeile führt zur passenden Stelle.
import { Link } from "react-router-dom";
import { offeneEingabenText, useOffeneEingaben } from "../api/offeneEingaben";
import type { Arbeitsschritt, OffeneEingabe } from "../api/offeneEingaben";
import { FehlerAnzeige, Laden, Panel, StatusAnzeige } from "../design";

const link = "text-accent-text underline";

function pfad(p: OffeneEingabe): string {
  switch (p.ziel) {
    case "vertrag": return `/vertraege/${p.ziel_id}`;
    case "objekt": return `/objekte/${p.ziel_id}`;
    case "erwerb": return `/erwerbe/${p.ziel_id}/assistent?schritt=${p.schritt ?? 1}`;
    case "erwerb_neu": return "/erwerbe/neu";
    case "finanzierung": return `/finanzierung?darlehen=${p.ziel_id}`;
    case "weg": return "#block-weg-titel";
    default: return `/einheiten/${p.ziel_id}`;
  }
}

function Eingabezeile({ punkt, bearbeiten }: { punkt: OffeneEingabe; bearbeiten: () => void }) {
  if (punkt.ziel === "einheit") {
    return <button type="button" className={`cursor-pointer border-0 bg-transparent p-0 text-left font-[inherit] text-[length:inherit] ${link}`} onClick={bearbeiten}>{punkt.text}</button>;
  }
  // Sprung auf derselben Seite: einfacher Anker, damit der Browser dorthin blättert.
  return punkt.ziel === "weg" ? <a href={pfad(punkt)} className={link}>{punkt.text}</a> : <Link to={pfad(punkt)} className={link}>{punkt.text}</Link>;
}

function Schritt({ schritt: s, bearbeiten }: { schritt: Arbeitsschritt; bearbeiten: () => void }) {
  const anzahl = s.eingaben?.length ?? 0;
  return (
    <section aria-label={s.titel} className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="m-0 text-sm font-semibold">{s.titel}</h3>
        {s.status === "offen" ? <StatusAnzeige status="teilweise">{offeneEingabenText(anzahl)}</StatusAnzeige>
          : s.status === "vollstaendig" ? <StatusAnzeige status="bezahlt">vollständig</StatusAnzeige> : null}
      </div>
      {s.hinweis ? <p className="m-0 text-sm text-muted">{s.hinweis}</p> : null}
      {anzahl > 0 ? (
        <ul className="m-0 grid gap-1 pl-5 text-sm">
          {s.eingaben?.map((p) => <li key={p.schluessel}><Eingabezeile punkt={p} bearbeiten={bearbeiten} /></li>)}
        </ul>
      ) : null}
    </section>
  );
}

export function OffeneEingabenBereich({ einheitId, bearbeiten }: { einheitId: number; bearbeiten: () => void }) {
  const eingaben = useOffeneEingaben(einheitId);
  const schritte = eingaben.data?.[0]?.schritte ?? [];
  return (
    <Panel titel="Offene Eingaben">
      {eingaben.isPending ? <Laden /> : eingaben.isError ? <FehlerAnzeige fehler={eingaben.error} erneut={() => void eingaben.refetch()} /> : (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-5 px-4 pb-4">
          {schritte.map((s) => <Schritt key={s.schluessel} schritt={s} bearbeiten={bearbeiten} />)}
        </div>
      )}
    </Panel>
  );
}
