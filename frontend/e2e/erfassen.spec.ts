// „Erfassen“ im Menü: häufige Eingaben von jeder Seite aus, auch über die Befehlspalette.
import { expect, test } from "./fixtures";

type Request = import("@playwright/test").APIRequestContext;
type Page = import("@playwright/test").Page;

const PDF = Buffer.from("%PDF-1.4\n%TEST-Ablage ueber Erfassen\n%%EOF\n");

async function vertragAnlegen(request: Request, name: string) {
  const post = async (pfad: string, data: object) => {
    const antwort = await request.post(`/api${pfad}`, { data });
    expect(antwort.ok(), await antwort.text()).toBeTruthy();
    return antwort.json();
  };
  const objekt = await post("/immobilien/", { name: `${name} Haus`, adresse: "TEST-Weg 1" });
  const einheit = await post("/einheiten/", { immobilie_id: objekt.id, typ: "Wohnung", bezeichnung: `${name} WE` });
  const mieter = await post("/miete/mieter", { vorname: "TEST", nachname: name });
  const vertrag = await post("/miete/vertraege", {
    einheit_id: einheit.id, mieter_id: mieter.id, startdatum: "2026-01-01", erste_kondition: { kaltmiete: 500, nk_vorauszahlung: 50 } });
  return { objekt, einheit, vertrag };
}

async function erfassen(page: Page, punkt: string) {
  await page.getByRole("button", { name: "Erfassen", exact: true }).click();
  await page.getByRole("menu", { name: "Erfassen" }).getByRole("menuitem", { name: punkt, exact: true }).click();
}

test("Mietzahlung: Mieter suchen und bei den Mieten buchen", async ({ page, request }) => {
  const { vertrag } = await vertragAnlegen(request, "TEST-Zahlerin");
  const { vertrag: zweiter } = await vertragAnlegen(request, "TEST-Zweitzahler");
  await page.goto("/einheiten");
  await erfassen(page, "Mietzahlung");
  const wahl = page.getByRole("dialog", { name: "Mietzahlung: Von wem?" });
  await wahl.getByLabel("Mieter suchen").fill("zahlerin");
  await wahl.getByRole("list", { name: "Mieter" }).getByRole("button").click();
  await expect(page).toHaveURL(`/mieten?vertrag=${vertrag.id}`);
  await expect(page.getByRole("complementary", { name: /Details zu .*TEST-Zahlerin/ }).getByRole("form", { name: "Zahlung buchen" })).toBeVisible();

  // Die Seite ist schon offen: Der nächste Mieter löst den ersten ab
  await page.keyboard.press("Escape");
  await erfassen(page, "Mietzahlung");
  await wahl.getByLabel("Mieter suchen").fill("zweitzahler");
  await wahl.getByRole("list", { name: "Mieter" }).getByRole("button").click();
  await expect(page).toHaveURL(`/mieten?vertrag=${zweiter.id}`);
  await expect(page.getByRole("complementary", { name: /Details zu .*TEST-Zweitzahler/ })).toBeVisible();
});

test("Ausgabe und Maßnahme öffnen sich über der aktuellen Seite", async ({ page, request }) => {
  const { objekt } = await vertragAnlegen(request, "TEST-Erfassen");
  await page.goto("/vertraege");
  await erfassen(page, "Ausgabe");
  const ausgabe = page.getByRole("form", { name: "Ausgabe" });
  await ausgabe.getByLabel("Objekt", { exact: true }).selectOption(String(objekt.id));
  await ausgabe.getByLabel("Lieferant", { exact: true }).fill("TEST-Lieferant Erfassen");
  await ausgabe.getByLabel("Betrag (€)").first().fill("12");
  await ausgabe.getByRole("button", { name: "Speichern" }).click();
  await expect(ausgabe).toHaveCount(0);

  await erfassen(page, "Instandhaltung");
  const massnahme = page.getByRole("form", { name: "Maßnahme anlegen" });
  await massnahme.getByLabel("Titel", { exact: true }).fill("TEST-Maßnahme Erfassen");
  await massnahme.getByLabel("Objekt", { exact: true }).selectOption(String(objekt.id));
  await massnahme.getByRole("button", { name: "Anlegen" }).click();
  await expect(massnahme).toHaveCount(0);
  await expect(page).toHaveURL("/vertraege");

  const ausgaben = await (await request.get("/api/ausgaben", { params: { immobilie_id: objekt.id } })).json();
  expect(ausgaben.map((a: { lieferant: string }) => a.lieferant)).toEqual(["TEST-Lieferant Erfassen"]);
  const massnahmen = await (await request.get("/api/massnahmen")).json();
  expect(massnahmen.some((m: { titel: string }) => m.titel === "TEST-Maßnahme Erfassen")).toBe(true);
});

test("Dokument über die Befehlspalette bei einer Einheit ablegen", async ({ page, request }) => {
  const { einheit } = await vertragAnlegen(request, "TEST-Ablage");
  await page.goto("/");
  await page.getByRole("button", { name: /^Suchen/ }).click();
  await page.getByRole("textbox", { name: "Suche", exact: true }).fill("dokument ablegen");
  await page.getByRole("option", { name: /Dokument ablegen/ }).click();
  const dialog = page.getByRole("dialog", { name: "Dokument ablegen" });
  await dialog.getByLabel("Gehört zu").selectOption("einheit");
  await dialog.getByLabel("Einheit", { exact: true }).selectOption(String(einheit.id));
  await dialog.getByLabel("Datei auswählen").setInputFiles({ name: "TEST-Ablage.pdf", mimeType: "application/pdf", buffer: PDF });
  await dialog.getByRole("button", { name: "Hochladen" }).click();
  await expect(dialog.getByRole("link", { name: "TEST-Ablage.pdf" })).toBeVisible();
  await dialog.getByRole("button", { name: "Dialog schließen" }).click();
  await page.goto(`/einheiten/${einheit.id}?reiter=unterlagen`);
  await expect(page.getByRole("link", { name: "TEST-Ablage.pdf" })).toBeVisible();
});

test("Menü per Tastatur bedienen, Seiten mit eigenem Formular öffnen", async ({ page }) => {
  await page.goto("/steuer");
  const knopf = page.getByRole("button", { name: "Erfassen", exact: true });
  await knopf.press("Enter");
  await expect(page.getByRole("menuitem", { name: "Mietzahlung" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menu", { name: "Erfassen" })).toHaveCount(0);
  await expect(knopf).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("End");
  await expect(page.getByRole("menuitem", { name: "Erwerb" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/erwerbe/neu");
  await erfassen(page, "Mietvertrag");
  await expect(page).toHaveURL("/vertraege/neu");
});
