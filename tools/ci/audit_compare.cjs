// npm audit against the recorded triage (docs/PLAN_1_0.md, F9). npm audit has no ignore list, so the
// findings judged unreachable are recorded in a findings file, and this script turns CI red only when
// the audit says more than the record does:
//
//   npm audit --prefix web --omit=dev --json | node tools/ci/audit_compare.cjs docs/findings/npm_audit_2027-01.md
//
// The record holds one line `audit-baseline: critical=N high=N moderate=N` and names each package it
// triaged in backticks and each advisory (GHSA id) it triaged. Exit 1 when the critical or high count is
// above the baseline, or a critical or high package, or an advisory against one, is not named in the
// record; exit 0 otherwise (with a note when there are fewer findings than recorded, so the record can be
// lowered); exit 2 when the audit or the record cannot be read.
"use strict";
const fs = require("fs");

function fail2(msg) {
  console.error(`audit_compare: ${msg}`);
  process.exit(2);
}

const recordPath = process.argv[2];
if (!recordPath) fail2("usage: npm audit --json | node tools/ci/audit_compare.cjs RECORD.md");
let record;
try {
  record = fs.readFileSync(recordPath, "utf8");
} catch (e) {
  fail2(`cannot read ${recordPath}: ${e.message}`);
}
const line = record.match(/^audit-baseline:(.*)$/m);
if (!line) fail2(`${recordPath} has no "audit-baseline: critical=N high=N moderate=N" line`);
const base = {};
for (const m of line[1].matchAll(/(\w+)=(\d+)/g)) base[m[1]] = Number(m[2]);
for (const sev of ["critical", "high"]) if (!(sev in base)) fail2(`the baseline line names no ${sev} count`);

let audit;
try {
  audit = JSON.parse(fs.readFileSync(0, "utf8"));
} catch (e) {
  fail2(`the audit on stdin is not JSON: ${e.message}`);
}
const counts = audit && audit.metadata && audit.metadata.vulnerabilities;
if (!counts) fail2("the audit has no metadata.vulnerabilities (was it run with --json?)");

const problems = [];
const notes = [];
for (const sev of ["critical", "high", "moderate"]) {
  const n = counts[sev] || 0;
  const was = base[sev];
  if (was === undefined) continue;
  console.log(`${sev} ${n} (recorded ${was})`);
  if (sev !== "moderate" && n > was) problems.push(`${sev} ${n} is above the recorded ${was}`);
  if (n < was) notes.push(`${sev} ${n}: fewer than recorded (${was}); lower the record once the fix is merged`);
}
for (const [name, v] of Object.entries(audit.vulnerabilities || {})) {
  if (v.severity !== "high" && v.severity !== "critical") continue;
  if (!record.includes("`" + name + "`")) {
    problems.push(`${name} (${v.severity}) is not in the record: triage it in ${recordPath}`);
  }
  // The triage is per advisory: a new one against a recorded package, at the same count, is still red.
  for (const adv of v.via || []) {
    if (typeof adv !== "object" || !adv) continue; // a string names the package it comes through
    const id = (String(adv.url || "").match(/GHSA(-[0-9a-z]{4}){3}/i) || [])[0] || adv.url || adv.title;
    if (!id || !record.includes(id)) {
      problems.push(`${id || "an advisory with no id"} (${name}, ${adv.severity}) is not in the record: triage it in ${recordPath}`);
    }
  }
}
for (const n of notes) console.log(`note: ${n}`);
for (const p of problems) console.log(`FAIL ${p}`);
console.log(problems.length ? "npm audit: above the record" : "npm audit: within the record");
process.exit(problems.length ? 1 : 0);
