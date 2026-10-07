#!/usr/bin/env node
// Real Next proxy/SSR on an isolated candidate, backed only by this in-memory fixture.
// No production API, payment provider, customer messages or analytics are reachable.
const assert=require('node:assert/strict'),http=require('node:http'),crypto=require('node:crypto'),fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process');
const {chromium}=require('./website-release/node_modules/playwright');
const image=process.argv[2],out=path.resolve(process.argv[3]||'output/advance-offer-2026-10-08/browser');
if(!image)throw Error('Usage: node scripts/check-advance-offer.cjs IMAGE OUTPUT');
const KEY='isolated-advance-browser-fixture',records=[],name='cc-advance-fixture-'+crypto.randomBytes(5).toString('hex');
const base='http://127.0.0.1:4196';let gateway=0;
const server=http.createServer(async(req,res)=>{
 const url=new URL(req.url,'http://127.0.0.1');let raw='';for await(const c of req)raw+=c;
 const body=raw?JSON.parse(raw):{};records.push({path:url.pathname,body});
 const send=(status,data)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(data));};
 if(req.headers['x-api-key']!==KEY)return send(401,{success:false});
 if(url.pathname.endsWith('/create-razorpay-order')){
  const c=body.order,amount=Number(url.searchParams.get('amount'));let advance=c.tier==='tapnpay'?2000:1000;
  if(c.advance_offer){const [payload,sig]=c.advance_offer.token.split('.');assert.equal(sig,crypto.createHmac('sha256',KEY).update('carboncraft-advance-offer-v1:'+payload).digest('hex'));const claim=JSON.parse(Buffer.from(payload,'base64url'));if(claim.variant==='treatment_500'&&c.tier==='classic'&&c.kind==='catalog'&&c.paymentOption==='advance')advance=500;}
  assert.equal(amount,advance+(c.needsPickup?400:0));
  return send(200,{success:true,razorpay_order_id:'order_fixture_'+(++gateway),razorpay_key_id:'rzp_test_fixture',amount:amount*100,currency:'INR'});
 }
 if(url.pathname.endsWith('/orders/create'))return send(200,{success:true,payment_verified:true,verified_amount:body.paymentDetails.payNow,verified_currency:'INR',first_paid_event_id:'cc-first-paid-12345678-1234-1234-1234-123456789abc',order_number:'CC-TEST-0001',order_token:'isolated-fixture',customer_phone:'9000000000'});
 if(url.pathname.endsWith('/events'))return send(200,{success:true,stored:body.events?.length||0});
 if(url.pathname.includes('/pincode/'))return send(200,{serviceable:true,cod:true});
 return send(404,{success:false,message:'Unmocked fixture endpoint'});
});
(async()=>{
 await new Promise((ok,no)=>{server.once('error',no);server.listen(4178,'127.0.0.1',ok);});
 let browser;let fixtureIp=20;const results=[];fs.mkdirSync(out,{recursive:true});
 try{
  cp.execFileSync('docker',['run','-d','--name',name,'--network','host','--read-only','--tmpfs','/tmp','--tmpfs','/app/.next/cache:uid=1001,gid=1001','-e','PORT=4196','-e','HOSTNAME=127.0.0.1','-e','WEBSITE_API_KEY='+KEY,'-e','API_BASE_URL=http://127.0.0.1:4178/api/v1',image],{stdio:'pipe'});
  for(let i=0;i<40;i++){try{const r=await fetch(base);if(r.ok)break;}catch{}await new Promise(r=>setTimeout(r,250));}
  browser=await chromium.launch({args:['--no-sandbox']});
  const cases=[
   {variant:'control_1000',kind:'catalog',tier:'classic',method:'self',plan:'deposit',pay:1000,total:2999,width:1280},
   {variant:'treatment_500',kind:'catalog',tier:'classic',method:'self',plan:'deposit',pay:500,total:2999,width:390},
   {variant:'treatment_500',kind:'catalog',tier:'classic',method:'full',plan:'deposit',pickup:true,pay:900,total:3899,width:390},
   {variant:'treatment_500',kind:'catalog',tier:'classic',method:'self',plan:'cod',pay:1000,total:3399,width:390},
   {variant:'treatment_500',kind:'catalog',tier:'tapnpay',method:'full',plan:'deposit',pay:2000,total:6999,width:390},
   {variant:'treatment_500',kind:'custom',tier:'classic',method:'self',plan:'deposit',pay:1000,total:3999,width:390},
  ];
  for(const c of cases){
   const context=await browser.newContext({viewport:{width:c.width,height:844},serviceWorkers:'block',extraHTTPHeaders:{'x-forwarded-for':'192.0.2.'+(fixtureIp++),'cf-connecting-ip':'192.0.2.'+fixtureIp}});const errors=[];
   await context.route('**/*',async route=>{const r=route.request(),u=new URL(r.url());if(u.hostname==='carboncraft.in'&&u.pathname.startsWith('/catalogue-preview-assets/')&&r.method()==='GET')return route.fulfill({response:await route.fetch({url:base+u.pathname})});return u.origin===base?route.continue():route.abort();});
   await context.addInitScript(()=>{window.Razorpay=class{constructor(o){this.o=o;}open(){this.o.handler({razorpay_payment_id:'pay_fixture',razorpay_order_id:this.o.order_id,razorpay_signature:'fixture'});}};});
   const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));let found=false;
   for(let attempt=0;attempt<32;attempt++){await context.clearCookies();await page.goto(base,{waitUntil:'networkidle'});if(await page.locator('[data-advance-variant]').getAttribute('data-advance-variant')===c.variant){found=true;break;}}
   assert.ok(found);assert.ok(await page.getByText('Classic cards from',{exact:false}).isVisible());
   if(c.kind==='catalog'&&c.tier==='classic'&&c.method==='self'&&c.plan==='deposit'){
    await page.screenshot({path:path.join(out,'home-'+c.variant+'.png'),fullPage:false});
    await page.goto(base+'/design/cc-n365',{waitUntil:'networkidle'});
    assert.ok(await page.getByRole('link',{name:'Book this design with ₹'+(c.variant==='treatment_500'?'500':'1,000'),exact:false}).first().isVisible());
    assert.equal(await page.locator('[data-advance-variant]').getAttribute('data-advance-variant'),c.variant);
    await page.getByRole('link',{name:'Book this design with ₹'+(c.variant==='treatment_500'?'500':'1,000'),exact:false}).first().scrollIntoViewIfNeeded();
    await page.screenshot({path:path.join(out,'product-'+c.variant+'.png'),fullPage:false});
   }
   const url=base+'/checkout?design='+(c.kind==='custom'?'custom&custom=1':'cc-n365')+'&tier='+c.tier+'&method='+c.method;
   await page.goto(url,{waitUntil:'networkidle'});
   if(c.plan==='cod')await page.locator('label[for="plan-cod"]').click();
   if(c.pickup)await page.getByRole('button',{name:/Doorstep pickup/}).click();
   assert.equal(await page.locator('input[type="tel"],input[type="email"]').count(),0);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   await page.getByRole('button',{name:'Pay ₹'+c.pay.toLocaleString('en-IN'),exact:true}).click();
   await page.waitForURL(c.kind==='custom'?'**/checkout/done?**':'**/checkout/details/CC-TEST-0001');
   const mint=records.filter(r=>r.path.endsWith('/create-razorpay-order')).at(-1).body.order;
   const final=records.filter(r=>r.path.endsWith('/orders/create')).at(-1).body;
   assert.equal(mint.paymentDetails.payNow,c.pay);assert.equal(final.paymentDetails.payNow,c.pay);assert.equal(mint.paymentDetails.total,c.total);assert.equal(final.paymentDetails.total,c.total);
   assert.equal(final.advance_offer.token,mint.advance_offer.token);
   const purchases=await page.evaluate(()=>window.fbq.queue.filter(x=>x[1]==='Purchase').map(x=>Array.from(x)));
   assert.equal(purchases.length,1);assert.equal(purchases[0][2].value,c.pay);assert.equal(purchases[0][2].currency,'INR');
   assert.equal(errors.length,0);results.push({...c,passed:true,quoted_total_preserved:true,real_payment_requests:0});await context.close();
  }
  const exposures=records.filter(r=>r.path.endsWith('/events')).flatMap(r=>r.body.events||[]).filter(e=>e.event==='advance_offer_exposure');
  assert.ok(exposures.some(e=>e.meta.advance_variant==='treatment_500'));assert.ok(exposures.some(e=>e.meta.advance_variant==='control_1000'));
  assert.ok(exposures.every(e=>e.meta.advance_experiment==='CC-ADVANCE-20261008'&&!('token' in e.meta)&&!('offer' in e.meta)));
  const report={observed_at:new Date().toISOString(),passed:true,mode:'isolated_actual_next_proxy_and_mock_backend',real_payment_requests:0,cases:results,exposure_stamping:true};
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));
 }finally{if(browser)await browser.close();cp.spawnSync('docker',['rm','-f',name],{stdio:'ignore'});await new Promise(r=>server.close(r));}
})().catch(e=>{console.error(JSON.stringify({passed:false,error:e.message,mode:'isolated_no_production_writes'}));process.exitCode=1;});
