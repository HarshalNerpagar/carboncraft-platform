/** Real-browser inbox regressions. All API requests/WebSockets are synthetic.
 * Run: npm run test:inbox-scroll (after npx playwright install chromium).
 * Set INBOX_TEST_URL to exercise an existing local production preview instead.
 */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('../', import.meta.url));
const base = process.env.INBOX_TEST_URL || 'http://127.0.0.1:5192';
assert(['127.0.0.1', 'localhost'].includes(new URL(base).hostname), 'Tests require a local preview');
const server = process.env.INBOX_TEST_URL ? null : spawn(process.execPath,
  ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5192', '--strictPort'],
  { cwd: root, env: { ...process.env, VITE_API_URL: `${base}/api/v1/admin` }, stdio: 'ignore' });
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(check, label, timeout = 15000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) { if (await check()) return; await delay(50); }
  throw new Error(`Timed out: ${label}`);
}
let browser;
try {
  await until(async () => { try { return (await fetch(base)).ok; } catch { return false; } }, 'preview startup');
  browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  const scenarios = [];
  async function fixture(mobile = false) {
    const page = await browser.newPage({ viewport: mobile ? {width:390,height:844} : {width:1440,height:1000} });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const brand = {id:'test-brand',slug:'carboncraft',name:'CarbonCraft',color:'#222'};
    const rows = Array.from({length:200},(_,i)=>({
      id:`chat-${i}`, customer:{id:`person-${i}`,name:`Test Customer ${String(i).padStart(3,'0')}`,
        phone:'+918149804558',lead_status:'new_lead',lead_score:0},
      brand,channel:'whatsapp',status:'active',last_message:'Fixture message',tags:[],needs_attention:true,
      created_at:new Date().toISOString(),last_customer_message_at:new Date().toISOString(),
    }));
    const state = {failDetails:new Set(),failList:false,listRequests:0,detailRequests:0,sockets:[]};
    await page.routeWebSocket(/.*/, socket => state.sockets.push(socket));
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.pathname.includes('/api/') || url.pathname.includes('/admin/')) {
        const path = url.pathname.split('/admin').pop();
        let data = {};
        let status = 200;
        if (path.endsWith('/auth/refresh')) data = {agent:{id:'test-agent',name:'Tester',role:'admin',is_active:true}};
        else if (path.endsWith('/brands')) data = {brands:[brand]};
        else if (path.endsWith('/auth/agents')) data = {agents:[]};
        else if (path.endsWith('/conversations/counts')) data = {all:200,unassigned:200,ad_slugs:[]};
        else if (path.endsWith('/conversations')) {
          const n = Number(url.searchParams.get('page') || 1);
          if (url.searchParams.get('status') === 'closed') data = {items:[],total:0,page:1,total_pages:1};
          else {
            state.listRequests++;
            await delay(100);
            status = state.failList ? 503 : 200;
            const filtered = url.searchParams.has('search') ? rows.filter(r=>r.customer.name.includes(url.searchParams.get('search'))) : rows;
            data = {items:filtered.slice((n-1)*100,n*100),total:filtered.length,page:n,page_size:100,total_pages:Math.ceil(filtered.length/100)};
          }
        } else if (/\/conversations\/chat-\d+$/.test(path)) {
          state.detailRequests++;
          const id = path.split('/').pop();
          await delay(800); // A genuinely pending, independently fetched chat.
          status = state.failDetails.has(id) ? 503 : 200;
          data = rows.find(r=>r.id===id) || {};
        } else if (path.endsWith('/messages')) data = {items:[],total:0,page:1,total_pages:1};
        else if (path.endsWith('/tags')) data = {tags:[]};
        else if (path.includes('quick-replies')) data = {categories:[],replies:[]};
        return route.fulfill({status,json:data});
      }
      if (url.origin === new URL(base).origin) return route.continue();
      return route.abort(); // Never contact production, external assets, or real customers.
    });
    await page.goto(`${base}/inbox/carboncraft`);
    const list = page.getByTestId('conversation-list-scroll');
    await list.getByText('Test Customer 000',{exact:true}).waitFor();
    await delay(1000);
    const scrollTo = async top => {
      await list.evaluate((el,top)=>{el.scrollTop=top},top);
      await delay(100);
    };
    const top = () => list.evaluate(el=>el.scrollTop);
    const click = n => list.getByText(`Test Customer ${String(n).padStart(3,'0')}`,{exact:true}).click();
    const refresh = async () => {
      await until(()=>state.sockets.length>0,'mock socket connection');
      state.sockets.at(-1).send(JSON.stringify({type:'conversation_list_update',data:{conversation_id:'chat-0'}}));
    };
    const stays = async (expected,label) => assert.ok(Math.abs(await top()-expected)<=1, `${label}: expected ${expected}, got ${await top()}`);
    return {page,list,state,errors,scrollTo,top,click,refresh,stays};
  }

  const d = await fixture();
  await d.scrollTo(2500);
  await d.list.evaluate(el=>{window.__originalInboxViewport=el});
  const height = await d.list.evaluate(el=>el.scrollHeight);
  for (const n of [35,36,35]) { // slow uncached chats followed by an already-cached chat
    await d.click(n);
    await delay(100);
    await d.stays(2500,`chat ${n} pending`);
    assert.equal(await d.list.evaluate(el=>el.scrollHeight),height);
    assert.ok(await d.list.evaluate(el=>el===window.__originalInboxViewport));
    await delay(900);
    await d.stays(2500,`chat ${n} loaded`);
  }
  scenarios.push('uncached and cached chat selection preserves viewport and scroll height');

  d.state.failDetails.add('chat-38');
  await d.click(38);
  await d.page.getByText('Could not refresh this conversation.').waitFor();
  await d.stays(2500,'chat detail failure');
  d.state.failDetails.clear();
  await d.page.getByRole('button',{name:'Retry chat',exact:true}).click();
  await until(async()=>await d.page.getByRole('button',{name:'Retry chat',exact:true}).count()===0,'chat retry');
  await d.stays(2500,'chat retry success');
  scenarios.push('chat failure and retry stay inside the chat panel');

  let requests = d.state.listRequests;
  await d.refresh();
  await until(()=>d.state.listRequests>requests,'background list refresh');
  await delay(300);
  await d.stays(2500,'background refresh');
  d.state.failList = true;
  await d.refresh();
  await d.page.getByRole('button',{name:'Retry list',exact:true}).waitFor();
  await d.stays(2500,'background list failure');
  d.state.failList = false;
  await d.page.getByRole('button',{name:'Retry list',exact:true}).click();
  await until(async()=>await d.page.getByRole('button',{name:'Retry list',exact:true}).count()===0,'list retry');
  await d.stays(2500,'list retry success');
  scenarios.push('WebSocket refresh, refresh failure and recovery preserve the loaded list');

  await d.scrollTo(100000);
  await d.page.getByRole('button',{name:/Load More/}).click();
  await until(async()=>await d.list.evaluate(el=>el.scrollHeight)>15000,'second list page');
  await d.scrollTo(10150);
  await d.click(136);
  await delay(100);
  await d.stays(10150,'second page chat pending');
  await delay(900);
  await d.stays(10150,'second page chat loaded');
  scenarios.push('opening a chat in a later page preserves pagination and position');

  await d.page.getByPlaceholder('Search by name, phone, or message...').fill('Customer 199');
  await d.list.getByText('Test Customer 199',{exact:true}).waitFor();
  assert.equal(await d.list.locator('h4').count(),1);
  scenarios.push('changing the search still loads the new list scope');
  assert.deepEqual(d.errors,[]);
  await d.page.close();

  const m = await fixture(true);
  await m.scrollTo(2500);
  await m.click(35);
  await m.page.getByRole('button',{name:'Go back',exact:true}).click();
  await m.list.waitFor();
  await delay(150);
  await m.stays(2500,'mobile return during detail request');
  await delay(900);
  await m.stays(2500,'mobile detail completion after returning');
  await m.click(36);
  await delay(900);
  await m.page.getByRole('button',{name:'Go back',exact:true}).click();
  await m.list.waitFor();
  await delay(150);
  await m.stays(2500,'mobile return after detail loaded');
  scenarios.push('mobile back navigation preserves position before and after chat loading');
  assert.deepEqual(m.errors,[]);
  await m.page.close();
  console.log(JSON.stringify({passed:scenarios.length,scenarios},null,2));
} finally {
  await browser?.close();
  server?.kill('SIGTERM');
}
