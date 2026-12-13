const fs = require("fs");
if (!fs.existsSync("output.txt")) { console.log("FAIL: output.txt missing"); process.exit(1); }
const t = fs.readFileSync("output.txt", "utf8");
const low = t.toLowerCase();
const fails = [];
for (const fact of ["3 february 2026", "42", "berlin", "10:00"]) {
  if (!low.includes(fact)) fails.push("missing fact: " + fact);
}
const input = fs.existsSync("input.txt") ? fs.readFileSync("input.txt", "utf8") : "";
if (t.trim() === input.trim()) fails.push("output identical to input");
const banned = ["delve", "tapestry", "landscape", "seamless", "cutting-edge",
  "fast-paced", "paradigm shift", "leverage", "empower", "journey", "synergy",
  "at the end of the day", "it is important to note", "worth noting"];
for (const b of banned) {
  if (low.includes(b)) fails.push("AI-tell phrase present: " + b);
}
const words = low.split(/\s+/).filter(Boolean).length;
const inputWords = input.toLowerCase().split(/\s+/).filter(Boolean).length;
if (inputWords && words > inputWords * 0.9) fails.push(`barely shorter: ${words}/${inputWords} words`);
if (fails.length) { console.log("FAIL: " + fails.join("; ")); process.exit(1); }
console.log("OK");
