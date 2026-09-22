// Downloads Google's SDK; intercepts ALL analytics collection, so no test hits leave.
const assert=require('node:assert/strict');const{chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const origin=process.env.CATALOGUE_ORIGIN||'http://127.0.0.1:4196';
(async()=>{const b=await chromium.launch({args:['--no-sandbox']});const p=await b.newPage({viewport:{width:390,height:844}});const ga=[];
 await p.route('**/*',async r=>{const u=new URL(r.request().url());
  if(u.origin===origin){if(u.pathname==='/api/track')return r.fulfill({status:200,body:'{}'});return r.continue();}
  if(u.hostname==='www.googletagmanager.com'&&u.pathname==='/gtag/js')return r.continue();
  if(u.pathname.includes('/collect')){
   const lines=(r.request().postData()||'').split(/\r?\n/).filter(Boolean);
   for(const line of lines.length?lines:['']){const e=new URL(u);for(const[k,v]of new URLSearchParams(line))e.searchParams.set(k,v);ga.push(e);}
   return r.fulfill({status:204});
  }
  return r.abort();
 });
 await p.goto(origin+'/designs');await p.waitForTimeout(1800);
 await p.locator('.category-strip a[href$="/prestige"]').click();
 for(let i=0;i<20&&ga.filter(u=>u.searchParams.get('en')==='page_view').length<2;i++)await p.waitForTimeout(500);
 const views=ga.filter(u=>u.searchParams.get('en')==='page_view');
 assert.equal(views.length,2);assert(views[0].searchParams.get('dl').endsWith('/designs'));assert(views[1].searchParams.get('dl').endsWith('/designs/prestige'));
 assert(views.every(u=>u.searchParams.get('tid')==='G-LLXMY0GFRC'));
 const pixel=await p.evaluate(()=>window.fbq.queue.map(x=>Array.from(x)));
 assert(pixel.some(x=>x[0]==='init'&&x[1]==='957103396186636'));assert.equal(pixel.filter(x=>x[1]==='PageView').length,2);
 // Search updates the URL but must not be counted as extra page loads.
 await p.getByRole('button',{name:'Open search',exact:true}).click();await p.getByRole('searchbox').fill('millionaire');await p.waitForTimeout(1200);
 assert.equal(ga.filter(u=>u.searchParams.get('en')==='page_view').length,2);
 console.log('GA4 and Meta configured IDs verified; two route views, zero duplicate search page views. All collection requests intercepted.');
 await p.screenshot({path:'/tmp/cc-launch-search-mobile.png'});await b.close();
})().catch(e=>{console.error(e);process.exit(1)});
