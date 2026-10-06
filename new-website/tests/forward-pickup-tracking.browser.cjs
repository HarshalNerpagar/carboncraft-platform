// Compiled customer tracking: no booking/OTP/WhatsApp mutations.
const { chromium } = require('../../dashboard/node_modules/playwright');
const assert = require('node:assert/strict');
const base = process.env.PREVIEW_URL || 'http://127.0.0.1:3107';
const token = 'synthetic-tracking.'+'a'.repeat(64);
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 try {
  for(const width of [390,1440]) {
   const page=await browser.newPage({viewport:{width,height:844}});await page.clock.install();
   let reads=0;
   await page.route('**/*',route=>{
    const request=route.request(),url=request.url();
    if(url.includes('/api/pickups/')) {
     assert.equal(request.method(),'GET');reads++;
     return route.fulfill({json:{state:reads===1?'pickup_scheduled':'pickup_exception',awb:'SYNTHETIC-AWB',courier:'DTDC Air',label_ready:true,pickup_date:'8 October 2026',tracking_status:reads===1?'PICKUP SCHEDULED':'PICKUP FAILED',tracking_checked_at:'2026-10-07T06:30:00Z'}});
    }
    if(!url.startsWith(base)||request.method()!=='GET')return route.abort();
    return route.continue();
   });
   await page.goto(`${base}/pickup/forward/${token}`);
   await page.getByRole('heading',{name:'Your pickup is scheduled'}).waitFor();
   assert.equal(await page.getByText(/Status last checked:/).count(),1);
   await page.clock.fastForward(31000);
   await page.getByRole('heading',{name:'Your courier record'}).waitFor();
   assert.equal(await page.getByText('SYNTHETIC-AWB',{exact:true}).count(),1);
   assert.equal(await page.getByRole('link',{name:'Download collection label'}).count(),1);
   assert.equal(await page.getByRole('button',{name:'Confirm collection address'}).count(),0);
   assert.equal(reads,2);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   await page.close();
  }
  console.log('PASS: scheduled tracking refreshes into exception with AWB and protected PDF preserved, no duplicate booking actions, mobile/desktop; GET only');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
