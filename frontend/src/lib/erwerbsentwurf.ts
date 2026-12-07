const SCHLUESSEL = "vermetris:erwerbsentwurf:v1";

export function erwerbsentwurfLesen<T>(benutzer: string | null): T | null {
  if (!benutzer) return null;
  try {
    const eintrag = sessionStorage.getItem(SCHLUESSEL);
    if (!eintrag) return null;
    const gespeichert = JSON.parse(eintrag) as { benutzer: string; entwurf: T };
    return gespeichert.benutzer === benutzer ? gespeichert.entwurf : null;
  } catch {
    return null;
  }
}

export function erwerbsentwurfSichern<T>(benutzer: string | null, entwurf: T) {
  if (!benutzer) return;
  try {
    sessionStorage.setItem(SCHLUESSEL, JSON.stringify({ benutzer, entwurf }));
  } catch {
    // Bei gesperrtem oder vollem Browserspeicher bleibt das aktuelle Formular nutzbar.
  }
}

export function erwerbsentwurfEntfernen() {
  try {
    sessionStorage.removeItem(SCHLUESSEL);
  } catch {
    // Der Browser kann den Speicher gesperrt haben.
  }
}
