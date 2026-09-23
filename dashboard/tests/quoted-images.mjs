/** Real browser caching: use a local HTTP fixture, because page.route disables HTTP cache. */
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';
const root = fileURLToPath(new URL('../', import.meta.url));
const base = 'http://127.0.0.1:5196';
const api = 'http://127.0.0.1:5197';
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(check, label) {
  for (let i=0;i<150;i++) {if(await check()) return; await sleep(100)}
  throw Error(`Timed out: ${label}`);
}
const brand = {id:'brand',slug:'carboncraft',name:'CarbonCraft'};
const now = new Date().toISOString();
const conversations = ['chat','other'].map(id=>({id,brand,channel:'whatsapp',status:'active',
  customer:{id,name:id==='chat'?'Image Customer':'Other Customer',phone:'+919876543210'},
  tags:[],created_at:now,last_customer_message_at:now}));
const photo = {id:'photo',conversation_id:'chat',content:'[Image]',direction:'inbound',message_type:'image',media_url:'local:fixture.png',created_at:now};
const quote = id => ({id,content:'[Image]',direction:'inbound',message_type:'image',has_media:true});
const reply = (id,source) => ({id,conversation_id:'chat',content:`Reply ${id}`,direction:'inbound',message_type:'text',created_at:now,reply_to_message_id:source,reply_to_message:quote(source)});
const rows = [photo,reply('one','photo'),reply('two','photo'),reply('old','ancient'),reply('missing','missing-image')];
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=','base64');
let hits=new Map(), contexts=0, slowContext=false;
const fixture=createServer(async(req,res)=>{
  res.setHeader('Access-Control-Allow-Origin',base);
  res.setHeader('Access-Control-Allow-Credentials','true');
  res.setHeader('Access-Control-Allow-Headers','Content-Type');
  res.setHeader('Access-Control-Allow-Methods','GET,POST,OPTIONS');
  if(req.method==='OPTIONS'){res.writeHead(204);res.end();return}
  const url=new URL(req.url,api), path=url.pathname.split('/admin').pop();
  let data={};
  if(path.startsWith('/conversations/media/')){
    const key=url.pathname+url.search;
    hits.set(key,(hits.get(key)||0)+1);
    if(path.endsWith('missing-image')){res.writeHead(404);res.end();return}
    res.setHeader('Cache-Control','private, max-age=300');
    res.setHeader('Content-Type','image/png');
    res.end(png);return;
  }
  if(path==='/auth/refresh')data={agent:{id:'tester',name:'Tester',role:'admin',is_active:true}};
  else if(path==='/brands')data={brands:[brand]};
  else if(path==='/auth/agents')data={agents:[]};
  else if(path==='/conversations/counts')data={all:2,unassigned:2,ad_slugs:[]};
  else if(path==='/conversations')data={items:conversations,total:2,page:1,total_pages:1};
  else if(path==='/conversations/chat')data=conversations[0];
  else if(path==='/conversations/other')data=conversations[1];
  else if(path==='/conversations/chat/messages'){
    if(url.searchParams.has('around')){
      contexts++;
      assert.equal(url.searchParams.get('page_size'),'50');
      if(slowContext)await sleep(900);
      data={items:[{...photo,id:url.searchParams.get('around'),content:'Earlier original'}],page:10,total_pages:10,total:500};
    }else data={items:[...rows].reverse(),page:1,total_pages:10,total:500};
  }else if(path.endsWith('/messages'))data={items:[],page:1,total_pages:1,total:0};
  else if(path==='/tags')data={tags:[]};
  else if(path.includes('quick-replies'))data={categories:[],replies:[]};
  res.setHeader('Content-Type','application/json');res.end(JSON.stringify(data));
});
await new Promise(resolve=>fixture.listen(5197,'127.0.0.1',resolve));
const server=spawn(process.execPath,['node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5196','--strictPort'],{
  cwd:root,env:{...process.env,VITE_API_URL:`${api}/api/v1/admin`},stdio:'ignore'});
let browser;
try{
  await until(async()=>{try{return(await fetch(base)).ok}catch{return false}},'Vite');
  browser=await chromium.launch({headless:true,args:['--no-sandbox','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost']});
  for(const mobile of [false,true]){
    hits=new Map();contexts=0;
    const page=await browser.newPage({viewport:mobile?{width:390,height:844}:{width:1440,height:1100}});
    const errors=[],sockets=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.routeWebSocket(/.*/,ws=>sockets.push(ws));
    await page.goto(`${base}/inbox/carboncraft`);
    await page.getByTestId('conversation-list-scroll').getByText('Image Customer',{exact:true}).click();
    const bubble=id=>page.locator(`[data-message-id="${id}"]`);
    await bubble('one').getByRole('img',{name:'Image preview'}).waitFor();
    for(const id of ['photo','one','two']){
      const img=bubble(id).getByRole('img',{name:'Image preview'});
      await img.scrollIntoViewIfNeeded();
      await until(()=>img.evaluate(el=>el.complete&&el.naturalWidth>0),'preview loaded');
    }
    assert.equal(hits.get('/api/v1/admin/conversations/media/photo?variant=preview'),1,'one preview transfer for original and repeated quotes');
    assert.equal(hits.get('/api/v1/admin/conversations/media/photo'),undefined,'full image not fetched until opened');
    await bubble('one').getByRole('button',{name:'Open image',exact:true}).click();
    await page.getByRole('dialog').waitFor();
    await until(()=>page.getByRole('dialog').getByRole('img').evaluate(el=>el.complete&&el.naturalWidth>0),'full image');
    await page.keyboard.press('Escape');
    await bubble('two').getByRole('button',{name:'Open image',exact:true}).click();
    await page.getByRole('dialog').waitFor();
    if(mobile) await page.goBack();
    else await page.getByRole('button',{name:'Close image'}).click();
    await page.getByRole('dialog').waitFor({state:'hidden'});
    assert.equal(hits.get('/api/v1/admin/conversations/media/photo'),1,'full image reused');
    await bubble('two').getByRole('button',{name:'View original message',exact:true}).click();
    assert.match(await bubble('photo').getAttribute('class'),/ring-2/);
    assert.equal(contexts,0,'loaded originals do not fetch history');
    await bubble('old').getByRole('button',{name:'View original message',exact:true}).click();
    await bubble('ancient').waitFor();
    assert.equal(contexts,1);
    await page.getByRole('button',{name:'Back to latest messages'}).click();
    await bubble('old').getByRole('button',{name:'View original message',exact:true}).click();
    await bubble('ancient').waitFor();
    assert.equal(contexts,1,'history context reused');
    await page.getByRole('button',{name:'Back to latest messages'}).click();
    await bubble('missing').getByRole('button',{name:'Open image'}).scrollIntoViewIfNeeded();
    await bubble('missing').getByText('Image unavailable').waitFor();
    await until(()=>sockets.length>0,'socket');
    sockets.at(-1).send(JSON.stringify({type:'new_message',data:{...reply('live','photo'),message_id:'live'}}));
    await bubble('live').getByRole('button',{name:'View original message'}).waitFor();
    await bubble('live').getByRole('img',{name:'Image preview'}).scrollIntoViewIfNeeded();
    await sleep(150);
    assert.equal(hits.get('/api/v1/admin/conversations/media/photo?variant=preview'),1,'live reply reuses same preview');
    await page.screenshot({path:`/tmp/quoted-images-${mobile?'mobile':'desktop'}.png`,fullPage:true});
    assert.deepEqual(errors,[]);
    if(!mobile){
      slowContext=true;
      await bubble('missing').getByRole('button',{name:'View original message'}).click();
      await page.getByTestId('conversation-list-scroll').getByText('Other Customer',{exact:true}).click();
      await page.getByText('No messages yet',{exact:true}).last().waitFor();
      await sleep(1100);
      assert.equal(await page.getByText('Earlier original',{exact:true}).count(),0,'old request cannot replace another chat');
      slowContext=false;
    }
    await page.close();
  }
  console.log('PASS: desktop/mobile quoted previews, one cached preview/original transfer, image viewer and Escape, loaded/older original navigation, cached context, missing media, live replies, chat-switch cancellation. Local synthetic HTTP only.');
}finally{
  await browser?.close();server.kill();await new Promise(resolve=>fixture.close(resolve));
}
