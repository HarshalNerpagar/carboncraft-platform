const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.CATALOGUE_TEST_URL||'http://localhost:3000/catalogue-preview';
(async()=>{const browser=await chromium.launch({args:['--no-sandbox']}); const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
for (const width of [320,360,390,430,768,1024,1440]) {
 await page.setViewportSize({width,height:900});await page.goto(base,{waitUntil:'networkidle'});await page.locator('.cc-preview .category-art').first().waitFor();
 assert(await page.locator('.cc-preview').isVisible());assert.equal(await page.locator('header').count(),1);assert.equal(await page.locator('footer').count(),1);
 assert.equal(await page.locator('.see-more-card').count(),13);assert.equal(await page.locator('.rail-progress,.card-arrow').count(),0);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'overflow '+width);
 console.log('layout',width,'passed');
}
await page.setViewportSize({width:390,height:844});await page.goto(base,{waitUntil:'networkidle'});
await page.locator('.save-button').first().click();await page.reload({waitUntil:'networkidle'});assert.equal(await page.locator('.save-button').first().getAttribute('aria-pressed'),'true');
await page.locator('.card-visual').first().click();assert(await page.locator('.design-dialog').isVisible());await page.getByRole('button',{name:'Back',exact:true}).click();assert.equal(await page.locator('.detail-image').getAttribute('data-side'),'back');await page.getByRole('button',{name:'Close design preview'}).click();
await page.locator('.see-more-card').first().click();await page.waitForURL('**/catalogue-preview/prestige');assert.equal(await page.locator('.design-grid .design-card').count(),12);assert.equal(await page.locator('.results-heading h2').innerText(),'Prestige & ambition');await page.getByRole('button',{name:'Show more designs'}).click();assert.equal(await page.locator('.design-grid .design-card').count(),24);
await page.locator('.finish-control').click();await page.getByLabel('Brushed gold',{exact:true}).check();await page.locator('.sheet-bottom .primary-button').click();assert((await page.locator('.design-grid .card-finish').allTextContents()).every(x=>x.includes('Brushed gold')));
await page.reload({waitUntil:'networkidle'});assert((await page.locator('.design-grid .card-finish').allTextContents()).every(x=>x.includes('Brushed gold')));
await page.goto(base,{waitUntil:'networkidle'});await page.getByRole('searchbox').fill('Panther Principal');assert.equal(await page.locator('.design-grid .design-card').count(),1);
await page.getByRole('searchbox').fill('unlikelynotfound9876');assert(await page.getByRole('heading',{name:'No designs found.'}).isVisible());
await page.goto(base,{waitUntil:'networkidle'});await page.getByRole('button',{name:'Open menu',exact:true}).click();assert(await page.getByRole('navigation',{name:'Mobile',exact:true}).isVisible());await page.keyboard.press('Escape');
await page.locator('.text-button').filter({hasText:'See all 13'}).click();assert.equal(await page.locator('.category-row').count(),14);await page.getByRole('button',{name:'Close filters'}).click();
assert.deepEqual(errors,[]);console.log('saved state, front/back modal, category route, pagination, filters, URL persistence, search and shared mobile menu passed');
await browser.close();})().catch(e=>{console.error(e);process.exit(1)});
