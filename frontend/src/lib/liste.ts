/** Kopie der Liste, in der der Eintrag an `index` um `delta` Plätze verschoben ist; am Rand bleibt sie unverändert. */
export function verschoben<T>(liste: readonly T[], index: number, delta: number): T[] {
  const neu = [...liste];
  const ziel = index + delta;
  if (index < 0 || index >= neu.length || ziel < 0 || ziel >= neu.length) return neu;
  const [eintrag] = neu.splice(index, 1);
  neu.splice(ziel, 0, eintrag);
  return neu;
}
