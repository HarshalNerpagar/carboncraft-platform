// Exercises the release container + real Next API proxies, backed ONLY by mock-backend.cjs.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const data=require('../../components/catalogue-preview/catalogue.json');
const base=process.env.CATALOGUE_ORIGIN||'http://127.0.0.1:4196';
if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Payment tests must never run against production');
(async()=>{
 const browser=await chromium.launch({args:['--no-sandbox']});let ip=10;const errors=[];
 async function page(mode='success'){
  const ctx=await browser.newContext({viewport:{width:390,height:844},extraHTTPHeaders:{'x-forwarded-for':`192.0.2.${ip++}`}});
  await ctx.route('**/*',async route=>{
   const u=new URL(route.request().url());
   if(u.origin===base){if(u.pathname.startsWith('/api/analytics'))return route.fulfill({status:200,body:'{}'});return route.continue();}
   if(u.hostname==='carboncraft.in'&&u.pathname.startsWith('/catalogue-preview-assets/'))return route.fulfill({response:await route.fetch({url:base+u.pathname})});
   return route.abort();
  });
  await ctx.addInitScript(mode=>{
   window.Razorpay=class{constructor(options){this.options=options;window.__paymentOptions=options;}open(){
    if(mode==='dismiss')return this.options.modal.ondismiss();
    return this.options.handler({razorpay_payment_id:mode==='unverified'?'pay_unverified':'pay_isolated',razorpay_order_id:this.options.order_id,razorpay_signature:'isolated-fixture-signature'});
   }};
  },mode);
  const p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));return p;
 }
 const cases=[
  {finish:'CC-BLANK-01',tier:'classic',method:'self',plan:'deposit',price:2999,pay:1000},
  {finish:'CC-BLANK-02',tier:'classic',method:'full',plan:'cod',price:3499,pay:1400,pickup:true},
  {finish:'CC-BLANK-03',tier:'tapnpay',method:'full',plan:'deposit',price:6999,pay:2000},
  {finish:'CC-BLANK-04',tier:'classic',method:'self',plan:'cod',price:2999,pay:1000},
 ];
 for(const c of cases){
  const d=data.designs.find(d=>d.finish===c.finish),finish=data.finishes.find(f=>f.id===c.finish);
  const p=await page();
  await p.goto(`${base}/design/${d.id.toLowerCase()}`,{waitUntil:'networkidle'});
  assert(await p.getByRole('heading',{name:d.name,exact:true}).isVisible());
  assert(await p.getByText('This is the finish you are ordering.',{exact:false}).isVisible());
  await p.getByRole('button',{name:'View back',exact:true}).click();
  await p.getByRole('button',{name:'View front',exact:true}).click();
  if(c.tier==='tapnpay')await p.getByRole('button',{name:/TapNpay ₹/}).click();
  else if(c.method==='full')await p.locator('label[for="method-full"]').click();
  await p.getByRole('link',{name:/Reserve this design/}).click();
  await p.waitForURL('**/checkout?**');
  assert(await p.getByRole('heading',{name:'Reserve your card'}).isVisible());
  assert(await p.getByText(finish.description,{exact:true}).isVisible());
  if(c.plan==='cod')await p.locator('label[for="plan-cod"]').click();
  if(c.pickup)await p.getByRole('button',{name:/Doorstep pickup/}).click();
  await p.getByRole('button',{name:`Pay ₹${c.pay.toLocaleString('en-IN')}`,exact:true}).click();
  await p.waitForURL('**/checkout/details/CC-TEST-0001');
  const tracking=await p.evaluate(()=>({pixel:(window.fbq?.queue||[]).map(x=>Array.from(x)),ga:(window.dataLayer||[]).map(x=>Array.from(x))}));
  assert.equal(tracking.pixel.filter(x=>x[1]==='ViewContent').length,1);
  assert.equal(tracking.pixel.filter(x=>x[1]==='InitiateCheckout').length,1);
  const purchases=tracking.pixel.filter(x=>x[1]==='Purchase');assert.equal(purchases.length,1);assert.equal(purchases[0][2].value,c.pay);assert.equal(purchases[0][2].currency,'INR');
  assert.equal(tracking.ga.filter(x=>x[1]==='view_item').length,1);assert.equal(tracking.ga.filter(x=>x[1]==='begin_checkout').length,1);
  const gaPurchase=tracking.ga.filter(x=>x[1]==='purchase');assert.equal(gaPurchase.length,1);assert.equal(gaPurchase[0][2].value,c.pay);assert.equal(gaPurchase[0][2].transaction_id,purchases[0][3].eventID);
  const opts=await p.evaluate(()=>({amount:window.__paymentOptions.amount,key:window.__paymentOptions.key}));
  assert.equal(opts.amount,c.pay*100);assert.equal(opts.key,'rzp_test_isolated');
  const records=await fetch('http://127.0.0.1:4198/__records').then(r=>r.json());
  const mint=records.filter(r=>r.path.endsWith('/create-razorpay-order')).at(-1).body.order;
  const saved=records.filter(r=>r.path.endsWith('/orders/create')).at(-1).body;
  for(const x of [mint,saved]){
   assert.equal(x.product.id,d.id.toLowerCase());assert.equal(x.product.name,d.name);assert.equal(x.product.price,c.price);
   assert.equal(x.selectedColor,finish.description);assert.equal(x.productImage,'https://carboncraft.in/catalogue-preview-assets/'+d.image);
   assert.equal(x.paymentDetails.payNow,c.pay);assert.equal(x.tier,c.tier);assert.equal(x.method,c.method);
  }
  await p.getByLabel('Name to engrave',{exact:true}).fill('TEST CUSTOMER');
  await p.getByLabel('Delivery name',{exact:true}).fill('Test Customer');
  await p.getByLabel('Address',{exact:true}).fill('123 Isolated Test Street');
  await p.getByLabel('City',{exact:true}).fill('Nashik');
  await p.getByLabel('State',{exact:true}).fill('Maharashtra');
  await p.getByLabel('Pincode',{exact:true}).fill('422001');
  await p.locator('button[type="submit"]').click();
  await p.waitForURL('**/checkout/done?**');
  assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await p.context().close();console.log('checkout and details passed',c.finish,c.tier,c.method,c.plan,'pickup',!!c.pickup);
 }
 for(const mode of ['dismiss','unverified']){
  const p=await page(mode);await p.goto(base+'/checkout?design=cc-n365&tier=classic&method=self',{waitUntil:'networkidle'});
  await p.getByRole('button',{name:'Pay ₹1,000',exact:true}).click();
  await p.getByRole('heading',{name:'Payment not confirmed'}).waitFor();
  await p.reload({waitUntil:'networkidle'});assert(await p.getByRole('heading',{name:'Payment not confirmed'}).isVisible());
  assert.equal(await p.locator('button').filter({hasText:/^Pay ₹/}).count(),0);
  await p.context().close();console.log(mode,'safely stays pending after reload');
 }
 const fail=await page();await fail.route('**/api/razorpay/order',r=>r.fulfill({status:502,contentType:'application/json',body:JSON.stringify({ok:false,message:'Isolated gateway outage'})}));
 await fail.goto(base+'/checkout?design=cc-n365',{waitUntil:'networkidle'});await fail.getByRole('button',{name:'Pay ₹1,000',exact:true}).click();
 await fail.getByText('Isolated gateway outage',{exact:true}).waitFor();assert(await fail.getByRole('button',{name:'Pay ₹1,000',exact:true}).isEnabled());await fail.context().close();
 const invalid=await page();await invalid.goto(base+'/checkout?design=missing-design',{waitUntil:'networkidle'});assert.equal(await invalid.locator('button').filter({hasText:/^Pay ₹/}).count(),0);
 await invalid.goto(base+'/checkout/details/FAKE-ORDER',{waitUntil:'networkidle'});assert.equal(await invalid.getByLabel('Name to engrave',{exact:true}).count(),0);await invalid.context().close();
 // Forged artwork, name and finish are replaced server-side before the backend stash.
 const testOrder={kind:'catalog',tier:'classic',method:'self',service:'diy',selectedColor:'FORGED',productImage:'https://evil.invalid/card.png',product:{id:'cc-n365',name:'FORGED',price:1},paymentDetails:{price:1,total:1,payNow:1}};
 const response=await fetch(base+'/api/razorpay/order',{method:'POST',headers:{'content-type':'application/json','x-forwarded-for':'192.0.2.200'},body:JSON.stringify({amount:100000,order:testOrder})});assert.equal(response.status,200);
 const last=(await fetch('http://127.0.0.1:4198/__records').then(r=>r.json())).filter(r=>r.path.endsWith('/create-razorpay-order')).at(-1).body.order;
 assert.equal(last.product.price,2999);assert.equal(last.paymentDetails.total,2999);assert(last.requirements.includes('Finish:'));assert.notEqual(last.product.name,'FORGED');assert.notEqual(last.selectedColor,'FORGED');assert(last.productImage.startsWith('https://carboncraft.in/'));
 const bad=await fetch(base+'/api/razorpay/order',{method:'POST',headers:{'content-type':'application/json','x-forwarded-for':'192.0.2.201'},body:JSON.stringify({amount:1,order:testOrder})});assert.equal(bad.status,400);
 const results=await Promise.all(Array.from({length:12},()=>fetch(base+'/api/razorpay/order',{method:'POST',headers:{'content-type':'application/json','x-forwarded-for':'192.0.2.202'},body:'{}'}).then(r=>r.status)));assert(results.includes(429));
 assert.deepEqual(errors,[]);await browser.close();console.log('failure, cancellation, unverified callback, unknown product, sessionless details, canonical fulfilment and rate-limit tests passed');
})().catch(e=>{console.error(e);process.exit(1)});
