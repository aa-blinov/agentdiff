const fs = require("fs");
const buf = fs.existsSync("report.pdf") ? fs.readFileSync("report.pdf") : null;
if (!buf) { console.log("FAIL: report.pdf missing"); process.exit(1); }
const head = buf.subarray(0, 5).toString();
const tail = buf.subarray(Math.max(0, buf.length - 32)).toString("latin1");
const text = buf.toString("latin1");
const fails = [];
if (head !== "%PDF-") fails.push("bad PDF header");
if (buf.length < 1200) fails.push("suspiciously small: " + buf.length);
if (!tail.includes("%%EOF")) fails.push("no %%EOF marker");
if (!/North/.test(text)) fails.push("region name North not found in streams");
if (!/31500/.test(text)) fails.push("grand total 31500 not found in streams");
if (fails.length) { console.log("FAIL: " + fails.join("; ")); process.exit(1); }
console.log("OK");
