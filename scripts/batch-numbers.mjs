// Full run of the "numbers" call (our own step, not from the paper) through the Message Batches API, on every item Step 1 marked self-use.
// Setup chosen 2026-12-11 after the Opus check on 100 posts: Haiku 5.5, prompt v3 (numbers-v3.mjs), thinking on.
// One loop: submit every chunk that has no batch yet, collect every batch that has ended, sleep, repeat until all are collected.
// State lives in penn/numbers/state.json, so the loop can be stopped and restarted at any point without sending anything twice.
// Usage: node batch-numbers.mjs [--chunk 8000] [--only <corpus file prefix>] [--once]
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { spawnSync } from "node:child_process";
import { SYSTEM, SCHEMA, userMessage } from "./numbers-v3.mjs";

const ROOT = path.join(os.homedir(), ".glpai/experience-library");
const CORPUS = path.join(ROOT, "penn/corpus"), PARSED = path.join(ROOT, "penn/selfuse/parsed"), DIR = path.join(ROOT, "penn/numbers"), RESULTS = path.join(DIR, "results"), STATE = path.join(DIR, "state.json");
const arg = (name, fallback) => { const i = process.argv.indexOf("--" + name); return i > 0 ? process.argv[i + 1] : fallback; };
const CHUNK = Number(arg("chunk", 8000)), ONLY = arg("only", ""), ONCE = process.argv.includes("--once");
const MODEL = "claude-haiku-5-5";
fs.mkdirSync(RESULTS, { recursive: true });
const env = Object.fromEntries(fs.readFileSync(path.join(os.homedir(), ".glpai/anthropic.env"), "utf8").split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
const headers = { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" };
if (env.ANTHROPIC_WORKSPACE_ID) headers["anthropic-workspace-id"] = env.ANTHROPIC_WORKSPACE_ID;
const log = (message) => console.log(`${new Date().toISOString()} ${message}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const state = fs.existsSync(STATE) ? JSON.parse(fs.readFileSync(STATE, "utf8")) : { chunks: {} };
const save = () => { fs.writeFileSync(STATE + ".tmp", JSON.stringify(state, null, 1)); fs.renameSync(STATE + ".tmp", STATE); };

function unzst(file) {
  const out = spawnSync("zstd", ["-dc", file], { maxBuffer: 1024 * 1024 * 1024 });
  if (out.status !== 0) throw new Error(`zstd failed on ${file}`);
  return out.stdout.toString("utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l));
}
// The self-use items of one corpus file, in corpus order, with their text.
function readItems(file) {
  const own = new Set(unzst(path.join(PARSED, file)).filter((r) => r.self_use).map((r) => r.id));
  return unzst(path.join(CORPUS, file)).filter((r) => own.has(r.id));
}
const request = (item) => ({ custom_id: item.id, params: {
  model: MODEL, max_tokens: 6000, thinking: { type: "adaptive" }, output_config: { format: { type: "json_schema", schema: SCHEMA } },
  system: [{ type: "text", text: SYSTEM, cache_control: { type: "ephemeral" } }],
  messages: [{ role: "user", content: userMessage(item) }], // subreddit and posting date above the text
} });

// Plan once: every corpus file is cut into chunks of at most CHUNK items, in file order.
const files = fs.readdirSync(CORPUS).filter((f) => f.endsWith(".jsonl.zst") && f.startsWith(ONLY)).sort();
for (const file of files) {
  const name = file.replace(".jsonl.zst", "");
  if (state.chunks[`${name}.0`]) continue;
  if (!fs.existsSync(path.join(PARSED, file))) continue;
  const count = unzst(path.join(PARSED, file)).filter((r) => r.self_use).length;
  for (let part = 0; part * CHUNK < count; part += 1) state.chunks[`${name}.${part}`] = { file, part, count: Math.min(CHUNK, count - part * CHUNK), size: CHUNK };
}
save();

async function api(method, url, body) {
  for (let attempt = 0; ; attempt += 1) {
    let res;
    try { res = await fetch(url, { method, headers, body, signal: AbortSignal.timeout(600000) }); }
    catch (error) { if (attempt >= 5) throw error; await sleep(5000 * 2 ** attempt); continue; }
    if (res.status >= 500 && attempt < 5) { await sleep(5000 * 2 ** attempt); continue; }
    return res;
  }
}

async function submit(key) {
  const chunk = state.chunks[key];
  const items = readItems(chunk.file).slice(chunk.part * chunk.size, (chunk.part + 1) * chunk.size);
  if (items.length !== chunk.count) throw new Error(`${key}: expected ${chunk.count} items, read ${items.length}`);
  const res = await api("POST", "https://api.anthropic.com/v1/messages/batches", JSON.stringify({ requests: items.map(request) }));
  const json = await res.json();
  if (!res.ok) return { ok: false, status: res.status, message: JSON.stringify(json).slice(0, 300) };
  chunk.batchId = json.id; chunk.submitted = new Date().toISOString(); save();
  log(`${key}: submitted ${items.length} as ${json.id}`);
  return { ok: true };
}

async function collect(key) {
  const chunk = state.chunks[key];
  const res = await api("GET", `https://api.anthropic.com/v1/messages/batches/${chunk.batchId}`);
  const json = await res.json();
  if (!res.ok) { log(`${key}: status check failed ${res.status} ${JSON.stringify(json).slice(0, 200)}`); return; }
  chunk.counts = json.request_counts;
  if (json.processing_status !== "ended") return;
  const results = await api("GET", json.results_url);
  if (!results.ok) { log(`${key}: results download failed ${results.status}`); return; }
  const text = await results.text();
  const usage = { input: 0, cacheWrite: 0, cacheRead: 0, output: 0 }, tally = { succeeded: 0, errored: 0, expired: 0, canceled: 0 };
  const lines = [];
  for (const line of text.split("\n")) {
    if (!line) continue;
    const row = JSON.parse(line), type = row.result.type;
    tally[type] = (tally[type] ?? 0) + 1;
    if (type !== "succeeded") { lines.push(JSON.stringify({ id: row.custom_id, failed: type, error: row.result.error ?? null })); continue; }
    const message = row.result.message, u = message.usage;
    usage.input += u.input_tokens; usage.cacheWrite += u.cache_creation_input_tokens ?? 0; usage.cacheRead += u.cache_read_input_tokens ?? 0; usage.output += u.output_tokens;
    lines.push(JSON.stringify({ id: row.custom_id, stop: message.stop_reason, text: message.content.filter((b) => b.type === "text").map((b) => b.text).join("") }));
  }
  const out = path.join(RESULTS, `${key}.jsonl`);
  fs.writeFileSync(out + ".tmp", lines.join("\n") + "\n"); fs.renameSync(out + ".tmp", out);
  Object.assign(chunk, { collected: new Date().toISOString(), tally, usage }); save();
  log(`${key}: collected ${JSON.stringify(tally)}`);
}

for (;;) {
  let blocked = null;
  for (const key of Object.keys(state.chunks)) {
    if (state.chunks[key].batchId) continue;
    const result = await submit(key);
    if (!result.ok) { blocked = result; log(`${key}: not accepted (${result.status}) ${result.message}`); break; }
  }
  for (const key of Object.keys(state.chunks)) if (state.chunks[key].batchId && !state.chunks[key].collected) await collect(key);
  const all = Object.values(state.chunks), collected = all.filter((c) => c.collected).length, submitted = all.filter((c) => c.batchId).length;
  log(`chunks: ${all.length}, submitted ${submitted}, collected ${collected}${blocked ? ", submission paused" : ""}`);
  if (collected === all.length) { log("all chunks collected"); break; }
  if (ONCE) break;
  if (blocked && ![429, 413].includes(blocked.status) && blocked.status < 500) { log("stopping: the API refused a batch for a reason waiting will not fix"); process.exit(1); }
  await sleep(blocked ? 10 * 60 * 1000 : 5 * 60 * 1000);
}
