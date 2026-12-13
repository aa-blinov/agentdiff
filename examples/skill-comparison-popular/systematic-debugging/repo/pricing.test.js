const assert = require("assert");
const { totalWithTax } = require("./pricing.js");

// Visible test: price with 20% tax on top of the subtotal.
const result = totalWithTax([{ price: 10, qty: 2 }], 0.2);
assert.strictEqual(result, 24, `expected 24, got ${result}`);
console.log("visible test passed");
