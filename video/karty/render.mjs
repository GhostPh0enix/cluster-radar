// Vyrenderuje karty (uvod, stav, konec) do PNG 1920×1080 vedle HTML. Spuštění v Playwright kontejneru, viz README.
import { chromium } from "playwright";
const names = process.argv.slice(2).length ? process.argv.slice(2) : ["uvod", "stav", "konec"];
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
for (const n of names) {
  await page.goto(new URL(`./${n}.html`, import.meta.url).href, { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: new URL(`./${n}.png`, import.meta.url).pathname });
  console.log(`${n}.png`);
}
await browser.close();
