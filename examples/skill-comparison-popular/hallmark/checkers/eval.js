const fs = require("fs");
if (!fs.existsSync("landing.html")) { console.log("FAIL: landing.html missing"); process.exit(1); }
const t = fs.readFileSync("landing.html", "utf8");
const low = t.toLowerCase();
const fails = [];
if (!/<h1[\s\S]*northwind/i.test(t)) fails.push("h1 lacks Northwind name");
if (/lorem ipsum/i.test(low)) fails.push("lorem ipsum placeholder present");
if (/linear-gradient/i.test(low)) fails.push("generic linear-gradient background");
if (!/menu/i.test(low)) fails.push("no menu section");
if (!/\$\s*\d/.test(t)) fails.push("no prices with $ amounts");
if (!/coffee|espresso|latte|roast/i.test(low)) fails.push("no coffee content words");
if (fails.length) { console.log("FAIL: " + fails.join("; ")); process.exit(1); }
console.log("OK");
