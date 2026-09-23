/** Clipboard paste regression checks. All API/WebSocket traffic is synthetic. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';
const root=fileURLToPath(new URL('../',import.meta.url));
const base='http://127.0.0.1:5198';
const server=spawn(process.execPath,['node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5198','--strictPort'],{cwd:root,env:{...process.env,VITE_API_URL:`${base}/api/v1/admin`},stdio:'ignore'});
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(check,label){for(let i=0;i<150;i++){if(await check())return;await delay(100)}throw Error(label)}
let browser;
try{
 await until(async()=>{try{return(await fetch(base)).ok}catch{return false}},'server');
 browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 const context=await browser.newContext({permissions:['clipboard-read','clipboard-write'],viewport:{width:1440,height:1000}});
 const page=await context.newPage();
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(()=>{
  window.previewUrls=[];window.revokedUrls=[];
  const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
  URL.createObjectURL=blob=>{const url=create(blob);window.previewUrls.push(url);return url};
  URL.revokeObjectURL=url=>{window.revokedUrls.push(url);revoke(url)};
 });
 let uploads=[],fail=false,slow=false;
 const brand={id:'brand',slug:'carboncraft',name:'CarbonCraft'};
 const rows=['one','two'].map(id=>({id,brand,channel:'whatsapp',status:'active',tags:[],created_at:new Date().toISOString(),last_customer_message_at:new Date().toISOString(),customer:{id,name:`Customer ${id}`,phone:'+919876543210'}}));
 await page.routeWebSocket(/.*/,()=>{});
 await page.route('**/*',async route=>{
  const url=new URL(route.request().url());
  if(url.pathname.includes('/admin/')){
   const path=url.pathname.split('/admin').pop();let data={},status=200;
   if(path==='/auth/refresh')data={agent:{id:'tester',name:'Tester',role:'admin',is_active:true}};
   else if(path==='/brands')data={brands:[brand]};
   else if(path==='/auth/agents')data={agents:[]};
   else if(path==='/conversations/counts')data={all:2,unassigned:2,ad_slugs:[]};
   else if(path==='/conversations')data={items:rows,total:2,page:1,total_pages:1};
   else if(['/conversations/one','/conversations/two'].includes(path))data=rows.find(r=>path.endsWith(r.id));
   else if(path.endsWith('/messages'))data={items:[],total:0,page:1,total_pages:1};
   else if(path.endsWith('/upload')){
    uploads.push({path,body:route.request().postData()});if(slow)await delay(800);
    if(fail){status=500;data={detail:'Synthetic upload failure'}}else data={id:'sent-image'};
   }else if(path==='/tags')data={tags:[]};
   else if(path.includes('quick-replies'))data={categories:[]};
   return route.fulfill({status,json:data});
  }
  if(url.origin===base)return route.continue();
  return route.abort();
 });
 await page.goto(`${base}/inbox/carboncraft`);
 const list=page.getByTestId('conversation-list-scroll');
 await list.getByText('Customer one',{exact:true}).click();
 const composer=page.locator('textarea').first();
 await composer.fill('Existing caption');
 await page.evaluate(async()=>{
  const canvas=document.createElement('canvas');canvas.width=320;canvas.height=160;
  const ctx=canvas.getContext('2d');ctx.fillStyle='#2583b5';ctx.fillRect(0,0,320,160);
  const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
  await navigator.clipboard.write([new ClipboardItem({'image/png':blob})]);
 });
 const paste=async()=>{await composer.focus();await page.keyboard.press('Control+V');await page.getByRole('dialog').waitFor()};
 await paste();
 const dialog=page.getByRole('dialog');
 await until(()=>dialog.getByRole('img').evaluate(el=>el.complete&&el.naturalWidth===320),'real clipboard image preview');
 assert.equal(uploads.length,0,'paste never uploads');
 assert.equal(await page.getByLabel('Caption (optional)').inputValue(),'Existing caption');
 await page.keyboard.press('Escape');await dialog.waitFor({state:'hidden'});
 assert.equal(await composer.inputValue(),'Existing caption');
 assert.equal(uploads.length,0,'cancel never sends');
 await paste();fail=true;
 await page.getByLabel('Caption (optional)').fill('Caption retry');
 await page.getByRole('button',{name:'Send image',exact:true}).click();
 await page.getByRole('alert').filter({hasText:'Synthetic upload failure'}).waitFor();
 assert.equal(await page.getByLabel('Caption (optional)').inputValue(),'Caption retry');
 assert.equal(uploads.length,1);
 fail=false;slow=true;
 await page.getByRole('button',{name:'Send image',exact:true}).dblclick();
 await dialog.waitFor({state:'hidden'});
 assert.equal(uploads.length,2,'only one retry even with a double click');
 assert.equal(uploads[1].path,'/conversations/one/upload');
 assert.match(uploads[1].body,/Content-Type: image\/png/i);
 assert.match(uploads[1].body,/Caption retry/);
 assert.equal(await composer.inputValue(),'');
 await page.evaluate(()=>navigator.clipboard.writeText('Normal pasted text'));
 await composer.focus();await page.keyboard.press('Control+V');
 assert.equal(await composer.inputValue(),'Normal pasted text','native text paste remains intact');
 // Synthetic unsupported and oversize items exercise validation without network requests.
 for(const [type,size,expected] of [['image/gif',20,'PNG or JPEG'],['image/png',6*1024*1024,'smaller than 5 MB']]){
  await composer.evaluate((el,{type,size})=>{const data=new DataTransfer();data.items.add(new File([new Uint8Array(size)],'test',{type}));el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}))},{type,size});
  await page.getByRole('alert').filter({hasText:expected}).waitFor();
 }
 assert.equal(uploads.length,2);
 const urls=await page.evaluate(()=>({created:window.previewUrls,revoked:window.revokedUrls}));
 assert.ok(urls.created.length>=2&&urls.created.every(url=>urls.revoked.includes(url)),'all preview object URLs released');
 assert.deepEqual(errors,[]);
 console.log('PASS: native clipboard screenshot paste, local preview, cancel/Escape, caption, failure/retry, duplicate-send protection, native text paste, type/size validation, object-URL cleanup. No customer messages sent.');
}finally{await browser?.close();server.kill()}
