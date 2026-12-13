// selftest.mjs records a local page without any network access, to check Docker, Playwright and the cursor.
import { chromium } from "playwright";
import { mkdir, readFile, rename } from "node:fs/promises";

await mkdir("out", { recursive: true });
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, recordVideo: { dir: "out", size: { width: 1280, height: 720 } } });
await context.addInitScript({ content: await readFile(new URL("./cursor.js", import.meta.url), "utf8") });
const page = await context.newPage();
await page.goto('data:text/html;charset=utf-8,' + encodeURIComponent('<body style="font:20px sans-serif;background:#1e1e24;color:#eee;padding:40px"><h1>Test kurzoru</h1><textarea aria-label="Dotaz pro agenta" style="width:600px;height:60px"></textarea> <button>Odeslat</button></body>'));
const box = await page.locator("textarea").boundingBox();
await page.mouse.move(box.x + 50, box.y + 30, { steps: 30 });
await page.mouse.down(); await page.mouse.up();
await page.locator("textarea").pressSequentially("Proč pay.gphoenix.eu hází SSL chybu?", { delay: 40 });
const b2 = await page.locator("button").boundingBox();
await page.mouse.move(b2.x + 20, b2.y + 10, { steps: 25 });
await page.mouse.down(); await page.mouse.up();
await page.waitForTimeout(800);
await page.screenshot({ path: "out/selftest.png" });
const video = page.video();
await context.close();
await rename(await video.path(), "out/selftest.webm");
await browser.close();
console.log("selftest ok");
