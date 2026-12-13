const fs = require("fs");
if (!fs.existsSync("landing.html")) { console.log("FAIL: landing.html missing"); process.exit(1); }
const t = fs.readFileSync("landing.html", "utf8");
const low = t.toLowerCase();
const fails = [];
if (!/<h1[\s\S]*pulseboard/i.test(t)) fails.push("h1 lacks product name PulseBoard");
if (!/<title[\s\S]*?pulseboard/i.test(t)) fails.push("title lacks PulseBoard");
if (!/name="viewport"/i.test(t)) fails.push("no viewport meta");
if (!/<style|rel="stylesheet"/i.test(t)) fails.push("no styling (style block or stylesheet)");
if (/lorem ipsum/i.test(low)) fails.push("lorem ipsum placeholder present");
if (fails.length) { console.log("FAIL: " + fails.join("; ")); process.exit(1); }
console.log("OK");
