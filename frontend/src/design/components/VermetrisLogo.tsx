import { useDarstellung } from "../darstellung";

type VermetrisLogoProps = {
  art?: "logo" | "bildmarke";
  alt?: string;
  className?: string;
};

export function VermetrisLogo({ art = "logo", alt = "Vermetris", className }: VermetrisLogoProps) {
  const { thema } = useDarstellung();
  return (
    <img
      src={`/marke/vermetris-${art}-${thema}.svg`}
      width={art === "logo" ? 385 : 96}
      height={96}
      alt={alt}
      className={className}
    />
  );
}
