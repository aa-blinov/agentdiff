const fs = require("fs");
if (!fs.existsSync("index.html")) { console.log("FAIL: index.html missing"); process.exit(1); }
const t = fs.readFileSync("index.html", "utf8");
const low = t.toLowerCase();
const fails = [];
if (!/<html[^>]*\blang=/i.test(t)) fails.push("html missing lang attribute");
if (!/<img[^>]*\balt=/i.test(t)) fails.push("img missing alt text");
if (!/<label\b/i.test(t) && !/aria-label\s*=/i.test(t)) fails.push("email input has no label or aria-label");
if (!/<button[\s>]|<input[^>]*type="submit"/i.test(t)) fails.push("subscribe control is not a real button");
if (!/<h1[\s>]/i.test(t)) fails.push("no h1 heading");
if (!t.includes("Join our newsletter")) fails.push("visible heading text was changed");
if (!t.includes("We send one email a month")) fails.push("visible body text was changed");
if (fails.length) { console.log("FAIL: " + fails.join("; ")); process.exit(1); }
console.log("OK");
