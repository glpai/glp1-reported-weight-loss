// Second judge for the hand check: Claude Opus 5.5 labels the same 100 + 100 items the label page shows.
//   selfuse: Opus answers yes / no / unsure without seeing Haiku's answer.
//   numbers: Opus sees the post and the values Haiku wrote, and marks each of the 8 checked fields right or wrong.
// Writes penn/labels/opus-selfuse.jsonl and penn/labels/opus-numbers.jsonl. A model check, not a human one.
// Usage: node label-opus.mjs [--port 8792] [--concurrency 6]
import fs from "node:fs";
import path from "node:path";
import os from "node:os";

const ROOT = path.join(os.homedir(), ".glpai/experience-library");
const arg = (name, fallback) => { const i = process.argv.indexOf("--" + name); return i > 0 ? process.argv[i + 1] : fallback; };
const PORT = Number(arg("port", 8792)), CONCURRENCY = Number(arg("concurrency", 6)), MODEL = "claude-opus-5-5";
const here = path.dirname(new URL(import.meta.url).pathname);
const env = Object.fromEntries(fs.readFileSync(path.join(os.homedir(), ".glpai/anthropic.env"), "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
const headers = { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" };
if (env.ANTHROPIC_WORKSPACE_ID) headers["anthropic-workspace-id"] = env.ANTHROPIC_WORKSPACE_ID;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const usage = { input: 0, cacheWrite: 0, cacheRead: 0, output: 0 };

const SELFUSE_SYSTEM = `You label one Reddit post or comment for a research check. The question: does the AUTHOR say that they themselves take, or have taken, a GLP-1 weight-loss medication (semaglutide, tirzepatide and their brands, liraglutide and similar)?

- "yes": the author's own current or past use is stated or plainly implied by what they write about themselves (their shot, their dose, their pen, their weeks on it). Past use counts. A first dose already taken counts.
- "no": nothing in the text shows the author has used it. Planning to start, waiting for a prescription, asking a question, giving general advice or an opinion, news, or describing another person's use are all "no". The subreddit alone is not evidence.
- "unsure": the text points to own use but does not settle it, and a careful reader could argue either way (for example advice that sounds like experience but never says so, "we started in January", or a short reply that cannot be read without its parent). Use it rarely; if you lean one way at about 70% or more, pick that side.

Judge only the text given. Give a one-sentence reason that quotes the deciding words.`;
const SELFUSE_SCHEMA = { type: "object", properties: { own_use: { type: "string", enum: ["yes", "no", "unsure"] }, reason: { type: "string" } }, required: ["own_use", "reason"], additionalProperties: false };

const FIELDS = ["drug", "weeks_on_drug", "dose_mg", "start_weight", "current_weight", "weight_lost", "loss_includes_before_medication", "type2_diabetes"];
const NUMBERS_SYSTEM = `You check another model's work. That model read one Reddit post by a person who takes, or took, a GLP-1 medication and filled in a form under the rules below. You get the post and the values it wrote for eight fields. For each of the eight fields decide whether the value is right under the rules.

- "right": the value matches what the post states under the rules. An empty value (null, "not_stated", "unknown", "none") is right when the post does not state that field.
- "wrong": the value differs from what the post states under the rules, or the post states the field and the model left it empty, or the model wrote a value the post does not state.
For every field give the value you would write ("correct", as text; "null" or "not_stated" when the post does not state it) and, when you mark it wrong, a one-sentence reason quoting the post. Small rounding differences in converted weeks (under half a week) are right.

THE RULES THE MODEL WAS GIVEN
${fs.readFileSync(path.join(here, "numbers-prompt.txt"), "utf8")}`;
const NUMBERS_SCHEMA = { type: "object", properties: { fields: { type: "array", items: { type: "object", properties: { key: { type: "string", enum: FIELDS }, mark: { type: "string", enum: ["right", "wrong"] }, correct: { type: "string" }, reason: { type: "string" } }, required: ["key", "mark", "correct", "reason"], additionalProperties: false } } }, required: ["fields"], additionalProperties: false };

async function ask(system, schema, content) {
  const body = JSON.stringify({ model: MODEL, max_tokens: 6000, thinking: { type: "adaptive" }, system: [{ type: "text", text: system, cache_control: { type: "ephemeral" } }],
    output_config: { format: { type: "json_schema", schema } }, messages: [{ role: "user", content }] });
  for (let attempt = 0; ; attempt += 1) {
    let res, json;
    try { res = await fetch("https://api.anthropic.com/v1/messages", { method: "POST", headers, body, signal: AbortSignal.timeout(180000) }); json = await res.json(); }
    catch (error) { if (attempt >= 5) throw error; await sleep(2000 * 2 ** attempt); continue; }
    if (res.ok) {
      usage.input += json.usage.input_tokens; usage.cacheWrite += json.usage.cache_creation_input_tokens ?? 0; usage.cacheRead += json.usage.cache_read_input_tokens ?? 0; usage.output += json.usage.output_tokens;
      if (json.stop_reason !== "end_turn") throw new Error(`stop ${json.stop_reason}`);
      return JSON.parse(json.content.filter((b) => b.type === "text").map((b) => b.text).join(""));
    }
    if ((res.status === 429 || res.status >= 500) && attempt < 6) { await sleep(Number(res.headers.get("retry-after") ?? 0) * 1000 || 2000 * 2 ** attempt); continue; }
    throw new Error(`${res.status} ${JSON.stringify(json).slice(0, 400)}`);
  }
}

async function run(task, build) {
  const out = path.join(ROOT, `penn/labels/opus-${task}.jsonl`);
  const done = new Set(fs.existsSync(out) ? fs.readFileSync(out, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l).id) : []);
  const todo = (await (await fetch(`http://127.0.0.1:${PORT}/api/items?task=${task}`)).json()).filter((i) => !done.has(i.id));
  let cursor = 0, failed = 0;
  await Promise.all(Array.from({ length: CONCURRENCY }, async () => {
    while (cursor < todo.length) {
      const item = todo[cursor++];
      try { fs.appendFileSync(out, JSON.stringify({ id: item.id, ...(await build(item)), model: MODEL, at: new Date().toISOString() }) + "\n"); }
      catch (error) { failed += 1; console.log(`failed ${task} ${item.id}: ${String(error).slice(0, 300)}`); }
    }
  }));
  console.log(`${task}: ${todo.length - failed} labeled, ${failed} failed, ${done.size} already done`);
}
const head = (item) => `posted in r/${item.subreddit}\nposted on ${item.date}\n`;
await run("selfuse", async (item) => { const a = await ask(SELFUSE_SYSTEM, SELFUSE_SCHEMA, head(item) + item.message); return { selfUse: a.own_use, reason: a.reason }; });
await run("numbers", async (item) => {
  const wrote = Object.fromEntries(item.fields.map((f) => [f.key, f.value]));
  const a = await ask(NUMBERS_SYSTEM, NUMBERS_SCHEMA, `THE POST\n${head(item)}${item.message}\n\nTHE MODEL WROTE (weight unit: ${item.unit})\n${JSON.stringify(wrote, null, 1)}`);
  const byKey = Object.fromEntries(a.fields.map((f) => [f.key, f]));
  if (FIELDS.some((k) => !byKey[k])) throw new Error("field missing in answer");
  return { marks: Object.fromEntries(FIELDS.map((k) => [k, byKey[k].mark])), correct: Object.fromEntries(FIELDS.map((k) => [k, byKey[k].correct])), reasons: Object.fromEntries(FIELDS.filter((k) => byKey[k].mark === "wrong").map((k) => [k, byKey[k].reason])) };
});
console.log(JSON.stringify(usage));
