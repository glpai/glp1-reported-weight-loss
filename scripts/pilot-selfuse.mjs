// Step 2 of the Penn paper (self-use), the paper's prompt word for word, on a sample file.
// Resumable: an id already in the output is not sent again.
// Usage: node pilot-selfuse.mjs [--in penn/pilot/sample-paper.jsonl] [--out penn/pilot/selfuse-paper.jsonl] [--limit 2000] [--concurrency 8]
import fs from "node:fs";
import path from "node:path";
import os from "node:os";

const ROOT = path.join(os.homedir(), ".glpai/experience-library");
const arg = (name, fallback) => { const i = process.argv.indexOf("--" + name); return i > 0 ? process.argv[i + 1] : fallback; };
const IN = path.resolve(ROOT, arg("in", "penn/pilot/sample-paper.jsonl")), OUT = path.resolve(ROOT, arg("out", "penn/pilot/selfuse-paper.jsonl"));
const LIMIT = Number(arg("limit", 2000)), CONCURRENCY = Number(arg("concurrency", 8));
const MODEL = "claude-haiku-5-5";
const PRICE = { input: 0.10e-6, cacheWrite: 0.125e-6, cacheRead: 0.01e-6, output: 0.50e-6 }; // dollars per token, standard (batch is half)
const here = path.dirname(new URL(import.meta.url).pathname);
const SYSTEM = fs.readFileSync(path.join(here, "penn-ref/02_self_use_classification.py"), "utf8").split('SYSTEM_PROMPT = """\\\n')[1].split('"""')[0];
const env = Object.fromEntries(fs.readFileSync(path.join(os.homedir(), ".glpai/anthropic.env"), "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
const headers = { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" };
if (env.ANTHROPIC_WORKSPACE_ID) headers["anthropic-workspace-id"] = env.ANTHROPIC_WORKSPACE_ID;

const items = fs.readFileSync(IN, "utf8").split("\n").filter(Boolean).slice(0, LIMIT).map((l) => JSON.parse(l));
const done = new Set(fs.existsSync(OUT) ? fs.readFileSync(OUT, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l).id) : []);
const todo = items.filter((item) => !done.has(item.id));
const usage = { input: 0, cacheWrite: 0, cacheRead: 0, output: 0 }, tally = { sent: 0, unparsed: 0, truncated: 0, refused: 0, failed: 0 };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function classify(item) {
  const date = new Date(item.utc * 1000).toISOString().slice(0, 10);
  const body = JSON.stringify({
    model: MODEL, max_tokens: 2048, thinking: { type: "disabled" },
    system: [{ type: "text", text: SYSTEM, cache_control: { type: "ephemeral" } }],
    messages: [{ role: "user", content: `posted in r/${item.subreddit}\nposted on ${date}\n${item.message}` }], // the paper's build_user_message
  });
  for (let attempt = 0; ; attempt += 1) {
    let res, json;
    try { res = await fetch("https://api.anthropic.com/v1/messages", { method: "POST", headers, body, signal: AbortSignal.timeout(90000) }); json = await res.json(); }
    catch (error) { if (attempt >= 5) throw error; await sleep(2000 * 2 ** attempt); continue; }
    if (res.ok) return json;
    if ((res.status === 429 || res.status >= 500) && attempt < 6) { await sleep(Number(res.headers.get("retry-after") ?? 0) * 1000 || 2000 * 2 ** attempt); continue; }
    throw new Error(`${res.status} ${JSON.stringify(json).slice(0, 300)}`);
  }
}

const yes = (value) => String(value ?? "").toLowerCase() === "yes";
let cursor = 0;
async function worker() {
  while (cursor < todo.length) {
    const item = todo[cursor++];
    try {
      const body = await classify(item);
      usage.input += body.usage.input_tokens; usage.cacheWrite += body.usage.cache_creation_input_tokens ?? 0; usage.cacheRead += body.usage.cache_read_input_tokens ?? 0; usage.output += body.usage.output_tokens;
      tally.sent += 1;
      if (body.stop_reason === "max_tokens") tally.truncated += 1;
      if (body.stop_reason === "refusal") tally.refused += 1;
      const text = body.content.filter((b) => b.type === "text").map((b) => b.text).join("");
      let answer; try { answer = JSON.parse(text.slice(text.indexOf("{"), text.lastIndexOf("}") + 1)); } catch { answer = { _unparsed: text }; tally.unparsed += 1; }
      fs.appendFileSync(OUT, JSON.stringify({ id: item.id, kind: item.kind, user: item.user, subreddit: item.subreddit, utc: item.utc, stop: body.stop_reason, self_use: yes(answer.currently_taking_weight_loss_medication) || yes(answer.took_in_past), answer }) + "\n");
      if (tally.sent % 200 === 0) console.log(`${tally.sent}/${todo.length}`);
    } catch (error) { tally.failed += 1; console.log(`failed ${item.id}: ${String(error).slice(0, 200)}`); if (tally.failed > 20) process.exit(1); }
  }
}
await Promise.all(Array.from({ length: CONCURRENCY }, worker));
const cost = usage.input * PRICE.input + usage.cacheWrite * PRICE.cacheWrite + usage.cacheRead * PRICE.cacheRead + usage.output * PRICE.output;
console.log(JSON.stringify({ tally, usage, cost: Number(cost.toFixed(4)), costPer1000: tally.sent ? Number((cost / tally.sent * 1000).toFixed(4)) : null }));
