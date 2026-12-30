import { Link } from "react-router-dom";
import { bankunterlagenPfad } from "../api/banktabellen";

const link = "inline-flex h-10 items-center rounded-lg border border-line px-4 text-sm text-ink no-underline hover:bg-raised focus-visible:ring-2 focus-visible:ring-accent";

/** Öffnet „Unterlagen für die Bank“ mit diesen Einheiten als Auswahl. */
export function BankunterlagenLink({ einheiten }: { einheiten: { id: number }[] }) {
  if (!einheiten.length) return null;
  return <Link className={link} to={bankunterlagenPfad(einheiten.map((e) => e.id))}>Unterlagen für die Bank</Link>;
}
