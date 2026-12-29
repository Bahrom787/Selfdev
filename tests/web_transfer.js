// The web app in a real Chrome: frozen trackers keep working, the transfer files are right, nothing stored changes.
// npm install --no-save playwright-core && node tests/web_transfer.js
"use strict";
const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { readFileSync } = require("node:fs");
const { extname, join, normalize } = require("node:path");
const { chromium } = require("playwright-core");

const ROOT = join(__dirname, "..", "web");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".webmanifest": "application/manifest+json" };
const records = JSON.parse(readFileSync(join(__dirname, "transfer_input.json"), "utf8"));
const FROZEN = ["tasks", "calendar", "goals", "habits", "sleep", "diary", "mood"];

(async () => {
  const server = createServer((request, response) => {
    const path = request.url.split("?")[0];
    try {
      const file = join(ROOT, normalize(path === "/" ? "/index.html" : path));
      response.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" }).end(readFileSync(file));
    } catch (_) { response.writeHead(404).end(); }
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  const url = `http://127.0.0.1:${server.address().port}/`;
  const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || "chrome" });
  try {
    for (const viewport of [{ width: 360, height: 740 }, { width: 1366, height: 768 }]) {
      const context = await browser.newContext({ viewport, locale: "ru-RU", timezoneId: "Asia/Tashkent" });
      await context.route((u) => u.hostname !== "127.0.0.1", (route) => route.abort()); // the library asks nobody during this test
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", (error) => errors.push(String(error)));
      await page.addInitScript((value) => { if (!localStorage.getItem("selfdev.data")) localStorage.setItem("selfdev.data", value); }, JSON.stringify(records));
      await page.goto(url);
      const stored = () => page.evaluate(() => localStorage.getItem("selfdev.data"));
      const before = JSON.parse(await stored());

      for (const id of ["home", "books", "pomodoro", "water", "quotes", "settings", ...FROZEN]) {
        await page.evaluate((hash) => { location.hash = hash; }, `#/${id}`);
        await page.waitForFunction((hash) => document.querySelector('[aria-current="page"]') && location.hash === hash, `#/${id}`);
        await page.locator(".view").first().waitFor();
        if (id === "books") await page.getByText("показаны встроенные книги").waitFor(); // no source answers: the built-in shelf is there
        if (id === "books") await page.waitForFunction(() => JSON.parse(localStorage.getItem("selfdev.data")).library?.book_of_day); // picked once a day, a moment after the shelf appears
        assert.equal(await page.locator(".frozen-note").count(), FROZEN.includes(id) ? 1 : 0, `${id}: note`);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${id}: wider than ${viewport.width}px`);
      }
      // A frozen tracker still takes and keeps new records.
      await page.evaluate(() => { location.hash = "#/tasks"; });
      await page.getByLabel("Задача", { exact: true }).fill("Новая задача после заморозки");
      await page.getByRole("button", { name: "Добавить", exact: true }).click();
      await page.getByText("Новая задача после заморозки").waitFor();
      assert.equal(JSON.parse(await stored()).schedule.length, before.schedule.length + 1);

      await page.locator(".frozen-note").getByRole("button", { name: "Передать" }).click();
      const card = page.locator(".transfer");
      await card.waitFor();
      const kept = await stored();
      const preview = card.locator(".note").first();
      assert.match(await preview.innerText(), /задачи: 6, цели: 3, привычки: 2\..*задачи: 2\./);
      const save = async (name) => {
        const [download] = await Promise.all([page.waitForEvent("download"), card.getByRole("button", { name, exact: true }).click()]);
        return { name: download.suggestedFilename(), text: readFileSync(await download.path(), "utf8") };
      };
      const plain = await save("Все записи");
      assert.match(plain.name, /^selfdev-transfer-\d{4}-\d{2}-\d{2}\.json$/);
      assert.deepEqual(Object.keys(JSON.parse(plain.text).records), ["tasks", "goals", "habits"]);
      await card.getByLabel("Дневник и настроение").check();
      assert.match(await preview.innerText(), /дневник: 2/);
      const withDiary = await save("Все записи");
      assert.equal(JSON.parse(withDiary.text).records.diary.length, 2);
      const calendar = await save("Файл календаря");
      assert.match(calendar.name, /\.ics$/);
      assert.equal(calendar.text.match(/BEGIN:VEVENT/g).length, 6);
      const backup = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Экспортировать копию" }).click()]);
      const backupText = readFileSync(await backup[0].path(), "utf8");
      for (const text of [plain.text, withDiary.text, calendar.text, backupText]) assert.ok(!text.includes("NOT-A-REAL-KEY"), "a key never leaves");
      assert.ok(backupText.includes("Книга остаётся в SelfDev"), "the full copy still holds everything else");
      assert.equal(await stored(), kept, "transfer changes nothing in SelfDev");
      assert.deepEqual(errors, []);
      await context.close();
    }
  } finally {
    await browser.close();
    server.close();
  }
  console.log("web transfer: ok");
})().catch((error) => { console.error(error); process.exit(1); });
