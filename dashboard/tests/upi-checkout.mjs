/** Synthetic browser checks: no real UPI app, customer, WhatsApp message or payment. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
const root=fileURLToPath(new URL('../',import.meta.url));
const base='http://127.0.0.1:5199';
const server=spawn(process.execPath,['node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5199','--strictPort'],{cwd:root,env:{...process.env,VITE_API_URL:`${base}/admin`},stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn,label){for(let i=0;i<150;i++){if(await fn())return;await delay(100);}throw Error(label)}
let browser;
try {
 await until(async()=>{try{return(await fetch(base)).ok}catch{return false}},'Vite');
 browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 const context=await browser.newContext({viewport:{width:1440,height:1040},permissions:['clipboard-read','clipboard-write']});
 const page=await context.newPage();
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 let status='open',reports=0,qrReads=0,adminReads=0;
 let fail=false;
 const payload=()=>({order_number:'CC-2609-0034',brand_name:'CarbonCraft',amount:'1999.00',order_total:'2999.00',paid:status==='confirmed'?'2999.00':'1000.00',balance:status==='confirmed'?'0.00':'1999.00',recipient_name:'Synthetic Recipient',upi_id:'synthetic@upi',status,expires_at:'2026-10-01',verified_at:status==='confirmed'?'2026-09-24T10:00:00Z':null,upi_uri:status==='open'?'upi://pay?pa=synthetic%40upi&am=1999.00&cu=INR':null,whatsapp_url:'https://wa.me/919999999999?text=synthetic',support_url:'https://wa.me/919999999999?text=help'});
 await page.route('**/*',async route=>{
  const u=new URL(route.request().url());
  if(u.pathname.startsWith('/admin/')){adminReads++;return route.fulfill({json:{}})}
  if(u.pathname.startsWith('/api/v1/upi/')){
   if(fail)return route.fulfill({status:503,json:{detail:'Offline'}});
   if(u.pathname.endsWith('/reported')){reports++;status='reported';return route.fulfill({json:{status}})}
   if(u.pathname.endsWith('/qr')){qrReads++;return route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="224" height="224"><rect width="224" height="224" fill="white"/><path d="M20 20h70v70H20zM130 20h70v70h-70zM20 130h70v70H20z" fill="black"/></svg>'})}
   return route.fulfill({json:payload()});
  }
  if(u.origin===base)return route.continue();
  return route.abort();
 });
 await page.goto(`${base}/pay/${'x'.repeat(43)}`);
 await page.getByRole('link',{name:'Pay with UPI'}).waitFor();
 assert.equal(adminReads,0,'Public checkout never loads agent auth or CRM APIs');
 assert.equal(qrReads,0,'QR is lazy');
 assert.equal(reports,0,'Opening the link never reports payment');
 assert.match(await page.getByRole('link',{name:'Pay with UPI'}).getAttribute('href'),/^upi:\/\/pay/);
 await page.getByRole('button',{name:'Copy UPI ID'}).click();
 assert.equal(await page.evaluate(()=>navigator.clipboard.readText()),'synthetic@upi');
 await page.getByRole('button',{name:'Show QR code'}).click();
 await page.getByRole('img',{name:/UPI QR/}).waitFor();assert.equal(qrReads,1);
 await page.getByRole('button',{name:'Hide QR code'}).click();
 await page.screenshot({path:'/tmp/upi-checkout-desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),'mobile has no overflow');
 await page.screenshot({path:'/tmp/upi-checkout-mobile.png',fullPage:true});
 await page.getByRole('button',{name:'I’ve paid — share screenshot'}).click();
 await page.getByRole('heading',{name:'Awaiting payment verification'}).waitFor();
 assert.equal(reports,1);assert.equal(await page.getByRole('link',{name:'Pay with UPI'}).count(),0);
 const whatsapp=page.getByRole('link',{name:'Share screenshot on WhatsApp'});
 assert.match(await whatsapp.getAttribute('href'),/^https:\/\/wa.me\//);
 assert(await page.getByText('WhatsApp opens with your order details.',{exact:false}).isVisible());
 status='confirmed';await page.reload();await page.getByRole('heading',{name:'Payment confirmed'}).waitFor();
 for(const value of ['expired','cancelled','superseded','unavailable','refunded']){
  status=value;await page.reload();await page.getByRole('status').waitFor();
  assert.equal(await page.getByRole('link',{name:'Pay with UPI'}).count(),0,`${value}: no payment launch`);
 }
 fail=true;await page.reload();await page.getByRole('alert').waitFor();assert.equal(await page.getByRole('link',{name:'Pay with UPI'}).count(),0);
 assert.deepEqual(errors,[]);
 // Render the real agent component in a fixture shell with real Auth + Query providers.
 const adminPage=await context.newPage();adminPage.on('pageerror', e=>errors.push(e.message));await adminPage.routeWebSocket(/.*/,()=>{});let created=0,verified=0;let items=[];
 await adminPage.route('**/*',async route=>{
  const u=new URL(route.request().url()),method=route.request().method();
  if(u.pathname==='/__upi_panel')return route.fulfill({contentType:'text/html',body:`<html><body><div id="root"></div><script type="module">
   import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>type=>type;window.__vite_plugin_react_preamble_installed__=true;
   </script><script type="module" src="/tests/fixtures/upi-panel.tsx"></script></body></html>`});
  if(u.pathname.startsWith('/admin/')){
   let data={};
   if(u.pathname==='/admin/auth/refresh')data={agent:{id:'admin',name:'Test',role:'admin',is_active:true}};
   if(u.pathname==='/admin/upi/requests'){
    if(method==='POST'){created++;items=[{id:'request',token:'x'.repeat(43),amount:'1999.00',status:'open',upi_id:'synthetic@upi',recipient_name:'Synthetic Recipient'}];data=items[0]}
    else data={brand_id:'brand',balance:'1999.00',enabled:true,items};
   }
   if(u.pathname.endsWith('/verify')){verified++;assert.equal(JSON.parse(route.request().postData()).bank_reference,'123456789012');items[0].status='confirmed';data={confirmed:true}}
   return route.fulfill({json:data});
  }
  if(u.origin===base)return route.continue();return route.abort();
 });
 await adminPage.goto(`${base}/__upi_panel`);
 await adminPage.getByRole('button',{name:'Create link'}).click();
 await adminPage.getByLabel('Payment link message').waitFor();assert.equal(created,1);
 assert.match(await adminPage.getByLabel('Payment link message').inputValue(),/\/pay\//);
 await adminPage.getByRole('button',{name:'Verify receipt'}).click();
 const confirm=adminPage.getByRole('button',{name:'Confirm payment received'});
 assert(await confirm.isDisabled());
 await adminPage.getByLabel('12-digit UPI reference (UTR)').fill('123456789012');
 await adminPage.getByLabel('Amount actually received (₹)').fill('1999');
 await adminPage.getByLabel('I checked the receiving account',{exact:false}).check();
 await confirm.click();await adminPage.getByText('Receipt verified and order balance updated.').waitFor();assert.equal(verified,1);
 assert.deepEqual(errors,[]);
 console.log('PASS: checkout desktop/mobile, auth isolation, lazy QR, clipboard, report/confirmed/error states, CRM create/share/manual verify');
}finally{await browser?.close();server.kill('SIGTERM')}
