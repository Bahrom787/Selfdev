/* Transfer of records to LIFEOS and 2027go. Pure functions: nothing here changes or deletes SelfDev's own data.
 * The format is described in docs/TRANSFER.md; transfer.py makes exactly the same files on the desktop. */
"use strict";
(function (root) {
  const APP = "SelfDev", KIND = "transfer", FORMAT_VERSION = 1;
  const MOOD_LEVEL = { "😔": 1, "😕": 2, "😐": 3, "🙂": 4, "😊": 5, "🤩": 6 };
  // Personal records leave SelfDev only when the person ticks them.
  const PERSONAL = ["sleep", "diary", "wellbeing"];

  const isStr = (v) => typeof v === "string";
  const isTime = (v) => isStr(v) && /^([01]\d|2[0-3]):[0-5]\d$/.test(v);
  function isDate(v) {
    if (!isStr(v) || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return false;
    const [y, m, d] = v.split("-").map(Number);
    return y >= 1 && m >= 1 && m <= 12 && d >= 1 && d <= new Date(Date.UTC(y < 100 ? 2000 + y : y, m, 0)).getUTCDate();
  }
  const text = (v) => (isStr(v) ? v.trim() : "");

  /** A stable id: the same record gets the same id in every export, so a repeated import can recognise it (FNV-1a, 64 bits). */
  function hash(parts) {
    let h = 0xcbf29ce484222325n;
    for (const byte of new TextEncoder().encode(parts.join("\u0000"))) h = ((h ^ BigInt(byte)) * 0x100000001b3n) & 0xffffffffffffffffn;
    return h.toString(16).padStart(16, "0");
  }
  function ids() {
    const seen = new Map();
    return (kind, ...parts) => {
      const base = hash([kind, ...parts.map((p) => String(p ?? ""))]);
      const n = (seen.get(base) || 0) + 1;
      seen.set(base, n);
      return `${kind}-${base}${n > 1 ? `-${n}` : ""}`;
    };
  }

  /**
   * @param data the stored records of SelfDev; only the fields named here are read
   * @param personal which of PERSONAL the person agreed to take along
   */
  function build(data, personal, now) {
    const id = ids(), records = {}, left = {};
    const take = (name, list, make) => {
      records[name] = [];
      for (const item of Array.isArray(list) ? list : []) {
        const made = item && typeof item === "object" ? make(item) : null;
        if (made) records[name].push(made);
        else left[name] = (left[name] || 0) + 1;
      }
    };
    take("tasks", data.schedule, (t) => {
      const title = text(t.text);
      return title && isDate(t.date) ? { id: id("task", title, t.date), title, date: t.date, done: t.done === true, remindAt: isTime(t.reminder) ? t.reminder : null } : null;
    });
    take("goals", data.goals, (g) => {
      const title = text(g.text), deadline = isDate(g.deadline) ? g.deadline : null;
      return title ? { id: id("goal", title, deadline), title, deadline, done: g.done === true } : null;
    });
    take("habits", data.habits, (h) => {
      const title = text(h.name), days = h.days && typeof h.days === "object" ? h.days : {};
      return title ? { id: id("habit", title), title, doneDates: Object.keys(days).filter((d) => days[d] === true && isDate(d)).sort() } : null;
    });
    if (personal.includes("sleep")) take("sleep", data.sleep, (s) => {
      if (!isDate(s.date) || typeof s.hours !== "number" || !(s.hours >= 0 && s.hours <= 24)) return null;
      const minutes = Math.floor(s.hours * 60 + 0.5), quality = Number.isInteger(s.quality) && s.quality >= 1 && s.quality <= 5 ? s.quality : null;
      return { id: id("sleep", s.date, minutes, quality), date: s.date, minutes, quality };
    });
    if (personal.includes("diary")) take("diary", data.diary, (e) => {
      const body = text(e.text), date = isStr(e.date) ? e.date.slice(0, 10) : "", time = isStr(e.date) ? e.date.slice(11, 16) : "";
      if (!body || !isDate(date)) return null;
      return { id: id("diary", e.date, body), date, time: isTime(time) ? time : null, mood: Object.hasOwn(MOOD_LEVEL, e.mood) ? MOOD_LEVEL[e.mood] : null, text: body, tags: (Array.isArray(e.tags) ? e.tags : []).map(text).filter(Boolean) };
    });
    if (personal.includes("wellbeing")) take("wellbeing", data.burnout_checks, (b) => {
      const date = isStr(b.date) ? b.date.slice(0, 10) : "";
      return isDate(date) && Number.isInteger(b.score) && b.score >= 1 && b.score <= 10 ? { id: id("wellbeing", b.date, b.score), date, score: b.score } : null;
    });
    const counts = Object.fromEntries(Object.entries(records).map(([name, list]) => [name, list.length]));
    return { app: APP, kind: KIND, formatVersion: FORMAT_VERSION, exportedAt: `${now.toISOString().slice(0, 19)}Z`, counts, left, records };
  }
  const toJSON = (file) => `${JSON.stringify(file, null, 2)}\n`;

  const esc = (v) => v.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r\n|\r|\n/g, "\\n");
  /** Lines longer than 75 bytes continue after a space (RFC 5545), never inside a character. */
  function fold(line) {
    const size = (s) => new TextEncoder().encode(s).length;
    const out = [];
    let part = "";
    for (const char of line) {
      if (size(part) + size(char) > (out.length ? 74 : 75)) { out.push(part); part = ""; }
      part += char;
    }
    out.push(part);
    return out.join("\r\n ");
  }
  const nextDay = (date) => { const [y, m, d] = date.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10); };
  const compact = (date) => date.replaceAll("-", "");
  /** What is still open, as a calendar: tasks on their day, goals on the day of their deadline. Times have no zone: they mean the reader's own. */
  function toICS(file) {
    const stamp = file.exportedAt.replace(/[-:]/g, "");
    const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SelfDev//Transfer//RU", "CALSCALE:GREGORIAN"];
    const add = (id, title, date, time) => {
      lines.push("BEGIN:VEVENT", `UID:${id}@selfdev`, `DTSTAMP:${stamp}`, `SUMMARY:${esc(title)}`);
      if (time && time < "23:59") {
        const end = Math.min(Number(time.slice(0, 2)) * 60 + Number(time.slice(3)) + 15, 23 * 60 + 59);
        const hm = `${String(Math.floor(end / 60)).padStart(2, "0")}${String(end % 60).padStart(2, "0")}`;
        lines.push(`DTSTART:${compact(date)}T${time.replace(":", "")}00`, `DTEND:${compact(date)}T${hm}00`);
        lines.push("BEGIN:VALARM", "ACTION:DISPLAY", `DESCRIPTION:${esc(title)}`, "TRIGGER:-PT0M", "END:VALARM");
      } else lines.push(`DTSTART;VALUE=DATE:${compact(date)}`, `DTEND;VALUE=DATE:${compact(nextDay(date))}`);
      lines.push("END:VEVENT");
    };
    for (const t of file.records.tasks) if (!t.done) add(t.id, t.title, t.date, t.remindAt);
    for (const g of file.records.goals) if (!g.done && g.deadline) add(g.id, `Цель: ${g.title}`, g.deadline, null);
    lines.push("END:VCALENDAR");
    return `${lines.map(fold).join("\r\n")}\r\n`;
  }

  const api = { build, toJSON, toICS, PERSONAL, FORMAT_VERSION };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.SelfDevTransfer = api;
})(typeof self === "undefined" ? this : self);
