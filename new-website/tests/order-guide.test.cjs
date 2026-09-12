const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const mod = {exports:{}};
const source = ts.transpileModule(fs.readFileSync(path.join(__dirname,'../lib/order-guide.ts'),'utf8'), {
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020},
}).outputText;
new Function('exports','module',source)(mod.exports,mod);
const p = mod.exports;
function store() { const data=new Map();return {getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v))}; }

test('a dismissed invitation waits for a new visit; it never becomes a watch click',()=>{
  const local=store(),session=store();
  p.recordGuideShown(session,'visit-one');
  assert.equal(p.guideShownThisVisit(session,'visit-one'),true);
  assert.equal(p.guideShownThisVisit(session,'visit-two'),false);
  assert.equal(p.guideClicked(local),false);
});
test('watch click survives a new visit or tab, independently of session state',()=>{
  const local=store();p.recordGuideClick(local);
  assert.equal(p.guideClicked(local),true);
  assert.equal(p.guideShownThisVisit(store(),'new-visit'),false);
});
test('legacy seven-day shown state and corrupt click values do not invent a click',()=>{
  const local=store();local.setItem('cc:order-guide:shown:v1',Date.now());
  assert.equal(p.guideClicked(local),false);
  local.setItem(p.GUIDE_CLICK_KEY,'null');assert.equal(p.guideClicked(local),false);
});
test('blocked storage does not break watching; callers can retain session fallback',()=>{
  const blocked={getItem(){throw Error('blocked')},setItem(){throw Error('blocked')}};
  assert.doesNotThrow(()=>{p.recordGuideShown(blocked,'visit');p.recordGuideClick(blocked)});
  assert.equal(p.guideClicked(blocked),false);
  assert.equal(p.guideShownThisVisit(blocked,'visit'),false);
});
