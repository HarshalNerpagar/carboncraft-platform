/** Private-panel recovery regression. Every API call and WebSocket is synthetic.
 * Run: node tests/mira-recovery.mjs
 * Optional MIRA_TEST_URL must point at a local preview.
 */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('../', import.meta.url));
const base = process.env.MIRA_TEST_URL || 'http://127.0.0.1:5197';
assert(['127.0.0.1', 'localhost'].includes(new URL(base).hostname), 'Use a local preview');
const server = process.env.MIRA_TEST_URL ? null : spawn(process.execPath,
  ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5197', '--strictPort'],
  { cwd: root, env: { ...process.env, VITE_API_URL: `${base}/api/v1/admin` }, stdio: 'ignore' });
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(check, label, timeout = 15000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) { if (await check()) return; await delay(50); }
  throw new Error(`Timed out: ${label}`);
}
const requestText = 'Answer the customer question and prepare the agreed payment QR.';
const initialEntries = Array.from({length:3}, (_,i) => ({ id:`entry-${i}`, kind:'draft',
  content:requestText, status:'needs_information', author:'Test admin',
  created_at:`2026-10-06T08:0${i}:00Z`, result:{answer:'The latest payment consent needs to be rechecked.',
    preparation_failure:{code:'consent_context_incomplete',stage:'payment_preparation'}} }));
let browser;
try {
  await until(async () => { try { return (await fetch(base)).ok; } catch { return false; } }, 'preview startup');
  browser = await chromium.launch({headless:true,args:['--no-sandbox']});
  const scenarios = [];
  async function fixture({mobile=false,runtimeReady=true,failCreate=false,latestReady=false}={}) {
    const page = await browser.newPage({viewport:mobile?{width:390,height:844}:{width:1512,height:982}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const brand = {id:'test-brand',slug:'carboncraft',name:'CarbonCraft',color:'#222'};
    const conversation = {id:'test-chat',customer:{id:'test-customer',name:'Recovery Test Customer',phone:'+910000000000',lead_status:'new_lead',lead_score:0},
      brand,channel:'whatsapp',status:'active',last_message:'Please send the QR.',tags:[],needs_attention:true,
      created_at:new Date().toISOString(),last_customer_message_at:new Date().toISOString()};
    const state = {posts:[],failCreate,entries:structuredClone(initialEntries)};
    if(latestReady) state.entries.push({...state.entries[2],id:'latest-ready',status:'ready',created_at:'2026-10-06T09:00:00Z',result:{answer:'Prepared for review.',draft:'Your request is ready.'}});
    await page.routeWebSocket(/.*/, () => {});
    await page.route('**/*', async route => {
      const req=route.request(); const url=new URL(req.url());
      if(url.pathname.includes('/api/') || url.pathname.includes('/admin/')) {
        const path=url.pathname.split('/admin').pop();
        let data={}; let status=200;
        if(req.method()==='POST') {
          if(path.endsWith('/auth/refresh')) data={agent:{id:'test-admin',name:'Test admin',role:'admin',is_active:true}};
          else if(path.endsWith('/mira/entries')) {
            const body=req.postDataJSON(); state.posts.push({path,body}); await delay(500);
            if(state.failCreate){status=503;data={detail:'Private preparation unavailable. Nothing sent.'};}
            else { const entry={id:`new-${state.posts.length}`,kind:body.kind,content:body.text,status:'queued',author:'Test admin',created_at:new Date().toISOString(),result:null};state.entries.push(entry);data=entry; }
          } else { state.posts.push({path,body:req.postDataJSON()}); status=400; data={detail:'Unexpected mutation in recovery test'}; }
        } else if(path.endsWith('/brands')) data={brands:[brand]};
        else if(path.endsWith('/auth/agents')) data={agents:[]};
        else if(path.endsWith('/conversations/counts')) data={all:1,unassigned:1,ad_slugs:[]};
        else if(path.endsWith('/conversations')) data={items:[conversation],total:1,page:1,page_size:100,total_pages:1};
        else if(path==='/conversations/test-chat') data=conversation;
        else if(path.endsWith('/messages')) data={items:[],total:0,page:1,total_pages:1};
        else if(path.endsWith('/tags')) data={tags:[]};
        else if(path.includes('quick-replies')) data={categories:[],replies:[]};
        else if(path.endsWith('/mira/handler')) data={state:'mira',label:'Mira handling',detail:'',assigned_to:null,needs_attention:true,checked_at:new Date().toISOString()};
        else if(path.endsWith('/mira')) data={session_id:'test-session',owner:'pilot',status:'active',summary:'',summary_at:null,last_inbound_at:new Date().toISOString(),
          can_edit:true,can_verify_payment:true,window_open:true,runtime_ready:runtimeReady,last_error:null,review_contract:{version:4,compatible:true},guidance:[],tasks:[],orders:[],actions:[],entries:state.entries};
        return route.fulfill({status,json:data});
      }
      if(url.origin===new URL(base).origin) return route.continue();
      return route.abort();
    });
    await page.goto(`${base}/inbox/carboncraft`);
    await page.getByTestId('conversation-list-scroll').getByText('Recovery Test Customer',{exact:true}).click();
    await page.getByRole('button',{name:'Work with Mira',exact:true}).click();
    const panel=page.getByRole(mobile?'dialog':'complementary',{name:'Work with Mira'});
    await panel.getByRole('textbox',{name:'Private instruction to Mira'}).waitFor();
    const context=()=>panel.getByRole('button',{name:'Context & tasks',exact:true}).click();
    return {page,panel,state,errors,context};
  }

  const d=await fixture();
  const unsent='Keep this unfinished instruction for another task.';
  await d.panel.getByRole('textbox',{name:'Private instruction to Mira'}).fill(unsent);
  await d.context();
  assert.equal(await d.panel.getByRole('button',{name:'Retry preparation',exact:true}).count(),1,'Only newest identical failed request needs attention');
  await d.panel.getByRole('button',{name:'Add information',exact:true}).click();
  const existing=d.panel.getByRole('textbox',{name:'Private instruction to Mira'});
  assert.equal(await existing.inputValue(),unsent);
  await until(()=>existing.evaluate(e=>document.activeElement===e),'unsent composer focused');
  await d.panel.getByText('Your unsent instruction is still below.',{exact:false}).waitFor();
  assert.equal(d.state.posts.length,0);
  scenarios.push('Repeated failures are grouped and adding information preserves/focuses unsent work without a mutation');
  await d.context();
  const retry=d.panel.getByRole('button',{name:'Retry preparation',exact:true});
  await retry.evaluate(el=>{el.click();el.click();});
  await d.panel.getByText('Waiting for Mira',{exact:true}).waitFor();
  assert.equal(d.state.posts.length,1,'Double click must prepare once');
  assert.equal(d.state.posts[0].body.kind,'draft');
  assert.equal(d.state.posts[0].body.text,requestText);
  assert.equal(await existing.inputValue(),unsent,'Retry must not clear another composer instruction');
  assert.equal(await d.panel.getByRole('button',{name:'Private conversation',exact:true}).getAttribute('aria-pressed'),'true');
  await d.context();
  assert.equal(await d.panel.getByRole('button',{name:'Retry preparation',exact:true}).count(),0,'Queued retry supersedes older attention cards');
  assert.deepEqual(d.errors,[]); await d.page.close();
  scenarios.push('Retry performs one preparation POST, opens private timeline, shows queued state and keeps draft-first review');

  const m=await fixture({mobile:true}); await m.context();
  await m.panel.getByRole('button',{name:'Add information',exact:true}).click();
  const task=m.panel.getByRole('textbox',{name:'Task instruction to Mira'});
  assert.equal(await task.inputValue(),requestText);
  await until(()=>task.evaluate(e=>document.activeElement===e),'mobile task focused');
  await task.evaluate(el => el.setSelectionRange(el.value.length, el.value.length));
  await task.press('Shift+Enter');await task.press('x');
  assert.equal(m.state.posts.length,0,'Shift+Enter must not submit');
  await task.press('Enter'); await m.panel.getByText('Waiting for Mira',{exact:true}).waitFor();
  assert.equal(m.state.posts.length,1);assert.ok(m.state.posts[0].body.text.endsWith('\nx'));
  assert.equal(await task.inputValue(),'');
  assert.ok(await m.page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),'Mobile must not overflow');
  assert.deepEqual(m.errors,[]);await m.page.close();
  scenarios.push('Mobile Add information opens and focuses task editor; Shift+Enter adds newline, Enter prepares privately');

  const f=await fixture({failCreate:true});await f.context();
  await f.panel.getByRole('button',{name:'Retry preparation',exact:true}).click();
  await f.panel.getByRole('alert').filter({hasText:'Private preparation unavailable.'}).waitFor();
  f.state.failCreate=false;
  await f.panel.getByRole('button',{name:'Retry preparation',exact:true}).click();
  await f.panel.getByText('Waiting for Mira',{exact:true}).waitFor();
  assert.equal(f.state.posts.length,2);assert.equal(f.state.posts[0].body.request_key,f.state.posts[1].body.request_key,'Uncertain creation retries use the same idempotency key');
  assert.deepEqual(f.errors,[]);await f.page.close();
  scenarios.push('Preparation failure is visible and retry retains idempotency key without any send/execute request');

  const offline=await fixture({runtimeReady:false});await offline.context();
  assert.equal(await offline.panel.getByRole('button',{name:'Retry preparation',exact:true}).isDisabled(),true);
  assert.equal(await offline.panel.getByRole('button',{name:'Add information',exact:true}).isEnabled(),true);
  assert.deepEqual(offline.errors,[]);await offline.page.close();
  const ready=await fixture({latestReady:true});await ready.context();
  assert.equal(await ready.panel.getByRole('button',{name:'Retry preparation',exact:true}).count(),0);
  assert.deepEqual(ready.errors,[]);await ready.page.close();
  scenarios.push('Unavailable worker disables retry while editing remains available; successful later preparation clears old attention cards');
  console.log(JSON.stringify({passed:scenarios.length,scenarios},null,2));
} finally {await browser?.close();server?.kill('SIGTERM');}
