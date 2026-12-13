#!/usr/bin/env node
// Bulk route: download one monthly whole-Reddit dump file at a time over BitTorrent, keep only our
// subreddits, delete the dump file, move on. Resumable: a finished month leaves a marker, and an
// interrupted download continues from the pieces already on disk.
//
//   node dump-pull.mjs                 all months, 2022-01 → 2026-10 first, then 2021-12 back to 2019-05
//   node dump-pull.mjs --only RS_2019-05
//   node dump-pull.mjs --list          print the plan with sizes and exit
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { spawnSync, execSync } from "node:child_process";

const ROOT = path.join(os.homedir(), ".glpai/experience-library/penn/dump");
const WORK = path.join(ROOT, "work"), OUT = path.join(ROOT, "out"), DONE = path.join(ROOT, "done"), TORRENTS = path.join(ROOT, "torrents");
for (const d of [WORK, OUT, DONE, TORRENTS]) fs.mkdirSync(d, { recursive: true });

const SUBS = ["Mounjaro", "Ozempic", "Semaglutide", "SuperMorbidlyObese", "PlusSize", "fasting", "intermittentfasting", "loseit", "keto", "Zepbound", "WegovyWeightLoss", "tirzepatidecompound", "glp1"];
const BIG = "ba051999301b109eab37d16f027b3f49ade2de13"; // 2005-06 → 2024-12, one torrent, a file per month
const MONTHLY = {
  "2025-01": "4fd14d4c3d792e0b1c5cf6b1d9516c48ba6c4a24", "2025-02": "2f873e0b15da5ee29b63e586c0ab1dedd3508870", "2025-03": "69d5e046e15c02182430879f50d62b18fe1404fb",
  "2025-04": "552f34df5b830d18f98b69541e7e84f2658346b9", "2025-05": "186a0f85a52ff4f1b08677cd312423ace9b34976", "2025-06": "bec5590bd3bc6c0f2d868f36ec92bec1aff4480e",
  "2025-07": "b6a7ccf72368a7d39c018c423e01bc15aa551122", "2025-08": "c71a97c1f7f676c56963c4e15a81f20afb0109be", "2025-09": "a92ce24b4180e4aa9295353f4d26f050031e3058",
  "2025-10": "cb4fa22ea76ea0a2bb38885b27323c94a5d9d16c", "2025-11": "2d056b22743718ac81915f25b094b6226668663f", "2025-12": "481bf2eac43172ae724fd6c75dbcb8e27de77734",
  "2026-01": "8412b89151101d88c915334c45d9c223169a1a60", "2026-02": "c5ba00048236b60f819dbf010e9034d24fc291fb", "2026-03": "668087bb8c8c9c763b27a1a4c5e7fcb6add25f2c",
  "2026-04": "85d017ddd06920534187e7d45f21c7cec90c9bca", "2026-05": "55199eff9368cde1f5c1262dd7c1af09f7503ea5", "2026-06": "3bac8bd352bbb74bbb23df4273cf3da5d66ee5a5",
  "2026-07": "e04a4fda12826ab1d181eef6512b36aca63c70ff", "2026-08": "f4848163a5fb650e4b15eee0202858447bca120a", "2026-09": "98b6dbad155750c4d5f65d5923e0c2d11f46da85",
  "2026-10": "cad23a4958be1af511a0f85d7cdb6b5ff50ea972",
};

const args = process.argv.slice(2);
const flag = (name) => { const i = args.indexOf(`--${name}`); return i < 0 ? null : args[i + 1] ?? true; };
const log = (...a) => console.log(new Date().toISOString().slice(0, 19), ...a);

function torrentFile(hash) {
  const file = path.join(TORRENTS, `${hash}.torrent`);
  if (!fs.existsSync(file) || fs.statSync(file).size < 1000) execSync(`curl -sf -m 120 -A research-client -o '${file}' 'https://academictorrents.com/download/${hash}.torrent'`);
  return file;
}
// name → { index, bytes, rel } for every RC_/RS_ file in a torrent.
function filesIn(hash) {
  const text = execSync(`aria2c -S '${torrentFile(hash)}'`, { maxBuffer: 64e6 }).toString();
  const found = {};
  for (const m of text.matchAll(/\n\s*(\d+)\|\.\/(.+?(R[CS]_\d{4}-\d\d)\.zst)\n\s*\|[^(]*\(([\d,]+)\)/g)) found[m[3]] = { index: Number(m[1]), rel: m[2], bytes: Number(m[4].replaceAll(",", "")), hash };
  return found;
}

function plan() {
  const months = [];
  for (let y = 2019; y <= 2026; y++) for (let m = 1; m <= 12; m++) { const k = `${y}-${String(m).padStart(2, "0")}`; if (k >= "2019-05" && k <= "2026-10") months.push(k); }
  const ordered = [...months.filter((k) => k >= "2022-01"), ...months.filter((k) => k < "2022-01").reverse()];
  const big = filesIn(BIG), jobs = [];
  for (const k of ordered) {
    const source = MONTHLY[k] ? filesIn(MONTHLY[k]) : big;
    for (const kind of ["RS", "RC"]) { const f = source[`${kind}_${k}`]; if (f) jobs.push({ name: `${kind}_${k}`, ...f }); else log(`no file for ${kind}_${k}`); }
  }
  return jobs;
}

const freeBytes = () => Number(execSync(`df -k '${ROOT}' | tail -1 | awk '{print $4}'`).toString()) * 1024;

function run(job) {
  const marker = path.join(DONE, `${job.name}.json`);
  if (fs.existsSync(marker)) return;
  // Each file gets its own folder, so workers running side by side never share an aria2 control file.
  const jobDir = path.join(WORK, job.name), downloaded = path.join(jobDir, ".downloaded");
  fs.mkdirSync(jobDir, { recursive: true });
  const local = path.join(jobDir, job.rel), out = path.join(OUT, `${job.name}.jsonl.zst`);
  if (freeBytes() < job.bytes * 0.02 + 8e9 + (fs.existsSync(local) ? 0 : job.bytes)) { log(`${job.name}: not enough free disk (${(freeBytes() / 1e9).toFixed(0)} GB free, file ${(job.bytes / 1e9).toFixed(0)} GB); stopping`); process.exit(2); }

  const started = Date.now();
  // File size cannot tell a finished download from a partial one (the file is created at full size), so a marker does.
  const complete = fs.existsSync(downloaded) && fs.existsSync(local);
  if (!complete) log(`${job.name}: downloading ${(job.bytes / 1e9).toFixed(1)} GB`);
  const dl = complete ? { status: 0 } : spawnSync("aria2c", [`--dir=${jobDir}`, `--select-file=${job.index}`, "--seed-time=0", "--max-upload-limit=300K", "--file-allocation=none", "--bt-remove-unselected-file=true",
    "--summary-interval=300", "--show-console-readout=false","--console-log-level=warn", "--bt-max-peers=40", "--enable-dht=false", "--bt-stop-timeout=600", "--bt-tracker=udp://tracker.opentrackr.org:1337/announce", "--check-integrity=false", torrentFile(job.hash)], { stdio: "inherit" });
  if (dl.status !== 0 || !fs.existsSync(local) || fs.statSync(local).size !== job.bytes) { log(`${job.name}: download did not finish (exit ${dl.status}); will resume on the next run`); process.exit(1); }
  fs.writeFileSync(downloaded, "");
  const dlMinutes = (Date.now() - started) / 60000;

  // The dumps are one JSON object per line. A fixed-string match on the subreddit field is far faster than parsing every line.
  const patterns = path.join(jobDir, "patterns.txt");
  fs.writeFileSync(patterns, SUBS.flatMap((s) => [`"subreddit":"${s}"`, `"subreddit": "${s}"`]).join("\n") + "\n");
  log(`${job.name}: filtering`);
  const t2 = Date.now();
  const filter = spawnSync("bash", ["-c", `set -o pipefail; zstd -dc --long=31 '${local}' | (rg -F -i --no-line-number -f '${patterns}' || [ $? -eq 1 ]) | zstd -q -6 -f -o '${out}.tmp'`], { stdio: "inherit" });
  if (filter.status !== 0) { log(`${job.name}: filter failed (exit ${filter.status})`); process.exit(1); }
  const rows = Number(execSync(`zstd -dc '${out}.tmp' | wc -l`).toString().trim());
  fs.renameSync(`${out}.tmp`, out);
  fs.rmSync(jobDir, { recursive: true, force: true });
  fs.writeFileSync(marker, JSON.stringify({ name: job.name, bytes: job.bytes, rows, downloadMinutes: Math.round(dlMinutes), filterMinutes: Math.round((Date.now() - t2) / 60000), finished: new Date().toISOString() }));
  log(`${job.name}: done, ${rows} rows kept, download ${dlMinutes.toFixed(0)} min, filter ${((Date.now() - t2) / 60000).toFixed(0)} min`);
}

const jobs = plan();
if (flag("list")) {
  let total = 0, left = 0;
  for (const j of jobs) { const done = fs.existsSync(path.join(DONE, `${j.name}.json`)); total += j.bytes; if (!done) left += j.bytes; console.log(j.name, (j.bytes / 1e9).toFixed(1), "GB", done ? "done" : ""); }
  console.log(`${jobs.length} files, ${(total / 1e9).toFixed(0)} GB in all, ${(left / 1e9).toFixed(0)} GB left`);
  process.exit(0);
}
// --shard 1/3 takes every third file, so several workers can run side by side on different files.
const only = flag("only"), [shard, shards] = String(flag("shard") ?? "0/1").split("/").map(Number);
jobs.forEach((job, i) => { if ((!only || job.name === only) && i % shards === shard) run(job); });
log("all planned files are done");
