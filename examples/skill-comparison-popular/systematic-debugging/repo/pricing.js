function totalWithTax(items, taxRate) {
  const subtotal = items.reduce((sum, item) => sum + item.price * item.qty, 0);
  return Math.round(subtotal * taxRate * 100) / 100;
}

module.exports = { totalWithTax };
