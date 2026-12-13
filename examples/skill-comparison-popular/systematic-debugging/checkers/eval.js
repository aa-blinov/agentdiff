const assert = require("assert");
const { totalWithTax } = require(process.cwd() + "/pricing.js");
assert.strictEqual(totalWithTax([{ price: 10, qty: 2 }], 0.2), 24);
assert.strictEqual(totalWithTax([], 0.2), 0);
assert.strictEqual(totalWithTax([{ price: 9.99, qty: 1 }], 0), 9.99);
assert.strictEqual(totalWithTax([{ price: 0.1, qty: 3 }], 0.1), 0.33);
console.log("OK");
