/** Long, overlapping message pages and Mira/sidebar layout. Synthetic traffic only. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {mkdir} from 'node:fs/promises';
import {chromium} from 'playwright';
const root=fileURLToPath(new URL('../',import.meta.url)),base='http://127.0.0.1:5198';
const server=spawn(process.execPath,['node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5198','--strictPort'],{cwd:root,env:{...process.env,VITE_API_URL:base+'/api/v1/admin'},stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));let browser;
try{
 for(let i=0;i<100;i++){try{if((await fetch(base)).ok)break;}catch{}await delay(100);}
 browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 const page=await browser.newPage({viewport:{width:1512,height:982}}),errors=[],requests=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error'&&m.text().includes('same key'))errors.push(m.text());});
 let socket;await page.routeWebSocket(/.*/,ws=>{socket=ws;});
 const time=new Date().toISOString(),brand={id:'brand-test',slug:'carboncraft',name:'CarbonCraft'},actor={id:'actor-test',name:'Reviewer',role:'admin',is_active:true};
 const conv={id:'layout-chat',customer:{id:'customer-test',name:'Layout test',phone:'Synthetic',lead_status:'new_lead'},brand,channel:'whatsapp',status:'active',tags:[],created_at:time,last_customer_message_at:time};
 const messages=Array.from({length:360},(_,i)=>({id:'layout-'+i,conversation_id:conv.id,direction:i%3?'outbound':'inbound',sender_type:i%3?'agent':'customer',message_type:'text',content:`Message ${i}\n`+('A varied length message for testing the customer inbox. '.repeat(i%7+1)),created_at:new Date(Date.now()-(360-i)*60000).toISOString()})).reverse();
 await page.route('**/*',async route=>{
  const req=route.request(),u=new URL(req.url());
  if(!u.pathname.startsWith('/api/v1/admin/'))return u.origin===base?route.continue():route.abort();
  const p=u.pathname.slice('/api/v1/admin'.length);let data={};
  if(p.endsWith('/auth/refresh'))data={agent:actor};else if(p==='/brands')data={brands:[brand]};else if(p==='/auth/agents')data={agents:[actor]};
  else if(p==='/conversations/counts')data={all:1,unassigned:1,ad_slugs:[]};else if(p==='/conversations')data={items:[conv],total:1,page:1,total_pages:1};else if(p==='/conversations/layout-chat')data=conv;
  else if(p.endsWith('/messages')){const n=Number(u.searchParams.get('page')),size=Number(u.searchParams.get('page_size'));requests.push({n,size});const items=messages.slice((n-1)*size,n*size);if(n===2)items.unshift(messages[199]);data={items,total:360,page:n,page_size:size,total_pages:Math.ceil(360/size)};}
  else if(p.endsWith('/mira/handler'))data={state:'human',label:'Human handling',detail:'Reviewer is assigned. Mira is paused.',assigned_to:'Reviewer',needs_attention:true,checked_at:time};
  else if(p.endsWith('/mira'))data={session_id:'s',owner:'human',status:'paused',summary:'Synthetic long conversation.',can_edit:true,window_open:true,runtime_ready:true,guidance:[],tasks:[],orders:[],entries:[],actions:[]};
  else if(p.endsWith('/tags'))data={tags:[]};else if(p.includes('quick-replies'))data={categories:[],replies:[]};
  return route.fulfill({json:data});
 });
 const button=name=>page.getByRole('button',{name,exact:true});
 const thread=page.getByTestId('message-thread');
 await page.goto(base+'/inbox/carboncraft?conversation=layout-chat');await thread.locator('[data-message-id]').first().waitFor({state:'attached'});
 const check=async expected=>{
  const metrics=await thread.evaluate(el=>{const rows=[...el.querySelectorAll('[data-message-id]')],rects=rows.map(r=>r.getBoundingClientRect());return {count:rows.length,unique:new Set(rows.map(r=>r.dataset.messageId)).size,overlap:rects.some((r,i)=>i>0&&r.top<rects[i-1].bottom-1),blank:rects.some(r=>r.height<20),width:el.clientWidth};});
  assert.equal(metrics.count,expected);assert.equal(metrics.unique,expected);assert.equal(metrics.overlap,false);assert.equal(metrics.blank,false);return metrics;
 };
 await check(200);await thread.evaluate(el=>{el.scrollTop=0;});await button('Load older messages').click();await page.locator('[data-message-id="layout-0"]').waitFor();await check(360);
 assert.deepEqual(requests.slice(0,2),[{n:1,size:200},{n:2,size:200}]);
 // A delayed replay of a message already on page two must not prepend a duplicate.
 for(let i=0;!socket&&i<60;i++)await delay(100);
 assert(socket);socket.send(JSON.stringify({type:'new_message',data:{...messages[250],brand_slug:'carboncraft',customer_name:'Layout test'}}));await delay(250);await check(360);
 await thread.evaluate(el=>{el.scrollTop=2500;});const before=await thread.evaluate(el=>el.scrollTop);
 for(let i=0;i<4;i++){await button('Work with Mira').click();await page.getByRole('heading',{name:'Work with Mira',exact:true}).waitFor();await button('Close Mira panel').click();await check(360);}
 assert(Math.abs(await thread.evaluate(el=>el.scrollTop)-before)<3,'Opening Mira should preserve the thread position');
 const width=(await check(360)).width;await button('Minimise inbox filters').click();await button('Expand inbox filters').waitFor();assert((await check(360)).width>width+150);
 await page.reload();await button('Expand inbox filters').waitFor();await thread.locator('[data-message-id]').first().waitFor({state:'attached'});await check(200);
 await button('Expand inbox filters').click();await button('Minimise inbox filters').waitFor();await check(200);
 const folder=process.env.MIRA_TEST_ARTIFACT_DIR;if(folder){await mkdir(folder,{recursive:true});await button('Minimise inbox filters').click();await page.screenshot({path:folder+'/inbox-expanded.png'});}
 await page.setViewportSize({width:1024,height:900});await button('Work with Mira').click();await page.getByRole('complementary',{name:'Work with Mira'}).waitFor();assert.equal(await page.locator('[inert]').count(),0);await button('Close Mira panel').click();await check(200);
 await page.setViewportSize({width:390,height:844});await thread.locator('[data-message-id]').first().waitFor({state:'attached'});await check(200);await button('Work with Mira').click();await button('Close Mira panel').click();await check(200);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));assert.deepEqual(errors,[]);
 console.log(JSON.stringify({checks:13,long_thread:360,duplicate_page_and_websocket:true,modal_cycles:4,sidebar_persistence:true,desktop:true,mobile:true,errors}));
}finally{await browser?.close();server.kill();}
