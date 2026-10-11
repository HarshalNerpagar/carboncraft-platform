const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const root = path.resolve(__dirname, '..');
const moduleObject = {exports: {}};
new Function('module', 'exports', ts.transpileModule(
  fs.readFileSync(path.join(root, 'src/utils/orderStatus.ts'), 'utf8'),
  {compilerOptions: {module: ts.ModuleKind.CommonJS}}
).outputText)(moduleObject, moduleObject.exports);
const {orderStatusDisplay, getOrderStatusDisplay} = moduleObject.exports;
const source = fs.readFileSync(path.join(root, '../backend/app/models/order.py'), 'utf8');
const block = source.split('class OrderStatus(')[1].split('\n\nclass ')[0];
const statuses = [...block.matchAll(/^\s+[A-Z_]+\s*=\s*"([^"]+)"/gm)].map(m => m[1]);
assert.deepEqual(Object.keys(orderStatusDisplay).sort(), statuses.sort(),
  'Every backend status must have a dashboard label; no silent Pending fallback');
for (const status of statuses.filter(s => s !== 'pending')) {
  assert.notEqual(getOrderStatusDisplay(status).label, 'Pending');
}
assert.equal(getOrderStatusDisplay('advance_received').label, 'Advance received');
assert.equal(getOrderStatusDisplay('future_workflow').label, 'Future workflow');
assert.equal(getOrderStatusDisplay(null).label, 'Status unavailable');
assert.equal(typeof getOrderStatusDisplay('toString').label, 'string');
console.log('PASS: complete backend/dashboard status contract and truthful unknown-state fallback');
