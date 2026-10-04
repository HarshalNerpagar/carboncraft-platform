/** Real-browser inbox regressions. All API requests/WebSockets are synthetic.
 * Run: npm run test:inbox-scroll (after npx playwright install chromium).
 * Set INBOX_TEST_URL to exercise an existing local production preview instead.
 */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('../', import.meta.url));
const base = process.env.INBOX_TEST_URL || 'http://127.0.0.1:5197';
assert(['127.0.0.1', 'localhost'].includes(new URL(base).hostname), 'Tests require a local preview');
const server = process.env.INBOX_TEST_URL ? null : spawn(process.execPath,
  ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5197', '--strictPort'],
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
    const agents = [
      {id:'owner-a',name:'Original Agent',email:'a@example.test',role:'agent'},
      {id:'owner-b',name:'Receiving Agent',email:'b@example.test',role:'agent'},
    ];
    const rows = Array.from({length:200},(_,i)=>({
      id:`chat-${i}`, customer:{id:`person-${i}`,name:`Test Customer ${String(i).padStart(3,'0')}`,
        phone:'+918149804558',lead_status:'new_lead',lead_score:0},
      assigned_to_id:'owner-a',assigned_to_name:'Original Agent',brand,channel:'whatsapp',status:'active',last_message:'Fixture message',tags:[],needs_attention:true,
      created_at:new Date().toISOString(),last_customer_message_at:new Date().toISOString(),
    }));
    const state = {transfers:[],failTransfer:false,transferDelay:0,failDetails:new Set(),failList:false,listRequests:0,detailRequests:0,sockets:[]};
    await page.routeWebSocket(/.*/, socket => state.sockets.push(socket));
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.pathname.includes('/api/') || url.pathname.includes('/admin/')) {
        const path = url.pathname.split('/admin').pop();
        let data = {};
        let status = 200;
        if (path.endsWith('/auth/refresh')) data = {agent:{id:'test-agent',name:'Tester',role:'admin',is_active:true}};
        else if (path.endsWith('/brands')) data = {brands:[brand]};
        else if (path.endsWith('/auth/agents')) data = {agents};
        else if (path.endsWith('/transfer')) {
          const body = route.request().postDataJSON();
          state.transfers.push({path,body});
          await delay(state.transferDelay);
          status = state.failTransfer ? 503 : 200;
          if (state.failTransfer) data = {detail:'Transfer temporarily unavailable'};
          else {
            const row = rows.find(r => path === '/conversations/'+r.id+'/transfer');
            row.assigned_to_id = body.to_agent_id;
            row.assigned_to_name = agents.find(a=>a.id===body.to_agent_id).name;
            data = {conversation_id:row.id,assigned_to_id:row.assigned_to_id,assigned_to_name:row.assigned_to_name};
          }
        }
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
  await d.click(0);
  await delay(1000);
  const openTransfer = async () => {
    await d.page.locator('button').filter({has:d.page.locator('svg.lucide-ellipsis-vertical')}).click();
    await d.page.getByText('Transfer to Agent',{exact:true}).click();
    await d.page.getByRole('button',{name:/Receiving Agent/}).click();
  };
  await openTransfer();
  await d.page.getByPlaceholder('Add context for the receiving agent...').fill('Please follow up');
  d.state.failTransfer = true;
  d.state.transferDelay = 500;
  await d.page.getByRole('button',{name:'Transfer',exact:true}).click();
  await d.page.getByRole('button',{name:'Transferring...'}).waitFor();
  assert.equal(await d.page.getByRole('button',{name:'Cancel',exact:true}).isDisabled(),true);
  await until(()=>d.state.transfers.length===1,'real transfer request');
  await until(async()=>await d.page.getByText('Transfer temporarily unavailable').count()>0,'error shown');
  assert.equal(await d.page.getByText('Transfer Successful',{exact:true}).count(),0);
  d.state.failTransfer = false;
  await d.page.getByRole('button',{name:'Transfer',exact:true}).click();
  await d.page.getByText('Transfer Successful',{exact:true}).waitFor();
  assert.equal(d.state.transfers.length,2);
  assert.deepEqual(d.state.transfers[1],{path:'/conversations/chat-0/transfer',body:{to_agent_id:'owner-b',note:'Please follow up'}});
  await delay(1800);
  await d.page.reload();
  await d.list.getByText('Test Customer 000',{exact:true}).waitFor();
  await d.click(0);
  await delay(1000);
  await d.page.locator('button').filter({has:d.page.locator('svg.lucide-ellipsis-vertical')}).click();
  await d.page.getByText('Transfer to Agent',{exact:true}).click();
  // The newly persisted owner is excluded, so only the previous owner is offered.
  await d.page.getByRole('button',{name:/Original Agent/}).waitFor();
  assert.equal(await d.page.getByRole('button',{name:/Receiving Agent/}).count(),0);
  assert.deepEqual(d.errors,[]);
  console.log('PASS: transfer request, pending lock, failure/retry, payload, refreshed ownership and reload');
} finally {
  await browser?.close();
  server?.kill();
}
