// Failure and waiting scenarios. All courier-affecting requests are intercepted.
const { chromium } = require('../../dashboard/node_modules/playwright');
const assert = require('node:assert/strict');
const base = process.env.PREVIEW_URL || 'http://127.0.0.1:3107';
const token = `${'synthetic'.repeat(4)}.${'b'.repeat(64)}`;
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const address = { name: 'Test Customer', phone: '9999999999', email: 'synthetic@example.test', address: '10 Test Street', landmark: 'Near Test Garden', pincode: '422003', city: 'Nashik', state: 'Maharashtra' };
(async () => {
 const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
 try {
  let mutations = 0;
  for (const width of [360,390]) {
   const page = await browser.newPage({ viewport: { width, height: 844 } });
   const errors = [];page.on('pageerror',e=>errors.push(e.message));let pinFails=true;
   await page.route('**/*',async route=>{
    const req=route.request(),url=req.url();
    if(url.includes('/api/pickups/')) {
     if(req.method()!=='GET'){mutations++;return route.abort();}
     await pause(700);return route.fulfill({json:{state:'awaiting_confirmation',can_confirm:true}});
    }
    if(url.includes('/api/shipping/pincode/')) {
     const pin=url.split('/').pop();
     if(pin==='999999'&&pinFails)return route.fulfill({json:{success:false}});
     await pause(pin==='160036'?1300:100);
     try{return await route.fulfill({json:{success:true,city:pin==='160036'?'Chandigarh':'Nashik',state:pin==='160036'?'Chandigarh':'Maharashtra'}});}catch{return;}
    }
    if(!url.startsWith(base)||req.method()!=='GET')return route.abort();return route.continue();
   });
   await page.goto(`${base}/pickup/forward/${token}`,{waitUntil:'domcontentloaded'});
   await page.getByText('Loading your collection request…',{exact:true}).waitFor();
   assert.equal(await page.locator('[class*=animate-spin]').count()>0,true);
   const review=page.getByRole('button',{name:'Review collection address'});await review.waitFor();
   const city=page.getByLabel('City',{exact:true}),state=page.getByLabel('State',{exact:true});
   assert.equal(await city.getAttribute('readonly'),'');assert.equal(await state.getAttribute('readonly'),'');
   await page.getByLabel('PIN code',{exact:true}).fill('999999');
   await page.getByRole('button',{name:'Retry PIN code lookup'}).waitFor();
   assert.equal(await review.isDisabled(),true);assert.equal(await city.inputValue(),'');assert.equal(await state.inputValue(),'');
   pinFails=false;await page.getByRole('button',{name:'Retry PIN code lookup'}).click();
   await page.getByText('City and state verified from your PIN code').waitFor();
   await page.getByLabel('PIN code',{exact:true}).fill('160036');await page.getByText('Checking PIN code…').waitFor();
   assert.equal(await city.inputValue(),'');await pause(500);
   await page.getByLabel('PIN code',{exact:true}).fill('422003');await page.getByText('City and state verified from your PIN code').waitFor();await pause(1500);
   assert.equal(await city.inputValue(),'Nashik');assert.equal(await state.inputValue(),'Maharashtra');
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);assert.deepEqual(errors,[]);
   await page.screenshot({path:`/opt/carboncraft/output/pickup-form-${width}.png`,fullPage:true});await page.close();
  }
  {
   const page=await browser.newPage({viewport:{width:390,height:844}});let reads=0;
   await page.route('**/*',async route=>{
    const req=route.request(),url=req.url();
    if(url.includes('/api/pickups/')) {
     assert.equal(req.method(),'GET');reads++;
     if(reads===1)return route.fulfill({json:{state:'queued',phone_verified:false,address}});
     await pause(10500);return route.fulfill({json:{state:'awaiting_otp',address,can_verify_otp:true,can_request_otp:false}});
    }
    if(!url.startsWith(base)||req.method()!=='GET')return route.abort();return route.continue();
   });
   await page.goto(`${base}/pickup/forward/${token}`);await page.getByRole('heading',{name:'Your request is queued'}).waitFor();
   assert.equal(await page.locator('[class*=animate-spin]').count()>0,true);
   await page.screenshot({path:'/opt/carboncraft/output/pickup-processing-mobile.png',fullPage:true});
   await page.getByLabel('Six-digit courier code').waitFor({timeout:19000});assert.equal(reads,2,'Slow poll is serialized');await page.close();
  }
  {
   const page=await browser.newPage({viewport:{width:390,height:844},reducedMotion:'reduce'});await page.clock.install();
   await page.route('**/*',route=>{
    const req=route.request();if(req.url().includes('/api/pickups/')){assert.equal(req.method(),'GET');return route.fulfill({json:{state:'booking',phone_verified:true,address}});}
    if(!req.url().startsWith(base)||req.method()!=='GET')return route.abort();return route.continue();
   });
   await page.goto(`${base}/pickup/forward/${token}`);await page.getByRole('heading',{name:'Arranging your courier'}).waitFor();await page.clock.fastForward(47000);
   await page.getByText('Taking longer than usual',{exact:true}).waitFor();
   assert.equal(await page.locator('[class*=animate-spin]').first().evaluate(el=>getComputedStyle(el).animationName),'none');
   assert.equal(await page.getByRole('button',{name:'Confirm collection address'}).count(),0);await page.close();
  }
  {
   const page=await browser.newPage({viewport:{width:390,height:844}});
   let confirmations=0, failStatus=false;
   let view={state:'awaiting_confirmation',can_confirm:true,address};
   await page.route('**/*',route=>{
    const req=route.request(),url=req.url();
    if(url.includes('/api/shipping/pincode/'))return route.fulfill({json:{success:true,city:'Nashik',state:'Maharashtra'}});
    if(url.includes('/api/pickups/')) {
     if(req.method()==='POST') {
      assert.equal(url.endsWith('/confirm'),true);confirmations++;failStatus=true;
      view={state:'queued',phone_verified:false,address};
      return route.fulfill({status:503,json:{detail:'Synthetic connection interrupted'}});
     }
     if(failStatus)return route.fulfill({status:503,json:{detail:'Synthetic status unavailable'}});
     return route.fulfill({json:view});
    }
    if(!url.startsWith(base)||req.method()!=='GET')return route.abort();return route.continue();
   });
   await page.goto(`${base}/pickup/forward/${token}`);await page.getByText('City and state verified from your PIN code').waitFor();
   await page.getByRole('button',{name:'Review collection address'}).click();await page.getByRole('checkbox').check();
   await page.getByRole('button',{name:'Confirm collection address'}).click();
   await page.getByText(/Connection interrupted. Your request may already be saved/).waitFor();
   assert.equal(await page.getByRole('button',{name:'Confirm collection address'}).isDisabled(),true);
   failStatus=false;await page.getByRole('button',{name:'Check pickup status'}).click();
   await page.getByRole('heading',{name:'Your request is queued'}).waitFor();
   assert.equal(confirmations,1,'Lost response recovers by GET, never replays the confirmation');await page.close();
  }
  {
   const page=await browser.newPage({viewport:{width:390,height:844}});await page.clock.install();
   await page.route('**/*',route=>{
    const req=route.request(),url=req.url();
    if(url.includes('/api/pickups/'))return route.fulfill({json:{state:'awaiting_confirmation',can_confirm:true}});
    if(url.includes('/api/shipping/pincode/'))return; // Hold the request until the browser deadline aborts it.
    if(!url.startsWith(base)||req.method()!=='GET')return route.abort();return route.continue();
   });
   await page.goto(`${base}/pickup/forward/${token}`);await page.getByRole('button',{name:'Review collection address'}).waitFor();
   await page.getByLabel('PIN code',{exact:true}).fill('422003');await page.clock.fastForward(17000);
   await page.getByRole('button',{name:'Retry PIN code lookup'}).waitFor();
   assert.equal(await page.getByRole('button',{name:'Review collection address'}).isDisabled(),true);await page.close();
  }
  assert.equal(mutations,0);
  console.log('PASS: mobile loading/progress, PIN failure/retry/read-only/stale responses, slow serialized polling, long-wait guidance, reduced motion, bounded PIN timeout and lost-response recovery; zero provider mutations');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
