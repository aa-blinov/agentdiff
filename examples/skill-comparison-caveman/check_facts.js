// Fact checker for the Docker run (the harness image has Node, not Python).
const fs = require("fs");
const path = process.argv[2] || "answer.txt";
if (!fs.existsSync(path)) {
  console.log("FAIL: answer.txt missing");
  process.exit(1);
}
const text = fs.readFileSync(path, "utf8").toLowerCase();
const facts = ["dns", "tcp", "443", "https", "tls", "1.3", "1-rtt", "get", "200", "301", "404", "500"];
const missing = facts.filter((f) => !text.includes(f));
if (missing.length) {
  console.log("FAIL: missing facts: " + missing.join(", "));
  process.exit(1);
}
console.log("OK");
