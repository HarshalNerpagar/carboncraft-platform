/** Synthetic browser coverage; every backend call and outgoing write is intercepted. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
const root=fileURLToPath(new URL('../',import.meta.url)), base=process.env.ORDER_STATUS_TEST_URL || 'http://127.0.0.1:5198';
assert.ok(['127.0.0.1','localhost'].includes(new URL(base).hostname));
const server=process.env.ORDER_STATUS_TEST_URL ? null : spawn(process.execPath,['node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5198','--strictPort'],{cwd:root,env:{...process.env,VITE_API_URL:base+'/admin'},stdio:'ignore'});
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn){for(let n=0;n<250;n++){if(await fn())return;await wait(50)}throw new Error('Timeout');}
let browser;
try{
 await until(async()=>{try{return(await fetch(base)).ok}catch{return false}});
 browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 for(const mobile of [false,true]){
  const page=await browser.newPage({viewport:mobile?{width:390,height:844}:{width:1440,height:1000}}),errors=[],writes=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.routeWebSocket(/.*/,()=>{});
  const brand={id:'brand',slug:'carboncraft',name:'CarbonCraft'},customer={id:'customer',name:'Receipt test',phone:'+910000000000'};
  let reviewed=false, followupStatus="queued"; const listStatuses=[];
  const order=()=>({id:'order',order_number:'CC-SYNTHETIC',status:reviewed?'advance_received':'pending',payment_status:reviewed?'advance_paid':'pending',brand,customer,customer_id:customer.id,
   amount:'3999',subtotal:'3999',discount:'0',advance_amount:'500',advance_paid:reviewed?'500':'0',balance_paid:'0',balance_amount:reviewed?'3499':'3999',balance_due:reviewed?'3499':'3999',card_type:'gold',service_type:'full_service',
   created_at:'2026-10-10T16:40:00Z',updated_at:'2026-10-10T16:42:00Z',needs_payment_verification:!reviewed,payment_screenshot_verification_needed:!reviewed,has_payment_proof:true,
   post_payment_followup:reviewed?{status:followupStatus,reason:null,confirmation_sent:followupStatus==='complete',details_sent:followupStatus==='complete'}:null, payment_proof_attachment_id:'proof',payment_proof_received_at:'2026-10-10T16:42:08Z',is_priority:false});
  await page.route('**/*',async route=>{
   const req=route.request(),url=new URL(req.url()),path=url.pathname;
   if(path.startsWith('/admin')){
    const p=path.slice(6);let data={};
    if(req.method()!=='GET'){
     if(p==='/auth/refresh')data={agent:{id:'admin',name:'Tester',role:'admin',is_active:true}};
     else if(p==='/orders/order/verify-payment'){writes.push(req.postDataJSON());reviewed=true;data=order();}
     else throw new Error('Unexpected intercepted write: '+p);
    }else if(p==='/auth/me')data={id:'admin',name:'Tester',role:'admin',is_active:true};
    else if(p==='/orders'){listStatuses.push(url.searchParams.get('status'));data={orders:[order()],total:1,page:1,per_page:20,total_pages:1};}
    else if(p==='/orders/order')data=order();
    else if(p==='/orders/order/payments')data=[];
    else if(p==='/orders/order/timeline')data=[];
    else if(p==='/files/order/order')data=[{id:'proof',file_name:'payment.png',file_type:'image',mime_type:'image/png',is_payment_proof:true,uploaded_at:order().payment_proof_received_at,url:'/admin/files/proof/download'}];
    else if(p==='/files/proof/download')return route.fulfill({contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==','base64')});
    else if(p==='/brands')data={brands:[brand]};
    else if(p==='/auth/agents')data={agents:[]};
    else if(p==='/dashboard/orders/stats')data={total:1,pending:1,confirmed:0,in_production:0,shipped:0,delivered:0,needs_verification:1,total_revenue:0};
    else if(p.endsWith('/attachments'))data=[];
    else if(p.includes('pickup'))data={intents:[],items:[]};
    else if(p==='/upi/requests')data={items:[],enabled:false,balance:'3999'};
    else if(p.includes('/shipments'))data=[];
    return route.fulfill({json:data});
   }
   if(url.origin===base)return route.continue();
   return route.abort();
  });
  await page.goto(base+'/orders?order=order');
  const title=page.getByText('Payment screenshot · verification needed',{exact:true});
  try { await title.waitFor({timeout:12000}); } catch(e) { console.log('TEST DEBUG',page.url(),errors,await page.locator('body').innerText()); throw e; }
  const img=page.getByAltText('Customer payment screenshot').first();await img.waitFor();await until(()=>img.evaluate(el=>el.naturalWidth>0));
  assert.match(await img.getAttribute('src'),/^blob:/);
  assert.ok(await page.getByText(/Requested advance: ₹500/).isVisible());
  assert.ok(await page.getByText(/Screenshot received/).isVisible());
  assert.equal(writes.length,0,'Viewing proof must not credit payment');
  await page.getByRole('button',{name:'Verify bank receipt',exact:true}).click();
  await until(async()=>!(await title.count()));
  assert.deepEqual(writes,[{proof_attachment_id:'proof'}]);
  await page.getByText('Payment verified. Sending the confirmation and required next steps automatically.',{exact:true}).waitFor();
  followupStatus='complete';
  await page.reload();
  await page.getByText('Payment confirmation and required next-step messages have been sent.',{exact:true}).waitFor();
  await page.getByText('Advance received. Awaiting customer card details.',{exact:true}).waitFor();
  assert.ok(await page.getByText('Advance received',{exact:true}).count()>=2, 'Verified advance has correct list and detail labels');
  assert.equal(await page.getByRole('button',{name:'Mark as Confirmed',exact:true}).count(),0,'Do not manufacture completed customer details');
  await page.reload();
  await page.getByText('Advance received. Awaiting customer card details.',{exact:true}).waitFor();
  await page.goto(base+'/orders');
  await page.getByRole('button',{name:'Advance received',exact:true}).click();
  await until(()=>listStatuses.includes('advance_received'));
  assert.deepEqual(writes,[{proof_attachment_id:'proof'}],'Reload/filter must not re-credit payment');
  assert.deepEqual(errors,[]);
  await page.close();console.log(mobile?'Mobile receipt review passed':'Desktop receipt review passed');
 }
}finally{await browser?.close();server?.kill();}
