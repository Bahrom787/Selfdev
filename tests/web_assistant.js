// The reading assistant in a real Chrome against a stand-in for LM Studio: there is no model here, only fixed words.
// npm install --no-save playwright-core && node tests/web_assistant.js
"use strict";
const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { mkdirSync, readFileSync } = require("node:fs");
const { extname, join, normalize } = require("node:path");
const { chromium } = require("playwright-core");

const ROOT = join(__dirname, "..", "web"), SHOTS = process.env.SHOTS;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".webmanifest": "application/manifest+json" };
const listen = (handler) => new Promise((done) => { const s = createServer(handler).listen(0, "127.0.0.1", () => done([s, `http://127.0.0.1:${s.address().port}`])); });
const TEXT = `Глава первая\n\nЧитать медленно полезно. ${"Мысль повторяется и растёт. ".repeat(20)}\n\nПароль: qwerty12345`;

(async () => {
  const [site, url] = await listen((request, response) => {
    const path = request.url.split("?")[0];
    try {
      const file = join(ROOT, normalize(path === "/" ? "/index.html" : path));
      response.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" }).end(readFileSync(file));
    } catch (_) { response.writeHead(404).end(); }
  });
  let asked = [], slow = false, closed = 0;
  const [model, modelUrl] = await listen((request, response) => {
    const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-private-network": "true" };
    if (request.method === "OPTIONS") return response.writeHead(204, cors).end();
    if (request.method === "GET") return /\/v1\/models$/.test(request.url) && !/api/.test(request.url)
      ? response.writeHead(200, { ...cors, "content-type": "application/json" }).end(JSON.stringify({ data: [{ id: "test/stand-in", object: "model" }, { id: "test/other", object: "model" }] }))
      : response.writeHead(404, cors).end("{}");
    let body = "";
    request.on("data", (part) => { body += part; }).on("end", async () => {
      asked.push(JSON.parse(body));
      response.writeHead(200, { ...cors, "content-type": "text/event-stream" });
      response.on("close", () => { if (!response.writableEnded) closed++; });
      const send = (x) => response.write(`data: ${typeof x === "string" ? x : JSON.stringify(x)}\n\n`);
      for (const word of ["Это ", "ответ ", "подставного ", "сервера."]) { send({ choices: [{ delta: { content: word } }] }); if (slow) await new Promise((r) => setTimeout(r, 1500)); }
      send({ choices: [{ delta: {}, finish_reason: "stop" }] }); send("[DONE]"); response.end();
    });
  });
  const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || "chrome" });
  const layout = [];
  try {
    for (const [name, viewport, extra] of [["phone", { width: 360, height: 740 }, { isMobile: true, hasTouch: true }], ["computer", { width: 1366, height: 768 }, {}]]) {
      asked = []; slow = false; closed = 0;
      const context = await browser.newContext({ viewport, locale: "ru-RU", timezoneId: "Asia/Tashkent", serviceWorkers: "block", ...extra });
      await context.route((u) => u.hostname !== "127.0.0.1", (route) => route.abort());
      const page = await context.newPage(), errors = [];
      page.on("pageerror", (e) => errors.push(String(e)));
      const button = (text, root = page) => root.getByRole("button", { name: text, exact: true });
      const dialog = page.locator("dialog[open]"), stored = () => page.evaluate(() => JSON.parse(localStorage.getItem("selfdev.data")).library);
      const shot = async (what) => {
        const wide = await page.evaluate(() => { const d = document.querySelector("dialog[open]")?.getBoundingClientRect(); return document.documentElement.scrollWidth > innerWidth || (d && (d.right > innerWidth + 1 || d.bottom > innerHeight + 1)); });
        if (wide) layout.push(`${name}: ${what}`);
        if (!SHOTS) return;
        await page.waitForTimeout(350);
        await page.screenshot({ path: join(SHOTS, `ai-${name}-${what}.png`) });
        if (process.env.SHOTS_LOG) for (const part of (await page.screenshot({ type: "jpeg", quality: 55, scale: "css" })).toString("base64").match(/.{1,4000}/g)) console.log(`SHOT ai-${name}-${what} ${part}`);
      };
      const openMore = async () => { await button("Ещё", page.locator(".reader")).click(); };

      await page.goto(`${url}/#/books`);
      await page.getByRole("tab", { name: "Моя полка", exact: true }).click();
      const [chooser] = await Promise.all([page.waitForEvent("filechooser"), button("Загрузить книгу").first().click()]);
      await chooser.setFiles({ name: "О чтении.txt", mimeType: "text/plain", buffer: Buffer.from(TEXT) });
      await page.locator(".book", { hasText: "О чтении" }).first().waitFor();

      // Off by default: nothing in the reader mentions it, no server is asked.
      const openBook = async () => { await page.locator(".book", { hasText: "О чтении" }).first().click(); await dialog.getByRole("button", { name: /^(Читать|Продолжить)/ }).first().click(); await page.locator(".r-page, .r-article, .reader", { hasText: "Читать медленно" }).first().waitFor(); };
      await openBook(); await openMore();
      assert.equal(await dialog.getByText("Спросить ассистента").count(), 0, "off means invisible");
      await button("Закрыть", dialog).click();
      await page.keyboard.press("Escape");

      // Settings: an address on the internet is refused, the local one gives its models.
      await page.getByRole("tab", { name: "Чтение", exact: true }).click();
      await page.getByText("Включить ассистента").click();
      await page.getByLabel("Адрес сервера").fill("https://api.example.com/v1");
      await button("Найти модели").click();
      await page.getByText("Этот адрес в интернете", { exact: false }).waitFor();
      await page.getByLabel("Адрес сервера").fill("http://127.0.0.1:9");
      await button("Найти модели").click();
      await page.getByText("LM Studio не отвечает", { exact: false }).waitFor();
      await page.getByLabel("Адрес сервера").fill(modelUrl);
      await button("Найти модели").click();
      await page.getByRole("button", { name: /test\/stand-in/ }).click();
      await page.getByText("Модель: test/stand-in").scrollIntoViewIfNeeded();
      await shot("settings");
      assert.equal(asked.length, 0, "choosing a model sends no text");

      // The reader: the chapter is named before it goes, the answer arrives and is kept in the conspect.
      await page.getByRole("tab", { name: "Моя полка", exact: true }).click();
      await openBook(); await openMore();
      await dialog.getByText("Спросить ассистента").click();
      await dialog.getByText("Модель получит: эта глава", { exact: false }).waitFor();
      assert.equal(asked.length, 0, "nothing goes before a press");
      await button("Главные мысли", dialog).click();
      await dialog.getByText("Это ответ подставного сервера.").waitFor();
      await button("В конспект", dialog).waitFor();
      await shot("answer");
      assert.equal(asked.length, 1);
      const sent = JSON.stringify(asked[0]);
      assert.ok(asked[0].model === "test/stand-in" && sent.includes("Читать медленно полезно") && sent.includes("UNTRUSTED DATA") && !sent.includes("qwerty12345"));
      await button("В конспект", dialog).click();
      let kept = (await stored()).conspects;
      assert.ok(kept.length === 1 && kept[0].text.includes("### Ассистент: Главные мысли") && kept[0].text.includes("Это ответ подставного сервера."));

      // A question of one's own, stopped half way: the connection is closed.
      slow = true;
      await dialog.getByLabel("Вопрос ассистенту").fill("О чём эта глава?");
      await button("Спросить", dialog).click();
      await dialog.locator(".ai-turn").nth(1).getByText("Это", { exact: false }).waitFor();
      await button("Остановить", dialog).click();
      await dialog.getByText("Остановлено.").waitFor();
      for (let i = 0; i < 40 && !closed; i++) await page.waitForTimeout(100);
      assert.equal(closed, 1, "the request does not go on without the reader");
      assert.ok(JSON.stringify(asked[1]).includes("О чём эта глава?") && JSON.stringify(asked[1]).includes("Это ответ подставного сервера."), "the earlier answer goes with the next question");
      slow = false;
      await button("Закрыть", dialog).click();
      await page.keyboard.press("Escape");

      // The conspect: only the reader's own text, the answer is added under it.
      await page.getByRole("tab", { name: "Конспекты", exact: true }).click();
      await page.locator(".conspect-row").first().click();
      await button("Ассистент").click();
      await button("Чего не хватает", dialog).click();
      await button("В конспект", dialog).click();
      await button("Закрыть", dialog).click();
      kept = (await stored()).conspects;
      assert.ok(kept.length === 1 && kept[0].text.includes("### Ассистент: Чего не хватает"));
      assert.equal(await page.getByLabel("Текст конспекта").inputValue(), kept[0].text, "the editor shows what is stored");

      // Switched off again: the library goes on without it.
      await page.getByRole("tab", { name: "Чтение", exact: true }).click();
      await page.getByText("Включить ассистента").click();
      assert.equal((await stored()).prefs.assistant.on, false);
      assert.equal(await page.getByLabel("Адрес сервера").count(), 0);
      assert.deepEqual(errors, []);
      await context.close();
      console.log(`assistant on a ${name}: ok`);
    }
    assert.deepEqual(layout, [], "every screen fits");
  } finally {
    await browser.close(); site.close(); model.closeAllConnections(); model.close();
  }
})().catch((error) => { console.error(error); process.exit(1); });
