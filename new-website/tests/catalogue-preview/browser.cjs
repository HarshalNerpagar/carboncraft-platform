const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.CATALOGUE_TEST_URL||'http://localhost:3000/catalogue-preview';
const production=process.env.CATALOGUE_LIVE==='1';
const routePath=production?'designs':'catalogue-preview';
const allURL=new RegExp('/'+routePath+'/?$');
(async()=>{const browser=await chromium.launch({args:['--no-sandbox']});const page=await browser.newPage();page.setDefaultTimeout(15000);page.setDefaultNavigationTimeout(15000);const errors=[];
if (process.env.CATALOGUE_ISOLATED==='1') await page.route('**/*',async route=>{const u=new URL(route.request().url());if(u.origin===new URL(base).origin){if(u.pathname==='/api/track')return route.fulfill({status:200,body:'{}'});return route.continue();}if(u.hostname==='carboncraft.in' && u.pathname.startsWith('/catalogue-preview-assets/'))return route.fulfill({response:await route.fetch({url:new URL(base).origin+u.pathname})});return route.abort();});
page.on('pageerror',e=>errors.push(e.message));
for(const width of [320,360,390,430,768,1024,1440]){
 await page.setViewportSize({width,height:900});await page.goto(base,{waitUntil:'networkidle'});
 assert(await page.locator('.cc-preview').isVisible());assert.equal(await page.locator('header').count(),1);assert.equal(await page.locator('footer').count(),1);
 assert.equal(await page.locator('.see-more-card').count(),13);for(const section of await page.locator('.collection-section').all()) assert.equal(await section.locator('.design-card').count(),14);assert.equal(await page.locator('.see-more-card img,.see-more-description,.card-finish,.rail-progress,.card-arrow').count(),0);
 assert.equal(await page.getByRole('searchbox').count(),0);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'overflow '+width);
 const a=await page.locator('.see-more-art').first().boundingBox(),t=await page.locator('.see-more-label').first().boundingBox();assert(t.y>=a.y && t.y+t.height<=a.y+a.height);
 console.log('layout',width,'passed');
}
await page.setViewportSize({width:390,height:844});await page.goto(base,{waitUntil:'networkidle'});
await page.locator('.save-button').first().click();await page.reload({waitUntil:'networkidle'});assert.equal(await page.locator('.save-button').first().getAttribute('aria-pressed'),'true');
await page.getByRole('button',{name:'Open search',exact:true}).click();await page.getByRole('searchbox').fill('Panther Principal');assert.equal(await page.locator('.design-grid .design-card').count(),1);
await page.getByRole('searchbox').fill('unlikelynotfound9876');assert(await page.getByRole('heading',{name:'No designs found.'}).isVisible());await page.keyboard.press('Escape');assert.equal(await page.getByRole('searchbox').count(),0);
assert.equal(await page.getByRole('button',{name:'Search catalogue',exact:true}).count(),0);
assert.equal(await page.locator('.finish-control').count(),0);
assert.equal(await page.locator('.category-strip .category-tile').count(),14);
assert.equal(await page.locator('.category-strip .category-tile').first().innerText(),'All collections');
assert(await page.locator('.all-collections-tile img').evaluate(e=>e.complete&&e.naturalWidth>0));
await page.locator('.see-more-card').first().click();await page.waitForURL('**/'+routePath+'/prestige');console.log('category navigated');assert.equal(await page.locator('.design-grid .design-card').count(),12);await page.getByRole('button',{name:'Show more designs'}).click();assert.equal(await page.locator('.design-grid .design-card').count(),24);
await page.getByRole('button',{name:'Sort / filter',exact:true}).click();await page.getByLabel('Brushed gold',{exact:true}).check();await page.locator('.sheet-bottom .primary-button').click();assert((await page.locator('.design-grid .card-visual img').evaluateAll(es=>es.map(e=>e.alt))).every(x=>x.toLowerCase().includes('gold')));
await page.reload({waitUntil:'networkidle'});assert(page.url().includes('finish=CC-BLANK-03'));assert.equal(await page.locator('.card-finish').count(),0);
const href=await page.locator('.card-visual').first().getAttribute('href');await page.locator('.card-visual').first().click();await page.waitForURL('**'+href);await page.waitForLoadState('networkidle');
assert.equal(await page.locator('h1').count(),1);assert.equal(await page.locator('dialog.design-dialog').count(),0);assert(await page.getByRole('group',{name:'Choose your metal card tier'}).isVisible());
await page.getByRole('button',{name:'View back',exact:true}).click();assert.equal(await page.getByRole('button',{name:'View back',exact:true}).getAttribute('aria-pressed'),'true');
await page.getByRole('button',{name:'View both sides',exact:true}).click();assert.equal(await page.getByRole('button',{name:'View both sides',exact:true}).getAttribute('aria-pressed'),'true');
await page.getByRole('button',{name:/TapNpay ₹/}).click();assert.equal(await page.getByRole('radio',{name:/Self-Transfer/}).count(),0);
if(production){assert.equal(await page.locator('a[href^="/checkout"]').count(),2);assert((await page.locator('a[href^="/checkout"]').first().getAttribute('href')).includes('tier=tapnpay&method=full'));}else{assert.equal(await page.locator('a[href^="/checkout"]').count(),0);assert(await page.getByRole('button',{name:/Reserve this design/}).isDisabled());}
for(const width of [320,390,768,1440]) {await page.setViewportSize({width,height:900});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'product overflow '+width);}
await page.reload({waitUntil:'networkidle'});assert.equal(await page.locator('h1').count(),1);await page.getByRole('link',{name:'All designs',exact:true}).click();await page.waitForURL(allURL);
await page.setViewportSize({width:390,height:844});await page.getByRole('button',{name:'Open menu',exact:true}).click();assert(await page.getByRole('navigation',{name:'Mobile',exact:true}).isVisible());await page.keyboard.press('Escape');
await page.locator('.text-button').filter({hasText:'See all 13'}).click();assert.equal(await page.locator('.category-row').count(),14);await page.getByRole('button',{name:'Close filters'}).click();
// Both reset entry points clear category, search, finish, style, sort and saved-only.
for (const entry of ['strip','menu']) for (const scope of ['', '/prestige']) {
 console.log('reset',entry,scope);
 await page.goto(base+scope+'?finish=CC-BLANK-03&style=minimal&q=unlikely&sort=az&view=saved',{waitUntil:'networkidle'});
 if (entry === 'menu') { await page.locator('.category-control').click(); assert(await page.locator('.all-collections-row img').evaluate(e=>e.complete&&e.naturalWidth>0)); await page.locator('.all-collections-row').click(); }
 else await page.locator('.all-collections-tile').click();
 await page.waitForURL(allURL); await page.waitForLoadState('networkidle');
 assert.equal(await page.locator('.collection-section').count(),13);assert.equal(await page.locator('.active-chip').count(),0);assert.equal(await page.locator('.search-toggle').getAttribute('aria-expanded'),'false');
}
// Category selection must be a client transition and retain the horizontal strip.
await page.goto(base,{waitUntil:'networkidle'});
await page.evaluate(()=>{window.__ccNavigationMarker='retained';});
const travel=page.locator('.category-strip a[href$="/travel"]');
await travel.scrollIntoViewIfNeeded();
const stripBefore=await page.locator('.category-strip').evaluate(e=>e.scrollLeft);assert(stripBefore>100);
await travel.click();await page.waitForURL('**/'+routePath+'/travel');await page.locator('.results-heading h2').filter({hasText:'Travel & places'}).waitFor();
assert.equal(await page.evaluate(()=>window.__ccNavigationMarker),'retained','category must not reload document');
assert(Math.abs(await page.locator('.category-strip').evaluate(e=>e.scrollLeft)-stripBefore)<5,'category strip must retain position');
await page.goBack();await page.locator('.collection-section').first().waitFor();
assert.equal(await page.evaluate(()=>window.__ccNavigationMarker),'retained');
assert(Math.abs(await page.locator('.category-strip').evaluate(e=>e.scrollLeft)-stripBefore)<5,'Back must retain strip position');
assert.deepEqual(errors,[]);console.log('collapsed search, text-only See more, saved state, categories, filters, shared product template, gallery, preview reservation guard and mobile menu passed');await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
