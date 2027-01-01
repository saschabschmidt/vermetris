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
    const art = page.getByLabel("Aufstellung je", { exact: true });
    await art.selectOption("objekt");
    await page.getByLabel("Objekt", { exact: true }).selectOption({ label: namen[0] });
    await expect(page.getByText(`Das Aktenzeichen ${zeichen} kommt auch in „${namen[1]}“ vor.`, { exact: false })).toBeVisible();
    await art.selectOption("aktenzeichen");
    const aktenzeichen = page.getByLabel("Aktenzeichen", { exact: true });
    await art.focus();
    await page.keyboard.press("Tab");
    await expect(aktenzeichen).toBeFocused();
    await aktenzeichen.selectOption({ label: `${zeichen} (TEST-E1-Einheit-0, TEST-E1-Einheit-1)` });
    await expect(page.getByText(`Enthaltene Objekte: „${namen[0]}“, „${namen[1]}“.`, { exact: true })).toBeVisible();
    await expect(page.getByText("Bitte die gemeinsame Aufstellung mit der Steuerberatung prüfen.", { exact: false })).toBeVisible();
    for (const format of ["CSV", "PDF"]) {
      const href = await page.getByRole("link", { name: format, exact: true }).getAttribute("href");
      const url = new URL(href!, page.url());
      expect(url.pathname).toBe(`/api/steuer/aufstellung/${format.toLowerCase()}`);
      expect(url.searchParams.get("aktenzeichen")).toBe(zeichen);
      expect(url.searchParams.has("immobilie_id")).toBe(false);
    }
    // Anlage V nach Vordruckzeilen: Spalte „Zeile/Kz.“ und PDF „Werte für die Anlage V“
    // (2025, weil der Vordruck für das vorgewählte Vorjahr fehlen kann)
    await page.getByLabel("Jahr", { exact: true }).selectOption("2025");
    await expect(page.getByText("Zeile/Kz. 2025", { exact: true })).toBeVisible();
    const werte = new URL((await page.getByRole("link", { name: "Werte für die Anlage V" }).getAttribute("href"))!, page.url());
    expect(werte.pathname).toBe("/api/steuer/anlage-v/pdf");
    expect(werte.searchParams.get("aktenzeichen")).toBe(zeichen);
  });
}

test("Steuer startet mit dem Erwerb und rechnet je Einheit", async ({ page, request }) => {
  const posten = async (url: string, data: object) => {
    const r = await request.post(url, { data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const jahr = new Date().getFullYear() - 1;
  const haus = await posten("/api/immobilien/", { name: "TEST-Steuerhaus", adresse: "TEST-Weg 5" });
  const einheit = (bezeichnung: string, flaeche: number) => posten("/api/einheiten/", { immobilie_id: haus.id, typ: "Wohnung", bezeichnung, flaeche });
  const [w1, w2] = [await einheit("TEST-Steuer-W1", 60), await einheit("TEST-Steuer-W2", 40)];
  const kauf = await posten("/api/erwerbe", { datum: "2020-01-01", bezeichnung: "TEST-Steuerkauf", kaufpreis: 200000, gebaeudeanteil: 80, afa_satz: 2, einheit_ids: [w1.id] });
  const ausgabe = { datum: `${jahr}-03-01`, bezahlt_am: `${jahr}-03-01`, immobilie_id: haus.id };
  await posten("/api/ausgaben", { ...ausgabe, positionen: [{ kategorie: "versicherung", betrag: 1000 }] });
  await posten("/api/ausgaben", { ...ausgabe, einheit_id: w2.id, positionen: [{ kategorie: "instandhaltung", betrag: 250 }] });

  await page.goto("/steuer");
  await expect(page.getByLabel("Aufstellung je", { exact: true })).toHaveValue("erwerb");
  await page.getByLabel("Erwerb", { exact: true }).selectOption(String(kauf.id));
  const aufstellung = page.getByRole("region", { name: "Aufstellung", exact: true });
  await expect(page.getByRole("heading", { name: `Anlage V ${jahr} · TEST-Steuerkauf · 01.01.2020` })).toBeVisible();
  await expect(aufstellung).toContainText("3.200,00");
  await expect(aufstellung).toContainText("600,00");

  await page.getByLabel("Aufstellung je", { exact: true }).selectOption("einheit");
  await page.getByLabel("Einheit", { exact: true }).selectOption(String(w2.id));
  await expect(page.getByRole("heading", { name: `Anlage V ${jahr} · TEST-Steuer-W2 · TEST-Steuerhaus` })).toBeVisible();
  await expect(aufstellung).toContainText("650,00");
  await expect(page.getByLabel("Gemeinsame Kosten aufteilen nach")).toHaveValue("flaeche");
  const href = await page.getByRole("link", { name: "Übergabepaket" }).getAttribute("href");
  expect(new URL(href!, page.url()).searchParams.get("einheit_id")).toBe(String(w2.id));

  // Die Auswahl steht in der Adresse und übersteht das Neuladen
  await page.reload();
  await expect(page.getByLabel("Einheit", { exact: true })).toHaveValue(String(w2.id));
  await page.getByRole("link", { name: "Seite der Einheit" }).click();
  await expect(page).toHaveURL(new RegExp(`/einheiten/${w2.id}$`));
});
