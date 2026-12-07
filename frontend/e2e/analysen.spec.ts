// Analysen: Diagramme zu Miete und offenen Forderungen, mit Tabellenansicht.
import { expect, test } from "./fixtures";

test("Analysen zeigen Soll und Eingang je Monat", async ({ page, request }) => {
  const o = await (await request.post("/api/immobilien/", { data: { name: "Diagrammhaus", adresse: "Weg 8" } })).json();
  const e = await (await request.post("/api/einheiten/", { data: { immobilie_id: o.id, typ: "Wohnung", bezeichnung: "WE D" } })).json();
  const m = await (await request.post("/api/miete/mieter", { data: { vorname: "Dora", nachname: "Diagramm" } })).json();
  await request.post("/api/miete/vertraege", { data: { einheit_id: e.id, mieter_id: m.id, startdatum: "2025-01-01", erste_kondition: { kaltmiete: 650 } } });

  await page.addInitScript(() => localStorage.setItem("vermetris.thema", "hell"));
  await page.goto("/");
  await page.getByRole("link", { name: "Analysen" }).first().click();
  await expect(page.getByRole("heading", { name: "Analysen", level: 1 })).toBeVisible();
  await page.getByRole("group", { name: "Filter", exact: true }).getByLabel("Objekt").selectOption({ label: "Diagrammhaus" });
  const diagramm = page.getByRole("figure", { name: /^Säulendiagramm Soll und/ });
  const balken = diagramm.locator('.recharts-bar-rectangle path[fill="var(--vm-reihe-1)"]:visible').first();
  const achse = diagramm.locator(".recharts-cartesian-axis-tick-value").first();
  await expect(balken).toBeVisible();
  for (const [index, [thema, reihe, textfarbe]] of ([
    ["hell", "rgb(42, 120, 214)", "rgb(84, 92, 107)"],
    ["dunkel", "rgb(57, 135, 229)", "rgb(160, 168, 182)"],
    ["hell", "rgb(42, 120, 214)", "rgb(84, 92, 107)"],
  ] as const).entries()) {
    await expect(page.locator(`[data-theme="${thema}"]`).first()).toBeVisible();
    // Computed Style statt DOM-Präsenz: deckt ungültige bzw. falsch aufgelöste CSS-Variablen auf.
    await expect(balken).toHaveCSS("fill", reihe);
    await expect(achse).toHaveCSS("fill", textfarbe);
    const kontraste = await diagramm.evaluate((el) => {
      const css = getComputedStyle(el);
      const luminanz = (token: string) => {
        const wert = css.getPropertyValue(token).trim();
        // Der CSS-Build kann #ffffff als #fff ausgeben.
        const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(wert)?.[1];
        const hexwert = hex?.length === 3 ? hex.replace(/./g, stelle => stelle.repeat(2)) : hex;
        const rgb = /^rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)$/i.exec(wert);
        const kanaele = hexwert
          ? [0, 2, 4].map(i => parseInt(hexwert.slice(i, i + 2), 16))
          : rgb?.slice(1).map(Number);
        if (!kanaele || kanaele.some(kanal => kanal > 255)) {
          throw new Error(`Ungültige Diagrammfarbe für ${token}: ${wert || "(leer)"}`);
        }
        return kanaele.map(kanal => kanal / 255)
          .map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
          .reduce((s, c, i) => s + c * [.2126, .7152, .0722][i], 0);
      };
      const flaeche = luminanz("--vm-surface");
      const kontrast = (token: string) => {
        const l = luminanz(token);
        return (Math.max(l, flaeche) + .05) / (Math.min(l, flaeche) + .05);
      };
      return {
        text: ["--vm-ink", "--vm-muted"].map(kontrast),
        reihen: Array.from({ length: 8 }, (_, i) => kontrast(`--vm-reihe-${i + 1}`)),
      };
    });
    expect(Math.min(...kontraste.text)).toBeGreaterThanOrEqual(4.5);
    expect(Math.min(...kontraste.reihen)).toBeGreaterThanOrEqual(3);
    // Thema wechseln über die Befehlspalette (Fußzeilen-Knopf entfällt beim Menü-Aufräumen)
    if (index < 2) {
      await page.keyboard.press("Control+k");
      await page.getByRole("option", { name: index === 0 ? /Dunkles Design/ : /Helles Design/ }).click();
    }
  }
  await page.getByRole("button", { name: "Tabelle", exact: true }).click();
  await expect(page.getByRole("columnheader", { name: "Offen (aktueller Stand)" })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "650,00" }).first()).toBeVisible();
  await expect(page.getByText("Offene Forderungen nach Alter")).toBeVisible();
  await expect(page.getByRole("list", { name: "Verträge mit offenen Beträgen" })).toContainText("Dora Diagramm");
});
