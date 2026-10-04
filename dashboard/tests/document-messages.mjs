/** Actual inbox rendering with synthetic HTTP only. Documents load on click. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright';
const root=fileURLToPath(new URL('../',import.meta.url));
const base=process.env.DOCUMENT_TEST_URL || 'http://127.0.0.1:5201';
assert.equal(new URL(base).hostname,'127.0.0.1');
const server=process.env.DOCUMENT_TEST_URL ? null : spawn(process.execPath,['node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5201','--strictPort'],{cwd:root,env:{...process.env,VITE_API_URL:base+'/admin'},stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const out=fileURLToPath(new URL('../../output/customer-support-pilot/catalogue-inbox-2026-10-04/',import.meta.url));
await mkdir(out,{recursive:true});
let browser;
try {
 for(let i=0;i<100;i++){try{if((await fetch(base)).ok)break;}catch{}await delay(100);}
 browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 for (const mobile of [false,true]) {
  const context=await browser.newContext({viewport:mobile?{width:390,height:844}:{width:1440,height:1000}});
  const page=await context.newPage(),errors=[],media=[],writes=[],external=[];
  page.on('pageerror',e=>errors.push(e.message));
  await context.routeWebSocket(/.*/,()=>{});
  const now=new Date().toISOString(),brand={id:'brand',slug:'carboncraft',name:'CarbonCraft'};
  const conv={id:'chat',brand,channel:'whatsapp',status:'active',customer:{id:'customer',name:'Catalogue customer',phone:'Synthetic'},tags:[],created_at:now,last_customer_message_at:now};
  const row=(id,extra={})=>({id,conversation_id:'chat',message_type:'document',direction:'outbound',content:null,media_url:'https://untrusted.invalid/carboncraft-design-catalogue-2026-10.pdf',created_at:now,...extra});
  const rows=[row('catalogue',{content:'Browse our designs.',delivery_status:'read'}),row('received',{direction:'inbound',content:'[DOCUMENT] customer brief.pdf',media_url:'https://cdn.invalid/opaque'}),row('blank'),row('badname',{media_url:'local:bad%zz.pdf'}),row('missing',{media_url:null}),row('failed',{delivery_status:'failed',failure_reason:'Media upload error'}),row('reply',{message_type:'text',media_url:null,content:'I like the gold one',reply_to_message_id:'catalogue'})];
  await context.route('**/*',async route=>{
   const req=route.request(),u=new URL(req.url()),p=u.pathname.split('/admin').pop();
   if(u.pathname.includes('/admin/')) {
    if(!['GET','HEAD'].includes(req.method()))writes.push(p);
    let data={};
    if(p.startsWith('/conversations/media/')) {media.push(p);return route.fulfill({contentType:'application/pdf',body:'%PDF-1.7\nSynthetic catalogue\n%%EOF'});}
    if(p==='/auth/refresh')data={agent:{id:'tester',name:'Tester',role:'admin',is_active:true}};
    else if(p==='/brands')data={brands:[brand]};
    else if(p==='/auth/agents')data={agents:[]};
    else if(p==='/conversations/counts')data={all:1,unassigned:1,ad_slugs:[]};
    else if(p==='/conversations')data={items:[conv],total:1,page:1,total_pages:1};
    else if(p==='/conversations/chat')data=conv;
    else if(p.endsWith('/messages'))data={items:[...rows].reverse(),page:1,total_pages:1,total:rows.length};
    else if(p==='/tags')data={tags:[]};
    else if(p.includes('quick-replies'))data={categories:[],replies:[]};
    return route.fulfill({json:data});
   }
   if(u.origin===base)return route.continue();
   external.push(req.url());return route.abort();
  });
  await page.goto(base+'/inbox/carboncraft?conversation=chat');
  const bubble=id=>page.locator(`[data-message-id="${id}"]`);
  const link=bubble('catalogue').getByRole('link',{name:/Open document/});
  await link.waitFor();
  assert.match(await link.getAttribute('href'),/\/conversations\/media\/catalogue$/);
  await bubble('catalogue').getByText('Browse our designs.',{exact:true}).waitFor();
  await bubble('catalogue').getByLabel('Read',{exact:true}).waitFor();
  await bubble('received').getByText('customer brief.pdf',{exact:true}).waitFor();
  assert.equal(await bubble('blank').getByRole('link').count(),1,'captionless document stays visible');
  await bubble('badname').getByText('Document',{exact:true}).waitFor();
  await bubble('missing').getByText('Document unavailable').waitFor();
  assert.equal(await bubble('missing').getByRole('link').count(),0);
  await bubble('failed').getByText('Media upload error',{exact:true}).waitFor();
  assert.equal(media.length,0,'never download 15MB documents while scrolling');
  await bubble('reply').getByRole('button',{name:'View original message'}).click();
  assert.match(await bubble('catalogue').getAttribute('class'),/ring-2/);
  await link.scrollIntoViewIfNeeded();
  await page.screenshot({path:out+`documents-${mobile?'mobile':'desktop'}.png`});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const opened=context.waitForEvent('page');
  await link.click();
  const tab=await opened;
  for(let i=0;i<50&&!media.length;i++)await delay(100);
  assert.deepEqual(media,['/conversations/media/catalogue']);
  await tab.close();
  assert.deepEqual(external,[],'attachments never navigate to customer-supplied origins');
  assert.deepEqual(writes.filter(p=>p!=='/auth/refresh'),[]);
  assert.deepEqual(errors,[]);
  await context.close();
 }
 console.log('PASS: desktop/mobile catalogue attachment, caption, read/failed status, inbound filename, captionless/missing/malformed files, quote navigation, authenticated open-on-click, no eager download or customer writes.');
} finally {await browser?.close();server?.kill();}
