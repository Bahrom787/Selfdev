/* SelfDev library (web): the reading assistant. It talks only to a model that the reader runs on this computer
 * or in the home network, through the shared AI layer in vendor/ai-core. Off until it is switched on in «Чтение»;
 * the rest of the library never depends on it. Rules and wording live in library-core.js. */
"use strict";

const AI_SERVERS = { lmstudio: "LM Studio", magnitude: "Magnitude", ollama: "Ollama", "openai-compatible": "Другой сервер в стиле OpenAI" };
let aiCore = null;
/** The shared layer is loaded when it is first needed. One gateway, so requests to one server wait their turn. */
async function aiLayer() {
  if (!aiCore) {
    try {
      const core = await import("./vendor/ai-core/index.js");
      aiCore = { core, gateway: new core.Gateway(core.fetchTransport()) };
    } catch (_) { throw new LibError("Модуль ассистента не загрузился. Проверь интернет и открой страницу заново."); }
  }
  return aiCore;
}
const aiPrefs = () => prefs().assistant;
const aiReady = () => aiPrefs().on === true && !!aiPrefs().model;
/** Where the chosen server is. An address on the internet is refused: books and notes stay at home. */
function aiConnection(core, a = aiPrefs()) {
  const conn = core.connection({ kind: AI_SERVERS[a.kind] ? a.kind : "lmstudio", base_url: a.base_url || "", model: a.model || "" });
  if (conn.network === "internet") throw new LibError("Этот адрес в интернете. Ассистент библиотеки работает только с моделью на этом компьютере или в домашней сети.");
  return conn;
}
/** What to do, not only what went wrong: a browser hides the reason, so the usual ones are named. */
function aiProblem(core, error, conn) {
  if (error instanceof LibError) return error.message;
  if (!(error instanceof core.AiError)) return "Что-то пошло не так. Попробуй ещё раз.";
  if (error.code !== "unreachable") return core.message(error, "ru", { name: conn?.name, model: conn?.model });
  if (conn?.kind === "magnitude" && conn.network === "this-device" && !/^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname))
    return "Magnitude отвечает только страницам с самого компьютера, а не сайтам. Используй SelfDev для компьютера или LM Studio.";
  if (conn?.network === "private-network" && location.protocol === "https:")
    return "Браузер не пускает сайт к серверам домашней сети. Открой SelfDev на том компьютере, где запущена модель.";
  return conn?.kind === "lmstudio"
    ? "LM Studio не отвечает. Включи сервер во вкладке Developer и Enable CORS в его настройках. Если браузер спросит про доступ к локальной сети, разреши. Safari к программам на компьютере не пускает, нужен Chrome или Edge."
    : `${conn?.name || "Сервер"} не отвечает. Проверь, что программа запущена и разрешает запросы со страниц. Если браузер спросит про доступ к локальной сети, разреши.`;
}

/* ================================================================ settings */
function assistantCard() {
  const box = card("assistant-card");
  const draw = () => {
    const a = aiPrefs(), set = (values) => update((d) => { const p = LC.lib(d).prefs; p.assistant = { ...p.assistant, ...values }; });
    const status = h("p", { class: "muted small", role: "status", style: { margin: 0 } }, a.model ? `Модель: ${a.model}` : "Нажми «Найти модели» и выбери одну.");
    const list = h("div", { class: "list tight" });
    const address = input({ type: "url", value: a.base_url, placeholder: "Обычный адрес программы", "aria-label": "Адрес сервера", inputmode: "url" });
    const find = async () => {
      let core, conn;
      findBtn.disabled = true; list.replaceChildren(); status.textContent = "Спрашиваю сервер…"; status.classList.remove("bad-text");
      try {
        set({ base_url: address.value.trim() });
        const ai = await aiLayer();
        core = ai.core; conn = aiConnection(core);
        const answer = await ai.gateway.check(conn);
        if (answer.error) throw answer.error;
        if (!box.isConnected) return;
        status.textContent = answer.models.length ? "Выбери модель:" : "Сервер отвечает, но моделей в нём нет. Скачай модель в самой программе.";
        list.replaceChildren(...answer.models.map((m) => h("button", { type: "button", class: "item compact toc-link", "aria-pressed": String(m.id === aiPrefs().model), onclick: () => { set({ model: m.id }); draw(); toast("Ассистент готов"); } },
          h("span", { class: "grow stack tight" }, h("b", { class: "title" }, m.name || m.id), h("span", { class: "muted small" }, [m.loaded === true ? "загружена" : m.loaded === false ? "загрузится с первым вопросом" : "", core.windowOf(m) ? `контекст ${core.windowOf(m).toLocaleString("ru-RU")}` : "", m.quantization].filter(Boolean).join(" · "))))));
      } catch (e) {
        status.textContent = core && e instanceof core.AiError ? aiProblem(core, e, conn) : e instanceof LibError ? e.message : "Не получилось спросить сервер.";
        status.classList.add("bad-text");
      } finally { findBtn.disabled = false; }
    };
    const findBtn = btn("Найти модели", find, { kind: "outline", icon: "search" });
    setKids(box, h("b", null, "Локальный ассистент"),
      h("p", { class: "muted small", style: { margin: 0 } }, "Объясняет отрывок, коротко излагает главу, помогает с конспектом. Текст уходит только в модель, запущенную на этом компьютере или в домашней сети, и только когда ты сам спросишь. Без ассистента библиотека работает как обычно."),
      h("label", { class: "switch" }, h("input", { type: "checkbox", checked: a.on === true, onchange: (e) => { set({ on: e.target.checked }); draw(); } }), "Включить ассистента"),
      a.on === true ? [h("div", { class: "stack tight" }, h("span", { class: "muted small" }, "Программа с моделью"),
        h("select", { class: "input compact", style: { width: "auto" }, "aria-label": "Программа с моделью", onchange: (e) => { set({ kind: e.target.value, base_url: "", model: "" }); draw(); } }, Object.entries(AI_SERVERS).map(([v, t]) => h("option", { value: v, selected: a.kind === v }, t)))),
      address, h("div", { class: "row" }, findBtn), status, list] : null);
  };
  draw();
  return box;
}

/* ================================================================ conversation */
/** What can be asked about in the reader: the selected words first, then the page or the chapter. */
async function readerMaterials(selected = "") {
  const title = RD.item.title, out = [];
  if (selected.trim()) out.push({ key: "selection", label: "Выделенное", title, text: selected.trim(), outside: true });
  if (RD.kind === "pdf") {
    const n = RD.pageNo, content = await (await RD.pdf.getPage(n)).getTextContent();
    out.push({ key: "page", label: `Страница ${n}`, title: `${title}, страница ${n}`, text: content.items.map((i) => i.str + (i.hasEOL ? "\n" : "")).join(""), outside: true });
  } else {
    const c = RD.book.chapters[RD.chapter];
    out.push({ key: "chapter", label: "Эта глава", title: `${title}, ${c.title || `глава ${RD.chapter + 1}`}`, text: c.blocks.map((b) => (b.t === "img" ? "" : LF.plain(b.h))).filter(Boolean).join("\n"), outside: true });
  }
  return out;
}
async function readerAssistant(selected = "") {
  clearSelection();
  if (!aiReady()) return assistantOff();
  const materials = await readerMaterials(selected).catch(() => []);
  if (!RD) return;
  assistantDialog({ materials, tasks: ["explain", "summary", "ideas", "questions"], keep: (d, label, text) => LC.keepAnswer(d, { book: RD.item.id, label, text }), book: RD.item.id });
}
function assistantOff() {
  openDialog("Ассистент выключен", h("p", { style: { margin: 0 } }, "Он работает с моделью на твоём компьютере. Включить и выбрать модель можно в библиотеке, вкладка «Чтение»."), [btn("Понятно", closeDialog)]);
}
/** `materials` are texts to choose from, `keep` puts an answer where it belongs. Nothing is sent before a press. */
function assistantDialog({ materials, tasks, keep }) {
  let chosen = materials.find((m) => m.text.trim()), run = null, turns = [];
  const answers = h("div", { class: "stack ai-answers" }), status = h("p", { class: "muted small", role: "status", style: { margin: 0 } });
  const ask = h("textarea", { class: "input ai-ask", rows: 2, placeholder: "Свой вопрос по этому тексту", "aria-label": "Вопрос ассистенту", maxlength: 4000 });
  const size = () => { status.textContent = chosen ? `Модель получит: ${chosen.label.toLowerCase()}, ${Math.min(chosen.text.length, LC.ASSISTANT_LIMIT).toLocaleString("ru-RU")} знаков.` : "Здесь нет текста: похоже, это скан или картинка."; };
  const stopBtn = btn("Остановить", () => run?.abort(), { kind: "outline" }), sendBtn = btn("Спросить", () => send(ask.value.trim().slice(0, 60), ask.value), { icon: "right" });
  const controls = h("div", { class: "row" }, tasks.map((t) => h("button", { type: "button", class: "pill-btn", onclick: () => send(...LC.ASSISTANT_TASKS[t]) }, LC.ASSISTANT_TASKS[t][0])));
  const busy = (on) => { for (const b of [...controls.children, sendBtn]) b.disabled = on || !chosen; stopBtn.style.display = on ? "" : "none"; };
  async function send(label, question) {
    if (run || !chosen || !question.trim()) return;
    const mine = run = new AbortController(), body = h("div", { class: "ai-text" }), notes = h("p", { class: "muted small", style: { margin: 0 } }), foot = h("div", { class: "row" });
    const asked = question.trim();
    answers.append(h("section", { class: "ai-turn stack tight" }, h("b", null, label), body, notes, foot));
    busy(true); status.textContent = "Модель читает текст…";
    let core, conn, text = "", done = false;
    try {
      const ai = await aiLayer();
      core = ai.core; conn = aiConnection(core);
      const allowed = { read: { documents: "private-network", notes: "private-network" } };
      const frame = core.gather([{ category: chosen.outside ? "documents" : "notes", title: chosen.title, text: chosen.text.slice(0, LC.ASSISTANT_LIMIT), outside: !!chosen.outside }], allowed, conn.network).text;
      const info = (await ai.gateway.models(conn, null, { model: conn.model, signal: mine.signal }).catch(() => [])).find((m) => m.id === conn.model);
      for await (const e of ai.gateway.stream({ connection: conn, messages: LC.assistantMessages(frame, asked, turns), signal: mine.signal, ...(info ? { info } : {}) })) {
        if (e.kind === "text") { text += e.text; body.textContent = text; status.textContent = "Модель отвечает…"; }
        else if (e.kind === "reasoning" && !text) status.textContent = "Модель думает…";
        else if (e.kind === "notice" && e.data.kind === "context-shortened") notes.textContent = "Текст не поместился в модель целиком: взято начало.";
        else if (e.kind === "notice" && e.data.kind === "secrets-removed") notes.textContent = `${notes.textContent} Похожее на пароли и номера карт скрыто от модели.`.trim();
        else if (e.kind === "done") done = true;
      }
      turns = [...turns, [asked, text]].slice(-4);
      if (ask.value.trim() === asked) ask.value = "";
      size();
    } catch (e) {
      const stopped = mine.signal.aborted;
      status.textContent = stopped ? "Остановлено." : core ? aiProblem(core, e, conn) : e.message;
      status.classList.toggle("bad-text", !stopped);
      if (!text) body.textContent = stopped ? "Ответа нет." : "Не получилось.";
      else notes.textContent = `Ответ не закончен. ${notes.textContent}`.trim();
    } finally {
      run = null;
      if (done) status.classList.remove("bad-text");
      if (text.trim()) foot.append(btn("В конспект", (ev) => { const b = ev.currentTarget; try { update((d) => keep(d, label, text)); b.disabled = true; toast("Ответ добавлен в конспект"); } catch (err) { toast(err.message, false); } }, { kind: "outline", icon: "plus" }),
        btn("Копировать", () => navigator.clipboard?.writeText(text).then(() => toast("Скопировано")).catch(() => toast("Браузер не дал скопировать", false)), { kind: "quiet", icon: "copy" }));
      busy(false);
    }
  }
  const pick = (m) => { run?.abort(); chosen = m; turns = []; answers.replaceChildren(); for (const b of choice.children) b.setAttribute("aria-pressed", String(b.dataset.key === m.key)); size(); busy(!!run); };
  const choice = materials.length > 1 ? h("div", { class: "row", role: "group", "aria-label": "О каком тексте спрашиваем" }, materials.map((m) =>
    h("button", { type: "button", class: "pill-btn", "data-key": m.key, "aria-pressed": String(m === chosen), disabled: !m.text.trim(), onclick: () => pick(m) }, m.label))) : null;
  openDialog("Ассистент", h("div", { class: "stack" }, choice, controls, answers, ask, status, h("p", { class: "muted small", style: { margin: 0 } }, `Модель ${aiPrefs().model} на твоём компьютере. Она может ошибаться, проверяй по книге.`)),
    [btn("Закрыть", closeDialog, { kind: "quiet" }), stopBtn, sendBtn]);
  document.getElementById("dialog").addEventListener("close", () => run?.abort(), { once: true });
  size(); busy(false);
}
