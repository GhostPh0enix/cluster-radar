// Records the demo video of Cluster Radar with Playwright: one video file per scene, Full HD, a visible cursor
// (cursor.js), slow mouse moves and typing. Run it in the Playwright Docker image, see README.md.
//
//   node record.mjs metriky|certifikat|porucha|all
//
// Credentials come only from environment variables (video/.env, never in Git):
//   RADAR_USER, RADAR_PASS      basic auth of https://radar.gphoenix.eu
//   GRAFANA_USER, GRAFANA_PASS  login of https://grafana.gphoenix.eu
// The MUNI network blocks an IP after repeated failed connections (CLAUDE.md), so the script never retries.
import { chromium } from "playwright";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";

const RADAR = process.env.RADAR_URL || "https://radar.gphoenix.eu";
const GRAFANA = process.env.GRAFANA_URL || "https://grafana.gphoenix.eu";
const SIZE = { width: 1920, height: 1080 };
const OUT = path.resolve("out");

// The questions typed in the video. Each can be changed by an environment variable without editing the script.
const Q_METRICS = process.env.Q_METRICS || "Nefungují mi metriky ze služby reviews v namespace shop. Proč?";
const Q_CERT = process.env.Q_CERT || "Proč pay.gphoenix.eu hází SSL chybu?";
const Q_CHAOS = process.env.Q_CHAOS ||
  "Otestuj náhodný výpadek některých částí služeb storefront a orders-api zároveň. Zjistíme to?";

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// need reads a credential. A .env file written on Windows can have quotes and CRLF line ends, and docker --env-file
// keeps both in the value, so they are removed here.
function need(name) {
  const value = (process.env[name] || "").trim().replace(/^(["'])(.*)\1$/, "$2");
  if (!value) throw new Error(`missing environment variable ${name} (see README.md)`);
  return value;
}

// moveTo glides the mouse to the middle of an element, like a person would, and waits a moment.
async function moveTo(page, locator, pauseMs = 500) {
  await locator.scrollIntoViewIfNeeded();
  const box = await locator.boundingBox();
  if (!box) throw new Error(`element is not visible: ${locator}`);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 30 });
  await sleep(pauseMs);
}

async function click(page, locator) {
  await moveTo(page, locator, 300);
  await page.mouse.down();
  await sleep(80);
  await page.mouse.up();
  await sleep(500);
}

// ask types a question into the chat of the current page and waits until the agent answers.
async function ask(page, question) {
  const input = page.getByLabel("Dotaz pro agenta").last();
  await click(page, input);
  await input.pressSequentially(question, { delay: 55 });
  await sleep(600);
  await page.keyboard.press("Enter");
  // "Agent prověřuje…" shows while the agent works. The answer can take 15 to 60 s.
  await page.locator(".chat-running").last().waitFor({ state: "visible", timeout: 20_000 });
  await page.locator(".chat-running").waitFor({ state: "detached", timeout: 180_000 });
  await sleep(1000);
  const answer = page.locator(".msg-text").last();
  await moveTo(page, answer, 2500);
  return answer;
}

// grafanaLogin signs in once in a context that is NOT recorded and saves the cookies for the recorded scenes.
async function grafanaLogin(browser) {
  const statePath = path.join(OUT, "grafana-state.json");
  const context = await browser.newContext({ viewport: SIZE, locale: "cs-CZ", ignoreHTTPSErrors: false });
  const page = await context.newPage();
  await page.goto(`${GRAFANA}/login`);
  await page.locator('input[name="user"]').fill(need("GRAFANA_USER"));
  await page.locator('input[name="password"]').fill(need("GRAFANA_PASS"));
  await page.locator('input[name="password"]').press("Enter");
  try {
    await page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 30_000 });
  } catch (e) {
    // A screenshot of the login page shows why (for example a wrong password or an SSO only login). No retry.
    await page.screenshot({ path: path.join(OUT, "grafana-login.png") });
    await context.close();
    throw new Error(`Grafana login failed, see out/grafana-login.png (${e.message.split("\n")[0]})`);
  }
  await context.storageState({ path: statePath });
  await context.close();
  return statePath;
}

async function sceneMetrics(page) {
  // Grafana: the dashboard of the e-shop services, service reviews has no data.
  await page.goto(`${GRAFANA}/d/prazirna-sluzby/?orgId=1&var-namespace=shop&var-service=reviews&from=now-1h&to=now`);
  await page.getByText("Stav sběru metrik").first().waitFor({ timeout: 30_000 });
  await sleep(2500);
  await moveTo(page, page.getByText("Stav sběru metrik").first(), 1500);
  await moveTo(page, page.getByText("Požadavky/s").first(), 1500);
  await moveTo(page, page.getByText("Latence p95").first(), 2000);

  // Cluster Radar: the agent finds the cause.
  await page.goto(`${RADAR}/moduly/diagnostika-metrik`);
  await page.getByLabel("Dotaz pro agenta").last().waitFor({ timeout: 30_000 });
  await sleep(1500);
  // A new thread, so the video shows no older conversation above the answer.
  await click(page, page.getByText("Nové vlákno").first());
  await ask(page, Q_METRICS);
  await sleep(3000);
}

async function sceneCertificate(page) {
  // The browser shows the certificate error of the shop's payment page.
  await page.goto("https://pay.gphoenix.eu/").catch(() => {});
  await sleep(4500);

  // Cluster Radar: certificates, ask the agent why.
  await page.goto(`${RADAR}/moduly/certifikaty`);
  await page.getByText("pay.gphoenix.eu").first().waitFor({ timeout: 30_000 });
  await sleep(1500);
  await moveTo(page, page.getByText("pay.gphoenix.eu").first(), 1200);
  await click(page, page.getByTitle("Zeptat se agenta na to, co je na stránce"));
  await ask(page, Q_CERT);
  await sleep(3000);
}

async function sceneChaos(page) {
  // Cluster Radar: the agent designs a fault test for two services at once. Nothing is started.
  await page.goto(`${RADAR}/moduly/rizena-porucha`);
  await page.getByText("Nový test").first().waitFor({ timeout: 30_000 });
  await sleep(1500);
  await click(page, page.getByText("Nový test").first());
  await ask(page, Q_CHAOS);
  const proposal = page.locator(".chat-panel").getByText(/Spustit|Uložit/).first();
  if (await proposal.count()) await moveTo(page, proposal, 2500);
  await sleep(3000);
}

const SCENES = { metriky: sceneMetrics, certifikat: sceneCertificate, porucha: sceneChaos };

async function record(browser, name, grafanaState) {
  const context = await browser.newContext({
    viewport: SIZE,
    deviceScaleFactor: 1,
    locale: "cs-CZ",
    timezoneId: "Europe/Prague",
    colorScheme: "dark",
    httpCredentials: { username: need("RADAR_USER"), password: need("RADAR_PASS"), origin: RADAR },
    storageState: grafanaState,
    recordVideo: { dir: OUT, size: SIZE },
  });
  await context.addInitScript({ content: await readFile(new URL("./cursor.js", import.meta.url), "utf8") });
  const page = await context.newPage();
  const started = Date.now();
  let error = null;
  try {
    await SCENES[name](page);
  } catch (e) {
    error = e;
  }
  const video = page.video();
  await context.close();
  const target = path.join(OUT, `${name}.webm`);
  await rename(await video.path(), target);
  console.log(`${name}: ${target} (${Math.round((Date.now() - started) / 1000)} s)${error ? `, ERROR ${error.message}` : ""}`);
  return !error;
}

async function main() {
  const which = process.argv[2] || "all";
  const names = which === "all" ? Object.keys(SCENES) : which.split(",");
  if (!names.every((n) => SCENES[n])) throw new Error(`unknown scene "${which}", use ${Object.keys(SCENES).join("|")}|all`);
  await mkdir(OUT, { recursive: true });

  // A browser with a window (on the virtual screen of xvfb-run) draws the certificate error page, headless does not.
  const browser = await chromium.launch({ headless: process.env.HEADED !== "1", args: ["--lang=cs-CZ"] });
  let ok = true;
  try {
    const grafanaState = names.includes("metriky") ? await grafanaLogin(browser) : undefined;
    for (const name of names) ok = (await record(browser, name, grafanaState)) && ok;
  } finally {
    await browser.close();
    // The saved Grafana cookies are a secret: remove them after the run.
    await writeFile(path.join(OUT, "grafana-state.json"), "{}").catch(() => {});
  }
  process.exitCode = ok ? 0 : 1;
}

main().catch((e) => { console.error(e.message); process.exitCode = 1; });
