import { expect, test } from "./fixtures";

for (const thema of ["hell", "dunkel"] as const) {
  test(`Aktenzeichen über Objektgrenzen (${thema})`, async ({ page, request }) => {
    const zeichen = `TEST-E1-AZ-${thema}`;
    const namen = [`TEST-E1-Wohnung-${thema}`, `TEST-E1-Stellplatz-${thema}`];
    for (const [index, name] of namen.entries()) {
      const objekt = await request.post("/api/immobilien/", { data: { name, adresse: "TEST-Adresse" } });
      expect(objekt.ok()).toBeTruthy();
      const einheit = await request.post("/api/einheiten/", {
        data: {
          immobilie_id: (await objekt.json()).id,
          bezeichnung: `TEST-E1-Einheit-${index}`,
          typ: index === 0 ? "Wohnung" : "Stellplatz",
          grundsteuer_aktenzeichen: zeichen,
        },
      });
      expect(einheit.ok()).toBeTruthy();
    }

    await page.addInitScript((t) => localStorage.setItem("vermetris.thema", t), thema);
    await page.goto("/steuer");
    await expect(page.locator(`[data-theme="${thema}"]`).first()).toBeVisible();
    const objekt = page.getByLabel("Objekt", { exact: true });
    await objekt.selectOption({ label: namen[0] });
    await expect(page.getByText(`Das Aktenzeichen ${zeichen} kommt auch in „${namen[1]}“ vor.`, { exact: false })).toBeVisible();
    const aktenzeichen = page.getByLabel("Aktenzeichen", { exact: true });
    await expect(aktenzeichen.locator("option", { hasText: zeichen })).toHaveText(`${zeichen} (${namen.join(", ")})`);
    await page.getByLabel("Jahr", { exact: true }).focus();
    await page.keyboard.press("Tab");
    await expect(aktenzeichen).toBeFocused();
    await aktenzeichen.selectOption({ label: `${zeichen} (${namen.join(", ")})` });
    await expect(objekt).toHaveValue("");
    await expect(page.getByText(`Enthaltene Objekte: „${namen[0]}“, „${namen[1]}“.`, { exact: true })).toBeVisible();
    await expect(page.getByText("Bitte die gemeinsame Aufstellung mit der Steuerberatung prüfen.", { exact: false })).toBeVisible();
    for (const format of ["CSV", "PDF"]) {
      const href = await page.getByRole("link", { name: format, exact: true }).getAttribute("href");
      const url = new URL(href!, page.url());
      expect(url.pathname).toBe(`/api/steuer/aufstellung/${format.toLowerCase()}`);
      expect(url.searchParams.get("aktenzeichen")).toBe(zeichen);
      expect(url.searchParams.has("immobilie_id")).toBe(false);
    }
    // Anlage V nach Vordruckzeilen (15.12.2026): Spalte „Zeile/Kz.“ und PDF „Werte für die Anlage V“
    await expect(page.getByText(`Zeile/Kz. ${new Date().getFullYear() - 1}`, { exact: true })).toBeVisible();
    const werte = new URL((await page.getByRole("link", { name: "Werte für die Anlage V" }).getAttribute("href"))!, page.url());
    expect(werte.pathname).toBe("/api/steuer/anlage-v/pdf");
    expect(werte.searchParams.get("aktenzeichen")).toBe(zeichen);
    if (process.env.SCREENSHOT_ANLAGE_V) await page.screenshot({ path: `${process.env.SCREENSHOT_ANLAGE_V}-${thema}.png`, fullPage: true });
  });
}
