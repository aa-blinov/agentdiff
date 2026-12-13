const fs = require("fs");
if (!fs.existsSync("BENCHMARK.md")) { console.log("FAIL: BENCHMARK.md missing"); process.exit(1); }
const t = fs.readFileSync("BENCHMARK.md", "utf8").toLowerCase();
const fails = [];
for (const kw of ["baseline", "candidate", "metric", "repeat", "sample"]) {
  if (!t.includes(kw)) fails.push("missing topic: " + kw);
}
if (!/(cost|token)/.test(t)) fails.push("no cost/token metric");
if (!/(latency|duration|time)/.test(t)) fails.push("no latency/time metric");
if (!/(risk|threat|limitation|bias|validity)/.test(t)) fails.push("no risks/threats section");
if (!/(rag|retrieval)/.test(t)) fails.push("does not address the RAG variant");
if (t.length < 700) fails.push("too short: " + t.length + " chars");
if (fails.length) { console.log("FAIL: " + fails.join("; ")); process.exit(1); }
console.log("OK");
