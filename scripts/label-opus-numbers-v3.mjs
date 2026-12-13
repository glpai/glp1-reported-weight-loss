// Second judge for numbers prompt v3: Claude Opus 5.5 marks 8 fields right or wrong on the same 100 posts as the first numbers check.
// weeks_on_drug is the value worked out by numbers-v3.mjs from the copied duration or start date.
// Usage: node label-opus-numbers-v3.mjs --in penn/pilot/numbers-v3-haiku.jsonl --out penn/labels/opus-numbers-v3-haiku.jsonl
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { SYSTEM as RULES, userMessage } from "./numbers-v3.mjs";

const ROOT = path.join(os.homedir(), ".glpai/experience-library"), MODEL = "claude-opus-5-5";
const arg = (name, fallback) => { const i = process.argv.indexOf("--" + name); return i > 0 ? process.argv[i + 1] : fallback; };
const env = Object.fromEntries(fs.readFileSync(path.join(os.homedir(), ".glpai/anthropic.env"), "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
const headers = { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" };
if (env.ANTHROPIC_WORKSPACE_ID) headers["anthropic-workspace-id"] = env.ANTHROPIC_WORKSPACE_ID;
const lines = (file) => (fs.existsSync(path.resolve(ROOT, file)) ? fs.readFileSync(path.resolve(ROOT, file), "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) : []);
const text = new Map(lines("penn/pilot/sample-paper.jsonl").map((r) => [r.id, r]));
const OUT = arg("out"), done = new Set(lines(OUT).map((r) => r.id)), todo = lines(arg("in")).filter((r) => r.numbers && !done.has(r.id));
export const FIELDS = ["drug", "weeks_on_drug", "dose_mg", "start_weight", "current_weight", "weight_lost", "loss_counted_from", "type2_diabetes"];
const SYSTEM = `You check another model's work. That model read one Reddit post by a person who takes, or took, a GLP-1 medication and filled in a form under the rules below. A program then worked out weeks_on_drug from the duration or start date the model copied (1 month = 4.345 weeks; a start date with no day counts from the 15th; a month with no year means the most recent such month before the posting date).

You get the post and the values for eight fields. For each field decide whether the value is right.
- "right": it matches what the post states under the rules. An empty value (null, "not_stated", "unknown") is right when the post does not state that field.
- "wrong": it differs from what the post states under the rules, or the post states the field and the value is empty, or the value is something the post does not state.
- weeks_on_drug is right when it is within 2 weeks or 10% (whichever is larger) of the total time on the medication the post supports; it must be empty when the post gives neither a duration nor a start date for the total time on the medication.
- weight_lost may be worked out as start weight minus current weight when the author writes no amount; that is right under the rules.
For every field give the value you would write ("correct", as text; "null" or "not_stated" when the post does not state it) and, when you mark it wrong, a one-sentence reason quoting the post.

THE RULES THE MODEL WAS GIVEN
${RULES}`;
const SCHEMA = { type: "object", properties: { fields: { type: "array", items: { type: "object", properties: { key: { type: "string", enum: FIELDS }, mark: { type: "string", enum: ["right", "wrong"] }, correct: { type: "string" }, reason: { type: "string" } }, required: ["key", "mark", "correct", "reason"], additionalProperties: false } } }, required: ["fields"], additionalProperties: false };
const usage = { input: 0, cacheRead: 0, output: 0 }, sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function ask(content) {
  const body = JSON.stringify({ model: MODEL, max_tokens: 8000, thinking: { type: "adaptive" }, system: [{ type: "text", text: SYSTEM, cache_control: { type: "ephemeral" } }], output_config: { format: { type: "json_schema", schema: SCHEMA } }, messages: [{ role: "user", content }] });
  for (let attempt = 0; ; attempt += 1) {
    let res, json;
    try { res = await fetch("https://api.anthropic.com/v1/messages", { method: "POST", headers, body, signal: AbortSignal.timeout(240000) }); json = await res.json(); }
    catch (error) { if (attempt >= 5) throw error; await sleep(2000 * 2 ** attempt); continue; }
    if (res.ok) { usage.input += json.usage.input_tokens; usage.cacheRead += json.usage.cache_read_input_tokens ?? 0; usage.output += json.usage.output_tokens; if (json.stop_reason !== "end_turn") throw new Error(`stop ${json.stop_reason}`); return JSON.parse(json.content.filter((b) => b.type === "text").map((b) => b.text).join("")); }
    if ((res.status === 429 || res.status >= 500) && attempt < 6) { await sleep(Number(res.headers.get("retry-after") ?? 0) * 1000 || 2000 * 2 ** attempt); continue; }
    throw new Error(`${res.status} ${JSON.stringify(json).slice(0, 400)}`);
  }
}
let cursor = 0, failed = 0;
await Promise.all(Array.from({ length: 6 }, async () => {
  while (cursor < todo.length) {
    const row = todo[cursor++], n = row.numbers;
    const shown = { drug: n.drug, weeks_on_drug: row.derived.weeks, dose_mg: n.dose_mg, start_weight: n.start_weight, current_weight: n.current_weight, weight_lost: n.weight_lost, loss_counted_from: n.loss_counted_from, type2_diabetes: n.type2_diabetes };
    try {
      const a = await ask(`THE POST\n${userMessage(text.get(row.id))}\n\nTHE VALUES (weight unit: ${n.weight_unit}; the model copied duration ${n.duration_number ?? "none"} ${n.duration_unit}, start date month ${n.start_month} year ${n.start_year} day ${n.start_day})\n${JSON.stringify(shown, null, 1)}`);
      const by = Object.fromEntries(a.fields.map((f) => [f.key, f])); if (FIELDS.some((k) => !by[k])) throw new Error("field missing");
      fs.appendFileSync(path.resolve(ROOT, OUT), JSON.stringify({ id: row.id, shown, marks: Object.fromEntries(FIELDS.map((k) => [k, by[k].mark])), correct: Object.fromEntries(FIELDS.map((k) => [k, by[k].correct])), reasons: Object.fromEntries(FIELDS.filter((k) => by[k].mark === "wrong").map((k) => [k, by[k].reason])) }) + "\n");
    } catch (error) { failed += 1; console.log(`failed ${row.id}: ${String(error).slice(0, 200)}`); }
  }
}));
console.log(`${todo.length - failed} judged, ${failed} failed`, JSON.stringify(usage));
