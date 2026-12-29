// node tests/transfer.test.js: the rules of the transfer files, and that Python makes exactly the same ones.
"use strict";
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const T = require("../web/transfer.js");

const INPUT = join(__dirname, "transfer_input.json");
const source = readFileSync(INPUT, "utf8");
const now = new Date("2026-12-28T15:00:00Z");
const data = JSON.parse(source);

const plain = T.build(data, [], now);
assert.deepEqual(plain.counts, { tasks: 5, goals: 3, habits: 2 }, "personal records stay out unless ticked");
assert.deepEqual(plain.left, { tasks: 2 }, "what could not be taken is counted, not hidden");
assert.equal(JSON.stringify(data), JSON.stringify(JSON.parse(source)), "SelfDev's own records are not changed");
const all = T.build(data, T.PERSONAL, now);
assert.deepEqual(all.counts, { tasks: 5, goals: 3, habits: 2, sleep: 2, diary: 2, wellbeing: 1 });
for (const secret of ["NOT-A-REAL-KEY", "openai", "СЕКРЕТНЫЙ", "chat_history", "Книга остаётся"]) assert.ok(!T.toJSON(all).includes(secret), `${secret} must never leave`);
for (const personal of ["вторая строка", "minutes", "score"]) assert.ok(!T.toJSON(plain).includes(personal));

// Ids: the same on a repeated export, different for two equal records, not dependent on "done".
const idsOf = (file) => Object.values(file.records).flat().map((r) => r.id);
assert.deepEqual(idsOf(T.build(data, T.PERSONAL, new Date("2027-05-01T00:00:00Z"))), idsOf(all));
assert.equal(new Set(idsOf(all)).size, idsOf(all).length);
const done = structuredClone(data);
done.schedule[0].done = true;
assert.equal(T.build(done, [], now).records.tasks[0].id, plain.records.tasks[0].id);
assert.deepEqual(all.records.habits[0].doneDates, ["2026-12-26", "2026-12-27"]);

const ics = T.toICS(all);
assert.equal(ics.match(/BEGIN:VEVENT/g).length, 5, "open tasks and open goals with a date");
assert.ok(ics.split("\r\n").every((line) => Buffer.byteLength(line) <= 75));
const unfolded = ics.replace(/\r\n /g, "");
assert.ok(unfolded.includes("SUMMARY:Сдать эссе\\; проверить\\, отправить\\\\файл"));
assert.ok(unfolded.includes("DTSTART:20270111T183000\r\nDTEND:20270111T184500"));
assert.ok(unfolded.includes("DTSTART:20270228T235000\r\nDTEND:20270228T235900"));
assert.ok(unfolded.includes("DTSTART;VALUE=DATE:20271231\r\nDTEND;VALUE=DATE:20280101"));
assert.ok(!ics.includes("вторая строка"), "a diary never goes into the calendar");
assert.deepEqual(T.build({}, T.PERSONAL, now).counts, { tasks: 0, goals: 0, habits: 0, sleep: 0, diary: 0, wellbeing: 0 });

const python = spawnSync(process.env.PYTHON || "python3", ["-c", `
import json, sys
from datetime import datetime, timezone
sys.path.insert(0, sys.argv[1])
import transfer
data = json.load(open(sys.argv[2], encoding="utf-8"))
now = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)
file = transfer.build(data, transfer.PERSONAL, now=now)
sys.stdout.buffer.write(json.dumps([transfer.to_json(file), transfer.to_ics(file), transfer.to_json(transfer.build(data, now=now))]).encode())
`, join(__dirname, ".."), INPUT], { encoding: "utf8" });
assert.equal(python.status, 0, python.stderr);
assert.deepEqual(JSON.parse(python.stdout), [T.toJSON(all), ics, T.toJSON(plain)], "desktop and web make the same files");
console.log("transfer: ok");
