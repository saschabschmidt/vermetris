import { readFile } from "node:fs/promises";
import { expect, test } from "./fixtures";

test("DATEV-Beispielstapel prüfen und herunterladen", async ({ page }) => {
  await page.goto("/bank");
  await page.getByRole("link", { name: "DATEV-Export" }).click();
  await expect(page.getByRole("heading", { name: "DATEV-Buchungsstapel" })).toBeVisible();
  await page.getByRole("button", { name: "Beispielstapel ansehen" }).click();
  await expect(page.getByText("Beispiel mit synthetischen Daten")).toBeVisible();
  await expect(page.getByText(/Vor einem erneuten Import auf Doppelbuchungen prüfen/)).toBeVisible();

  const ruecklastschrift = page.getByRole("row").filter({ hasText: "Rücklastschrift Betriebskostennachzahlung" });
  const monat = page.getByLabel("Buchungsmonat", { exact: true });
  await expect(monat).toHaveValue("10");
  await monat.selectOption("11");
  await expect(ruecklastschrift).toContainText("10.11.2026");
  await monat.selectOption("10");
  await expect(ruecklastschrift).toContainText("10.10.2026");
  await expect(ruecklastschrift).toContainText("Haben");
  await expect(ruecklastschrift).toContainText("8002");

  const konto = page.getByLabel("Betriebskostenabrechnung", { exact: true });
  const download = page.getByRole("button", { name: "DATEV-Datei herunterladen" });
  await konto.fill("");
  await expect(download).toBeDisabled();
  await konto.fill("8012");
  await expect(ruecklastschrift).toContainText("8012");
  await expect(download).toBeEnabled();

  const warteAufDatei = page.waitForEvent("download");
  await download.click();
  const datei = await warteAufDatei;
  expect(datei.suggestedFilename()).toBe("EXTF_TEST_2026-10.csv");
  const bytes = await readFile((await datei.path())!);
  const inhalt = new TextDecoder("windows-1252").decode(bytes);
  const zeilen = inhalt.trimEnd().split("\r\n");
  expect(zeilen).toHaveLength(8);
  expect(zeilen[0]).toMatch(/^"EXTF";700;21;"Buchungsstapel";13;/);
  expect(zeilen[6]).toContain('245,00;"H";"EUR";;;;1800;8012;;1010;"TEST-005"');
  expect(zeilen[6]).toContain("Rücklastschrift Betriebskostennachzahlung");

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("heading", { name: "Mandat und Konten" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});
