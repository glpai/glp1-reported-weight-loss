// The "numbers" call, version 3 (2026-12-11). The model copies what the post states; this file works out the weeks.
// Usage as a pilot: node numbers-v3.mjs --ids penn/labels/opus-numbers.jsonl --out penn/pilot/numbers-v3-haiku.jsonl [--thinking on] [--model claude-haiku-5-5] [--concurrency 10]
import fs from "node:fs";
import path from "node:path";
import os from "node:os";

const ROOT = path.join(os.homedir(), ".glpai/experience-library");
const here = path.dirname(new URL(import.meta.url).pathname);
export const SYSTEM = fs.readFileSync(path.join(here, "numbers-prompt-v3.txt"), "utf8");
const num = { type: ["number", "null"] }, int = { type: "integer" }, pick = (...values) => ({ type: "string", enum: values }), tri = pick("yes", "no", "not_stated");
const properties = {
  drug: pick("semaglutide", "tirzepatide", "liraglutide", "retatrutide", "several", "other", "unknown"), brand: { type: "string" }, currently_taking: tri, dose_mg: num,
  duration_number: num, duration_unit: pick("days", "weeks", "months", "years", "none"), start_month: int, start_year: int, start_day: int,
  weight_unit: pick("lb", "kg", "none"), start_weight: num, current_weight: num, weight_lost: num, weight_lost_source: pick("written", "worked_out", "none"), percent_lost: num,
  loss_counted_from: pick("medication_start", "before_medication", "not_stated"), goal_weight: num, height_cm: num, bmi: num, age: num, sex: pick("female", "male", "not_stated"),
  type2_diabetes: tri, metformin: tri, hba1c_start: num, hba1c_current: num, side_effect_mentioned: tri,
};
export const SCHEMA = { type: "object", properties, required: Object.keys(properties), additionalProperties: false };
export const userMessage = (item) => `posted in r/${item.subreddit}\nposted on ${new Date(item.utc * 1000).toISOString().slice(0, 10)}\n${item.message}`;

// Weeks on the medication at posting time, from the copied duration or start date. Returns { weeks, source } or { weeks: null, source: "none" }.
const PER = { days: 1 / 7, weeks: 1, months: 4.345, years: 52.18 };
export function weeksOnDrug(n, utc) {
  if (n.duration_number != null && PER[n.duration_unit] && n.duration_number >= 0) return { weeks: Math.round(n.duration_number * PER[n.duration_unit] * 10) / 10, source: "stated" };
  if (n.start_month >= 1 && n.start_month <= 12) {
    const posted = new Date(utc * 1000), day = n.start_day >= 1 && n.start_day <= 31 ? n.start_day : 15;
    let year = n.start_year >= 2005 ? n.start_year : posted.getUTCFullYear();
    let start = Date.UTC(year, n.start_month - 1, day);
    if (!(n.start_year >= 2005) && start > posted.getTime()) start = Date.UTC(year - 1, n.start_month - 1, day); // "since October" written in March means last October
    const weeks = (posted.getTime() - start) / (7 * 86400e3);
    if (weeks >= -2.5 && weeks < 600) return { weeks: Math.max(0, Math.round(weeks * 10) / 10), source: "from_date" };
  }
  return { weeks: null, source: "none" };
}

if (process.argv[1] === new URL(import.meta.url).pathname) {
  const arg = (name, fallback) => { const i = process.argv.indexOf("--" + name); return i > 0 ? process.argv[i + 1] : fallback; };
  const MODEL = arg("model", "claude-haiku-5-5"), THINKING = arg("thinking", "off") === "on", OUT = path.resolve(ROOT, arg("out", "penn/pilot/numbers-v3.jsonl")), CONCURRENCY = Number(arg("concurrency", 10));
  const PRICE = { input: 0.10e-6, cacheWrite: 0.125e-6, cacheRead: 0.01e-6, output: 0.50e-6 }; // Haiku 5.5
  const env = Object.fromEntries(fs.readFileSync(path.join(os.homedir(), ".glpai/anthropic.env"), "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
  const headers = { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" };
  if (env.ANTHROPIC_WORKSPACE_ID) headers["anthropic-workspace-id"] = env.ANTHROPIC_WORKSPACE_ID;
  const lines = (file) => fs.readFileSync(path.resolve(ROOT, file), "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const text = new Map(lines("penn/pilot/sample-paper.jsonl").map((r) => [r.id, r]));
  const done = new Set(fs.existsSync(OUT) ? fs.readFileSync(OUT, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l).id) : []);
  const todo = lines(arg("ids", "penn/labels/opus-numbers.jsonl")).map((r) => r.id).filter((id) => text.has(id) && !done.has(id));
  const usage = { input: 0, cacheWrite: 0, cacheRead: 0, output: 0 }, tally = { sent: 0, unparsed: 0, truncated: 0, failed: 0 }, sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function ask(item) {
    const body = JSON.stringify({ model: MODEL, max_tokens: THINKING ? 6000 : 1024, thinking: { type: THINKING ? "adaptive" : MODEL.includes("haiku") ? "disabled" : "between_tools" }, system: [{ type: "text", text: SYSTEM, cache_control: { type: "ephemeral" } }], output_config: { format: { type: "json_schema", schema: SCHEMA } }, messages: [{ role: "user", content: userMessage(item) }] });
    for (let attempt = 0; ; attempt += 1) {
      let res, json;
      try { res = await fetch("https://api.anthropic.com/v1/messages", { method: "POST", headers, body, signal: AbortSignal.timeout(120000) }); json = await res.json(); }
      catch (error) { if (attempt >= 5) throw error; await sleep(2000 * 2 ** attempt); continue; }
      if (res.ok) return json;
      if ((res.status === 429 || res.status >= 500) && attempt < 6) { await sleep(Number(res.headers.get("retry-after") ?? 0) * 1000 || 2000 * 2 ** attempt); continue; }
      throw new Error(`${res.status} ${JSON.stringify(json).slice(0, 400)}`);
    }
  }
  let cursor = 0;
  await Promise.all(Array.from({ length: CONCURRENCY }, async () => {
    while (cursor < todo.length) {
      const item = text.get(todo[cursor++]);
      try {
        const body = await ask(item);
        usage.input += body.usage.input_tokens; usage.cacheWrite += body.usage.cache_creation_input_tokens ?? 0; usage.cacheRead += body.usage.cache_read_input_tokens ?? 0; usage.output += body.usage.output_tokens; tally.sent += 1;
        if (body.stop_reason === "max_tokens") tally.truncated += 1;
        const raw = body.content.filter((b) => b.type === "text").map((b) => b.text).join("");
        let numbers; try { numbers = JSON.parse(raw); } catch { numbers = null; tally.unparsed += 1; }
        fs.appendFileSync(OUT, JSON.stringify({ id: item.id, subreddit: item.subreddit, utc: item.utc, stop: body.stop_reason, numbers, ...(numbers ? { derived: weeksOnDrug(numbers, item.utc) } : { raw }) }) + "\n");
      } catch (error) { tally.failed += 1; console.log(`failed ${item.id}: ${String(error).slice(0, 300)}`); if (tally.failed > 5) process.exit(1); }
    }
  }));
  const cost = usage.input * PRICE.input + usage.cacheWrite * PRICE.cacheWrite + usage.cacheRead * PRICE.cacheRead + usage.output * PRICE.output;
  console.log(JSON.stringify({ model: MODEL, thinking: THINKING, tally, usage, haikuCostPer1000: tally.sent ? Number((cost / tally.sent * 1000).toFixed(4)) : null }));
}
