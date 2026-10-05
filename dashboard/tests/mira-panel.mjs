/** Private Mira browser checks: all API, WebSocket and provider traffic mocked. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { mkdir, readFile } from 'node:fs/promises';
import { chromium } from 'playwright';
const root=fileURLToPath(new URL('../',import.meta.url)), base=process.env.MIRA_TEST_BASE || 'http://127.0.0.1:5197';
const server=process.env.MIRA_TEST_BASE ? null : spawn(process.execPath,['node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5197','--strictPort'],{cwd:root,env:{...process.env,VITE_API_URL:base+'/api/v1/admin'},stdio:'ignore'});
const delay=ms=>new Promise(r=>setTimeout(r,ms));let browser;
try{
 for(let i=0;i<100;i++){try{if((await fetch(base)).ok)break;}catch{}await delay(100);}
 browser=await chromium.launch({headless:true,args:['--no-sandbox','--remote-debugging-port=9223']});
 const page=await browser.newPage({viewport:{width:1512,height:982}}),errors=[],writes=[];
 page.on('pageerror',e=>errors.push(e.message));await page.routeWebSocket(/.*/,()=>{});
 let failVideo=false, failPdf=false;
 const time=new Date().toISOString(), brand={id:'brand-test',slug:'carboncraft',name:'CarbonCraft'},actor={id:'actor-test',name:'Sayali',role:'admin',is_active:true};
 const conv={id:'chat-test',customer:{id:'customer-test',name:'Demo customer',phone:'Synthetic customer',lead_status:'new_lead',lead_score:0},brand,channel:'whatsapp',status:'active',tags:[],created_at:time,last_customer_message_at:time,assigned_to_id:null};
 const state={session_id:'session-test',owner:'pilot',status:'active',summary:'Customer has ordered a metal card and wants our team to handle the transfer. Their advance is verified. Pickup address still needs phone confirmation.',summary_at:time,last_inbound_at:time,can_edit:true,can_verify_payment:true,can_cancel_followups:true,followups:[{id:'followup-test',status:'scheduled',purpose:'silent_welcome',one_time:true,due_at:time,reason:'Offer a useful next step after the introduction.'}],window_open:true,runtime_ready:true,last_error:null,guidance:[],tasks:[{id:'task-test',title:'Verify pickup address',summary:'Customer chose doorstep pickup. Call to verify the saved address before booking.',status:'open',outcome:''}],orders:[{order_number:'DEMO-001',status:'confirmed',paid_inr:'1400',balance_inr:'2499',payment_needs_review:false,pickup_status:'verify_address'}],entries:[],actions:[{id:'run-test',status:'sent',error:null,created_at:time,reply:'Your order is confirmed. Our team will call to verify your pickup address.'}]};
 await page.route('**/*',async route=>{
  const req=route.request(),u=new URL(req.url());
  if(u.hostname==='pdf.invalid.test')return route.fulfill({status:failPdf?404:200,contentType:'application/pdf',body:''});
  if(u.hostname==='media.invalid.test'){if(failVideo)return route.fulfill({status:404});return route.fulfill({contentType:'video/mp4',body:await readFile(fileURLToPath(new URL('../../new-website/public/videos/self-transfer-v1.mp4',import.meta.url)))});}
  if(u.pathname.startsWith('/api/v1/admin/') || u.pathname.startsWith('/admin/')){
   const p=u.pathname.replace(/^\/(api\/v1\/)?admin/, '');let data={};
   if(req.method()==='POST'&&!p.endsWith('/auth/refresh'))writes.push({path:p,body:req.postDataJSON()});
   if(p==='/auth/refresh')data={agent:actor};else if(p==='/auth/agents')data={agents:[actor]};else if(p==='/brands')data={brands:[brand]};
   else if(p==='/conversations/counts')data={all:1,unassigned:1,ad_slugs:[]};else if(p==='/conversations')data={items:[conv],total:1,page:1,total_pages:1};else if(p==='/conversations/chat-test')data=conv;
   else if(p==='/customer-pilot/followups/followup-test/cancel'){state.followups[0].status='cancelled';state.followups[0].terminal_reason='staff_cancelled';data={status:'cancelled'};}
   else if(p==='/conversations/chat-test/mira'){
    assert.equal(req.headers()['x-mira-review-version'],'4');
    for(const entry of state.entries)if(entry.result?.action_preview){entry.result.review_token ||= 'synthetic-review-'+entry.id;if(entry.id!=='auto-receipt-test'&&entry.result.receipt_evidence===undefined)entry.result.receipt_evidence={status:'not_found'};}
    data={...state,review_contract:state.review_contract || {version:4,compatible:true}};
   }
   else if(p==='/conversations/chat-test/mira/handler')data={state:state.owner==='pilot'?'mira':'paused',label:state.owner==='pilot'?'Mira handling':'Mira paused',detail:'Current owner from the server',assigned_to:null,needs_attention:true,checked_at:time};
   else if(p.endsWith('/engineering')){const entry=state.entries.find(e=>p.includes('/'+e.id+'/'));entry.status=req.postDataJSON().action==='release'?'eng_release':'eng_cancelled';data={status:entry.status};}
   else if(p.endsWith('/read-receipt')){const entry=state.entries.find(e=>p.includes('/'+e.id+'/'));entry.result.receipt_evidence={status:'matched',source_message_id:'receipt-image',reference:'619512345678',observed_amount_paise:199999,payment_state:'success'};entry.result.review_token='read-receipt-token';data={status:'queued'};}
   else if(p.endsWith('/preview')||p.endsWith('/receipt-image'))return route.fulfill({contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aG1cAAAAASUVORK5CYII=','base64')});
   else if(p.endsWith('/review')){assert.equal(req.postDataJSON().context_token.length,64);state.entries.find(e=>p.includes('/'+e.id+'/')).status='ready';data={status:'ready'};}
   else if(p.endsWith('/mira/entries')){
    const body=req.postDataJSON();
    if(body.kind==='draft')state.entries.unshift({id:'draft-'+state.entries.length,kind:'draft',content:body.text,status:'ready',author:actor.name,created_at:new Date().toISOString(),result:{answer:'The advance is verified. The next step is a call to confirm the pickup address. The courier has not been booked yet.',draft:'Your advance is received 🙏\n\nOur team will call to confirm your pickup address before arranging collection.',next_actions:['Call the customer to verify their pickup address.']}});
    else state.guidance.push({id:'note-test',guidance:body.text,author_id:actor.id,recorded_at:time});data={status:'saved'};
   }else if(p.endsWith('/retry-notifications')){const entry=state.entries.find(e=>p.includes('/'+e.id+'/'));entry.status='completed';entry.result.notifications.forEach(n=>{if(['blocked','rejected','pending'].includes(n.status))n.status='sent';});data={status:'completed'};}else if(p.endsWith('/execute')){assert.equal(req.headers()['x-mira-review-version'],'4');assert(req.postDataJSON().review_token);const entry=state.entries.find(e=>p.includes('/'+e.id+'/'));entry.status='completed';entry.result.executed_at=time;if(entry.result.action_preview.kind==='send_advance_request'){entry.result.payment_request_saved=true;entry.result.notifications=[{kind:'payment_request',status:'sent',provider_id:'synthetic-accepted'}];}else if(entry.result.action_preview.kind==='link_order'){entry.result.order_linked=true;entry.result.notifications=[];}else{entry.result.ledger_saved=true;entry.result.notifications=[{kind:'confirmation',status:'sent'},{kind:'details',status:'sent'}];};data={status:'completed'};}else if(p.endsWith('/send')){const target=state.entries.find(e=>p.includes('/'+e.id+'/'));target.status='sent';target.result.approved_text=req.postDataJSON().text;data={status:'sent'};}
   else if(p.endsWith('/mira/control')){state.owner=req.postDataJSON().action==='continue'?'pilot':'human';state.status=state.owner==='pilot'?'active':'paused';data={status:state.status};}
   else if(p.endsWith('/revoke')){state.guidance=[];data={status:'revoked'};}
   else if(p.endsWith('/resolve')){state.tasks[0].status='resolved';data={status:'resolved'};}
   else if(p.endsWith('/messages'))data={items:[{id:'msg-test',conversation_id:conv.id,sender_type:'customer',message_type:'text',content:'I selected pickup. What happens next?',created_at:time}],total:1,page:1,total_pages:1};
   else if(p.endsWith('/tags'))data={tags:[]};else if(p.includes('quick-replies'))data={categories:[],replies:[]};
   return route.fulfill({json:data});
  }
  if(u.origin===base)return route.continue();return route.abort();
 });
 const button=name=>page.getByRole('button',{name,exact:true});
 const open=async()=>{await button('Work with Mira').click();await page.getByRole('heading',{name:'Work with Mira',exact:true}).waitFor();};
 await page.goto(base+'/inbox/carboncraft?conversation=chat-test');await open();assert.equal(writes.length,0);await page.getByTestId('conversation-handler').getByText('Mira handling',{exact:true}).waitFor();
 await page.getByLabel('Private instruction to Mira').fill('Please explain the next step and draft a concise reply.');await button('Ask Mira').click();await button('Review & send').waitFor();assert.equal(writes.length,1);assert(writes[0].body.request_key);await page.getByTestId('conversation-handler').getByText('Mira handling',{exact:true}).waitFor();assert.equal(state.owner,'pilot');assert.equal(writes.filter(x=>x.path.endsWith('/control')).length,0);
 await button('Review & send').click();assert.equal(writes.length,1);await button('Keep reviewing').click();
 await page.getByRole('button',{name:'Context & tasks'}).click();
 const followupPlan=page.getByRole('region',{name:'Follow-up plan'});
 await followupPlan.getByText('Reconnect after greeting',{exact:true}).waitFor();
 await followupPlan.getByText('One-time outreach · chat ownership stays unchanged',{exact:true}).waitFor();
 const ownerBeforeCancel=state.owner,controlBeforeCancel=writes.filter(x=>x.path.endsWith('/control')).length;
 await followupPlan.getByRole('button',{name:'Cancel follow-up'}).click();
 await followupPlan.getByText('Cancelled',{exact:true}).waitFor();
 assert.equal(state.owner,ownerBeforeCancel);assert.equal(writes.filter(x=>x.path.endsWith('/control')).length,controlBeforeCancel);
 await followupPlan.getByText('Reason: staff cancelled',{exact:true}).waitFor();
 await button('Record outcome').click();await page.getByLabel('Outcome for Verify pickup address').fill('Address confirmed by phone. Booking still pending.');await button('Save outcome').click();await page.getByText('No outstanding Mira tasks.',{exact:true}).waitFor();
 await button('Add chat guidance').click();await page.getByLabel('Guidance for this chat').fill('The customer prefers concise Hindi updates.');await button('Save guidance').click();await page.getByText('Guidance saved for this chat. The current handler is unchanged.',{exact:true}).waitFor();
 await page.getByLabel('Mira request type').selectOption('draft');await button('Review & send').click();await button('Confirm send').click();await page.getByText('Sent by your team',{exact:true}).last().waitFor();assert.equal(writes.filter(x=>x.path.endsWith('/send')).length,1);assert.equal(writes.filter(x=>x.path.endsWith('/messages')).length,0);
 // Private coaching and reviewed sending preserve Mira ownership. Only explicit takeover changes it.
 assert.equal(state.owner,'pilot');assert.equal(writes.filter(x=>x.path.endsWith('/control')).length,0);
 await page.getByRole('button',{name:'Context & tasks'}).click();await button('Remove guidance').click();
 await page.getByText('Guidance removed. The current handler is unchanged.',{exact:true}).waitFor();assert.equal(state.owner,'pilot');
 await page.getByRole('button',{name:'Private conversation',exact:true}).click();
 await button('Take over').click();await page.getByText('Team is in control',{exact:true}).waitFor();assert.equal(state.owner,'human');
 // A private task while a teammate owns the chat does not silently resume Mira.
 await page.getByLabel('Mira request type').selectOption('task');await page.getByLabel('Task instruction to Mira').fill('Review this order and prepare the next action.');await button('Prepare task').click();
 await page.getByRole('status').filter({hasText:'Private request saved.'}).waitFor();assert.equal(state.owner,'human');
 const controlsBeforeContinue=writes.filter(x=>x.path.endsWith('/control')).length;
 const sendsBeforeContinue=writes.filter(x=>x.path.endsWith('/send')||x.path.endsWith('/execute')).length;
 await button('Continue').click();await page.getByText('Mira is handling this chat',{exact:true}).waitFor();
 assert.equal(writes.filter(x=>x.path.endsWith('/control')).length,controlsBeforeContinue+1);assert.equal(await button('Continue with Mira').count(),0);
 assert.equal(writes.filter(x=>x.path.endsWith('/send')||x.path.endsWith('/execute')).length,sendsBeforeContinue);
 await page.getByTestId('conversation-handler').getByText('Mira handling',{exact:true}).waitFor();
 // The direct control still respects runtime, opt-out and edit permissions.
 state.owner='human';state.status='stopped';await button('Close Mira panel').click();await open();assert(await button('Continue').isDisabled());
 state.status='paused';state.runtime_ready=false;await button('Close Mira panel').click();await open();assert(await button('Continue').isDisabled());
 state.runtime_ready=true;state.can_edit=false;await button('Close Mira panel').click();await open();assert(await button('Continue').isDisabled());
 state.can_edit=true;state.owner='pilot';state.status='active';state.entries=state.entries.filter(entry=>entry.content!=='Review this order and prepare the next action.');await button('Close Mira panel').click();await open();
 // A provider operation holds customer actions, but does not pretend the team took over.
 state.entries[0].status='ready';state.operation_pending=true;state.operation_blocked_reason='A customer action needs delivery review. The current handler is unchanged.';
 await button('Close Mira panel').click();await open();await page.getByText('Mira · action review',{exact:true}).waitFor();
 assert.equal(await button('Take over').isDisabled(),false);assert(await button('Review & send').isDisabled());assert.equal(await page.getByLabel('Private instruction to Mira').isDisabled(),false);
 state.owner='human';state.status='paused';await button('Close Mira panel').click();await open();assert(await button('Continue').isDisabled());
 state.operation_pending=false;state.operation_blocked_reason=null;await button('Close Mira panel').click();await open();assert.equal(await button('Continue').isDisabled(),false);
 // Only a server-verified unsent reply failure enables Continue from a blocked state.
 state.handling={enabled:true,mode:'blocked',reason:'invalid_proposal'};state.reply_recovery_available=false;
 await button('Close Mira panel').click();await open();assert(await button('Continue').isDisabled());
 state.reply_recovery_available=true;await button('Close Mira panel').click();await open();assert.equal(await button('Continue').isDisabled(),false);
 state.operation_pending=true;await button('Close Mira panel').click();await open();assert(await button('Continue').isDisabled());
 state.operation_pending=false;delete state.handling;delete state.reply_recovery_available;
 state.owner='pilot';state.status='active';
 state.entries[0].status='stale';state.can_edit=false;await button('Close Mira panel').click();await open();await page.getByText('Context changed. Ask for a fresh draft.',{exact:true}).waitFor();assert(await button('Ask Mira').isDisabled());assert.equal(await button('Review & send').count(),0);
 state.can_edit=true;state.entries[0].status='ready';state.owner='human';state.status='paused';state.tasks[0].status='open';await button('Close Mira panel').click();await open();await button('Review & send').waitFor();
 // A stale text draft can be kept after review, even outside the send window.
 state.can_edit=true;state.window_open=false;state.entries[0].status='stale';state.entries[0].result.review_context_token='a'.repeat(64);
 await button('Close Mira panel').click();await open();await button('Keep draft for current chat').click();
 await button('Review & send').waitFor();assert(await button('Review & send').isDisabled());
 state.window_open=true;
 // A private image remains a reviewable draft; refreshes and review do not send it.
 state.entries.unshift({id:'image-test',kind:'design',content:'Create a Ghost Rider card concept.',status:'queued',author:actor.name,created_at:time,result:{answer:'Preparing a private concept.',draft:'',design_request:{brief:'Flaming skull with motorcycle and chain.',finish_id:'CC-BLANK-01'}}});
 await button('Close Mira panel').click();await open();await page.getByText('Image queued',{exact:true}).waitFor();
 state.entries[0].status='stale';state.entries[0].result.review_context_token='a'.repeat(64);state.entries[0].result.has_preview=true;state.entries[0].result.draft='Here is an optional customised design preview.';
 await button('Close Mira panel').click();await open();await button('Keep preview for current chat').waitFor();
 assert.equal(await button('Review & send image').count(),0);const sendsBefore=writes.filter(x=>x.path.endsWith('/send')).length;
 await button('Keep preview for current chat').click();await button('Review & send image').waitFor();assert.equal(writes.filter(x=>x.path.endsWith('/send')).length,sendsBefore);
 await button('Review & send image').click();await page.getByText('Send this image and caption to the customer? The current handler is unchanged.',{exact:true}).waitFor();
 await button('Keep reviewing').click();assert.equal(writes.filter(x=>x.path.endsWith('/send')).length,sendsBefore);
 await button('Review & send image').click();await button('Confirm send').click();await page.getByText('Sent by your team',{exact:true}).last().waitFor();assert.equal(writes.filter(x=>x.path.endsWith('/send')).length,sendsBefore+1);
 state.entries[0].status='ready';await button('Close Mira panel').click();await open();await button('Review & send image').waitFor();
 // Approved resources use real video elements and never a text-only send affordance.
 // Rejected images remain privately inspectable and refinable, never sendable.
 state.entries.unshift({id:'rejected-preview',kind:'design',content:'Use the customer portrait.',status:'needs_changes',author:actor.name,created_at:time,result:{answer:'Requested lettering needs correction.',draft:'',has_preview:true,design_request:{brief:'Portrait with Sultan.',finish_id:'CC-BLANK-01'}}});
 await button('Close Mira panel').click();await open();
 const rejected=page.locator('[data-mira-entry="rejected-preview"]');
 await rejected.getByRole('img').waitFor();assert.equal(await rejected.getByRole('button',{name:'Review & send image',exact:true}).count(),0);
 await rejected.getByRole('button',{name:'Refine this preview',exact:true}).click();
 assert((await page.getByLabel('Private instruction to Mira').inputValue()).includes('Requested lettering needs correction.'));
 state.entries=state.entries.filter(e=>e.id!=='rejected-preview');
 state.entries.unshift({id:'video-test',kind:'draft',content:'Send the self-transfer video to the customer.',status:'ready',author:actor.name,created_at:time,result:{answer:'The approved video is ready for review. Nothing has been sent.',draft:'Here is the step-by-step self-transfer guide.',resource:{id:'self_transfer',type:'video',url:'https://media.invalid.test/approved-video.mp4',title:'DIY chip-transfer video'}}});
 failVideo=true;await button('Close Mira panel').click();await open();await page.getByText('Guide preview could not load. Refresh the panel before sending.',{exact:true}).waitFor();assert(await button('Review & send video').isDisabled());
 failVideo=false;await button('Close Mira panel').click();await open();await page.getByLabel('DIY chip-transfer video',{exact:true}).waitFor();
 await page.waitForFunction(()=>document.querySelector('video')?.readyState>=1);assert.equal(await button('Review & send video').isDisabled(),false);
 const videoSends=writes.filter(x=>x.path.endsWith('/send')).length;
 await button('Review & send video').click();await page.getByText('Send this video and caption to the customer? The current handler is unchanged.',{exact:true}).waitFor();assert.equal(writes.filter(x=>x.path.endsWith('/send')).length,videoSends);
 await button('Confirm send').click();await page.getByText('Sent by your team',{exact:true}).last().waitFor();assert.equal(writes.filter(x=>x.path.endsWith('/send')).length,videoSends+1);assert.equal(writes.at(-1).path,'/conversations/chat-test/mira/entries/video-test/send');
 state.entries[0].status='ready';await button('Close Mira panel').click();await open();await button('Review & send video').waitFor();
 // PDF attachments are validated without downloading/rendering the entire catalogue.
 state.entries.unshift({id:'pdf-test',kind:'draft',content:'Send the full catalogue.',status:'ready',author:actor.name,created_at:time,result:{answer:'Catalogue ready for review.',draft:'Browse our designs.',resource:{id:'design_catalogue',type:'document',url:'https://pdf.invalid.test/catalogue.pdf',title:'CarbonCraft design catalogue',bytes:15518461}}});
 failPdf=true;await button('Close Mira panel').click();await open();await page.getByText('PDF could not load. Refresh the panel before sending.',{exact:true}).waitFor();assert(await button('Review & send PDF').isDisabled());
 failPdf=false;await button('Close Mira panel').click();await open();await page.getByText('Catalogue is ready to send.',{exact:true}).waitFor();assert.equal(await button('Review & send PDF').isDisabled(),false);
 assert.equal(await page.getByRole('link',{name:/Open catalogue/}).getAttribute('href'),'https://pdf.invalid.test/catalogue.pdf');
 const pdfSends=writes.filter(x=>x.path.endsWith('/send')).length;
 await button('Review & send PDF').click();assert.equal(writes.filter(x=>x.path.endsWith('/send')).length,pdfSends);await button('Confirm send').click();await page.getByText('Sent by your team',{exact:true}).last().waitFor();assert.equal(writes.at(-1).path,'/conversations/chat-test/mira/entries/pdf-test/send');
 // Backend task is distinct from a text draft; it needs explicit receipt approval.
 state.entries.unshift({id:'task-action-test',kind:'draft',content:'I received ₹1,000 via QR. Confirm order DEMO-001 and send the details form.',status:'ready',author:actor.name,created_at:time,result:{answer:'Task prepared for review.',draft:'',action_preview:{kind:'record_qr_advance',order_number:'DEMO-001',amount_inr:'1000',paid_before_inr:'0',paid_after_inr:'1000',balance_after_inr:'3499',status_before:'pending',status_after:'confirmed',method:'UPI via QR',send_details:true}}});
 await button('Close Mira panel').click();await open();await page.getByRole('region',{name:'Task review for DEMO-001'}).waitFor();
 assert(await button('Confirm payment & send details').isDisabled());
 await page.getByLabel('Bank transaction reference / UTR').fill('SYNTHETIC123');assert(await button('Confirm payment & send details').isDisabled());
 const executions=writes.filter(x=>x.path.endsWith('/execute')).length;
 await page.getByLabel('I have checked that this payment was received.').check();assert.equal(writes.filter(x=>x.path.endsWith('/execute')).length,executions);
 await button('Confirm payment & send details').click();await page.getByText('Task completed',{exact:true}).waitFor();
 assert.equal(writes.filter(x=>x.path.endsWith('/execute')).length,executions+1);assert.equal(writes.at(-1).body.reference,'SYNTHETIC123');assert.equal(writes.at(-1).body.receipt_confirmed,true);assert.equal(await button('Confirm payment & send details').count(),0);
 state.entries[0].status='ready';delete state.entries[0].result.ledger_saved;delete state.entries[0].result.notifications;state.can_verify_payment=false;
 await button('Close Mira panel').click();await open();await page.getByText('An admin must review and confirm this payment.',{exact:true}).waitFor();assert(await button('Confirm payment & send details').isDisabled());
 state.can_verify_payment=true;await button('Close Mira panel').click();await open();
 await page.getByRole('button',{name:'Context & tasks'}).click();await button('Assign a task to Mira').click();await page.getByLabel('Task instruction to Mira').waitFor();await page.getByLabel('Mira request type').selectOption('draft');

 // A request to pay is an explicit reviewed action, never a receipt or a text-only draft.
 state.entries.unshift({id:'advance-test',kind:'draft',content:'Send the customer the advance request. They already asked for the QR.',status:'ready',author:actor.name,created_at:time,result:{answer:'Review the advance, total and remaining balance. Nothing was sent.',draft:'',action_preview:{kind:'send_advance_request',order_number:null,amount_inr:'1400',total_inr:'4899',pickup_fee_inr:'400',product:'Your customised metal card',service:'full',payment_plan:'advance',paid_before_inr:'0',paid_after_inr:'0',balance_after_inr:'3499',status_before:'not_created',status_after:'pending',method:'UPI QR',send_details:false}}});
 await button('Close Mira panel').click();await open();
 const advanceRegion=page.getByRole('region',{name:'Task review for new order'});
 await advanceRegion.getByRole('heading',{name:'Send UPI QR'}).waitFor();
 await advanceRegion.getByText(/Sends the blue QR image alone, then the payment explanation as a separate message/).waitFor();
 await advanceRegion.getByText('New order created when you approve',{exact:true}).waitFor();
 for(const amount of ['₹1,400.00','₹4,899.00','₹400.00','₹3,499.00'])await advanceRegion.getByText(amount,{exact:true}).waitFor();
 assert.equal(await advanceRegion.getByRole('checkbox').count(),0);
 assert.equal(await advanceRegion.getByLabel('Bank transaction reference / UTR').count(),0);
 const beforeAdvance=writes.filter(x=>x.path.endsWith('/execute')).length;
 state.window_open=false;await button('Close Mira panel').click();await open();
 assert(await button('Send advance payment request').isDisabled());
 state.window_open=true;await button('Close Mira panel').click();await open();
 assert.equal(writes.filter(x=>x.path.endsWith('/execute')).length,beforeAdvance);
 if(process.env.MIRA_TEST_ARTIFACT_DIR){await advanceRegion.scrollIntoViewIfNeeded();await mkdir(process.env.MIRA_TEST_ARTIFACT_DIR,{recursive:true});await page.screenshot({path:process.env.MIRA_TEST_ARTIFACT_DIR+'/mira-advance-review.png'});}
 await button('Send advance payment request').click();
 await page.locator('[data-mira-entry="advance-test"]').getByText('₹1,400.00 advance request accepted by WhatsApp. Check the order for payment status.',{exact:true}).waitFor();
 assert.equal(writes.filter(x=>x.path.endsWith('/execute')).length,beforeAdvance+1);
 assert.equal(writes.at(-1).body.receipt_confirmed,false);assert.equal(writes.at(-1).body.reference,null);
 assert.equal(await button('Send advance payment request').count(),0);
 await page.locator('[data-mira-entry="advance-test"]').getByRole('button',{name:'Task completed',exact:true}).click();
 await page.getByText('Payment request: Accepted by WhatsApp · check the order for payment status',{exact:true}).waitFor();
 assert.equal(state.owner,'human');

 // Chronology, completed receipts, sticky scroll and stable edit state.
 const clock=Date.now();
 state.entries=Array.from({length:18},(_,i)=>({id:'history-'+i,kind:'draft',content:`Past request ${i+1}: please help with this order.`,status:'sent',author:actor.name,created_at:new Date(clock-(20-i)*60000).toISOString(),result:{answer:'The team reviewed this reply.',draft:'Historical draft',approved_text:`Completed reply ${i+1}. Your order details were received.`}})).reverse();
 state.entries.unshift({id:'live-review',kind:'draft',content:'Please prepare the next step for the customer.',status:'ready',author:actor.name,created_at:new Date(clock-1000).toISOString(),result:{answer:'The pickup address needs verification.',draft:'We have your address. Our team will call to verify it before arranging collection.'}});
 state.entries.unshift({id:'awaiting-result',kind:'draft',content:'Summarise the next action internally.',status:'running',author:actor.name,created_at:new Date(clock).toISOString(),result:null});
 await button('Close Mira panel').click();await open();
 await page.locator('[data-mira-entry="awaiting-result"]').waitFor();
 const timeline=page.getByTestId('mira-timeline');
 const bottom=()=>timeline.evaluate(el=>el.scrollHeight-el.clientHeight-el.scrollTop);
 await page.waitForFunction(()=>{const e=document.querySelector('[data-testid="mira-timeline"]');return e&&e.scrollHeight-e.clientHeight-e.scrollTop<3;});
 assert.equal(await timeline.locator('[data-mira-entry]').first().getAttribute('data-mira-entry'),'history-0');
 assert.equal(await timeline.locator('[data-mira-entry]').last().getAttribute('data-mira-entry'),'awaiting-result');
 assert.equal(await page.locator('[data-mira-entry="history-0"] textarea').count(),0);
 const editor=page.locator('#draft-live-review');await editor.fill('Edited by the team: we will verify your address.');
 const readTop=120;await timeline.evaluate((el,top)=>{el.scrollTop=top;},readTop);await button('Latest messages').waitFor();
 state.entries[0].status='ready';state.entries[0].result={answer:'Please verify the saved address by phone. The courier has not been booked.',draft:''};
 await button('New updates · Latest').waitFor();assert(Math.abs(await timeline.evaluate(el=>el.scrollTop)-readTop)<3);
 assert.equal(await editor.inputValue(),'Edited by the team: we will verify your address.');
 await button('New updates · Latest').click();assert((await bottom())<3);
 // Appending while reading does not steal position, even when the API returns newest first.
 state.entries.unshift({id:'poll-append',kind:'draft',content:'Another private request.',status:'running',author:actor.name,created_at:new Date(clock+1).toISOString(),result:null});
 await timeline.evaluate(el=>{el.scrollTop=120;});await button('Latest messages').waitFor();
 await page.locator('[data-mira-entry="poll-append"]').waitFor({state:'attached',timeout:20000});
 await button('New updates · Latest').waitFor();assert(Math.abs(await timeline.evaluate(el=>el.scrollTop)-120)<3);
 await button('New updates · Latest').click();assert((await bottom())<3);
 // Keyboard submission uses the private composer, and follows the new request.
 const previousRequests=writes.filter(w=>w.path.endsWith('/mira/entries')).length;
 await page.getByLabel('Private instruction to Mira').fill('Please draft a short pickup update.');
 const privateComposer=page.getByLabel('Private instruction to Mira');
 await privateComposer.press('End');
 await privateComposer.press('Shift+Enter');
 assert.equal(await privateComposer.inputValue(),'Please draft a short pickup update.\n');
 assert.equal(writes.filter(w=>w.path.endsWith('/mira/entries')).length,previousRequests);
 await privateComposer.dispatchEvent('keydown',{key:'Enter',code:'Enter',isComposing:true});
 assert.equal(writes.filter(w=>w.path.endsWith('/mira/entries')).length,previousRequests);
 await privateComposer.press('Enter');
 await page.getByRole('status').filter({hasText:'Private request saved.'}).waitFor();
 assert.equal(writes.filter(w=>w.path.endsWith('/mira/entries')).length,previousRequests+1);
 assert.equal(await page.getByLabel('Private instruction to Mira').inputValue(),'');
 await button('Dismiss update').click();
 // A completed receipt expands into static output, with no obsolete review textarea.
 const receipt=page.locator('[data-mira-entry="history-17"]');await receipt.getByRole('button',{name:'Sent by your team'}).click();
 await receipt.getByText('Message sent to customer',{exact:true}).waitFor();assert.equal(await receipt.locator('textarea').count(),0);
 await receipt.getByRole('button',{name:'Sent by your team'}).click();
 // Model timeouts say what happened instead of hiding behind an unexplained failure.
 state.entries.unshift({id:'timeout-test',kind:'draft',content:'An internal test that timed out.',status:'failed',author:actor.name,created_at:new Date(clock+2).toISOString(),result:{error:'model_timeout'}});
 await page.locator('[data-mira-entry="timeout-test"]').waitFor({state:'attached'});
 await page.getByText('Preparation timed out. No action was executed.',{exact:true}).waitFor();
 // Contact linking is a private admin operation and works outside the send window.
 state.entries.unshift({id:'link-order-review',kind:'draft',content:'Connect the existing order with this WhatsApp number.',status:'ready',author:actor.name,created_at:new Date(clock+2).toISOString(),result:{answer:'Review the old and new contacts.',draft:'',action_preview:{kind:'link_order',order_number:'DEMO-LINK',amount_inr:null,paid_before_inr:'1000',paid_after_inr:'1000',balance_after_inr:'2999',status_before:'confirmed',status_after:'confirmed',method:null,send_details:false,customer_before:{customer_id:'old-test',name:'Checkout customer',phone:'+919000000001'},customer_after:{customer_id:'customer-test',name:'Demo customer',phone:'+919000000002'}}}});
 state.window_open=false;
 await button('Close Mira panel').click();await open();
 const linkCard=page.locator('[data-mira-entry="link-order-review"]');
 await linkCard.getByRole('heading',{name:'Link order to this WhatsApp customer'}).waitFor();
 assert.equal(await button('Verify ownership & link order').isDisabled(),false);
 await linkCard.getByText('Checkout customer · +919000000001',{exact:false}).waitFor();
 await linkCard.getByText('Demo customer · +919000000002',{exact:false}).waitFor();
 assert.equal(await linkCard.getByLabel('Bank transaction reference / UTR').count(),0);
 state.can_verify_payment=false;await button('Close Mira panel').click();await open();
 assert(await button('Verify ownership & link order').isDisabled());
 state.can_verify_payment=true;await button('Close Mira panel').click();await open();
 const sendsBeforeLink=writes.filter(w=>w.path.endsWith('/send')||w.path.endsWith('/messages')).length;
 await button('Verify ownership & link order').click();
 await linkCard.getByRole('button',{name:'Task completed'}).click();
 await linkCard.getByText('Order linked · change recorded in order history',{exact:true}).waitFor();
 assert.equal(writes.filter(w=>w.path.endsWith('/send')||w.path.endsWith('/messages')).length,sendsBeforeLink);
 state.window_open=true;await button('Close Mira panel').click();await open();
 // A pickup task presents the fixed fee and real saved-address behavior.
 state.entries.unshift({id:'pickup-review-test',kind:'draft',content:'Add doorstep pickup to the order and notify the customer.',status:'ready',author:actor.name,created_at:new Date(clock+3).toISOString(),result:{answer:'Review this change before executing.',draft:'',action_preview:{kind:'add_pickup',order_number:'DEMO-001',amount_inr:null,paid_before_inr:'1000',paid_after_inr:'1000',balance_after_inr:'3899',status_before:'confirmed',status_after:'confirmed',method:null,send_details:false,pickup_fee_inr:'400',total_before_inr:'4499',total_after_inr:'4899',pickup_address_available:true}}});
 await button('Add ₹400 pickup & notify customer').waitFor();
 assert.equal(await button('Add ₹400 pickup & notify customer').isDisabled(),false);
 assert.equal(await page.getByLabel('Bank transaction reference / UTR').count(),0);
 if(await button('New updates · Latest').count())await button('New updates · Latest').click();
 // Complete manual-payment workflow shows exact commercial terms before one execution.
 const operation={id:'operation-review-test',kind:'draft',content:'Create the order and record the received advance.',status:'ready',author:actor.name,created_at:new Date(clock+4).toISOString(),result:{answer:'Review the order and receipt.',draft:'',action_preview:{kind:'create_paid_order',order_number:null,new_order:true,amount_inr:'1999.99',paid_before_inr:'0',paid_after_inr:'1999.99',balance_after_inr:'4999.01',status_before:'not_created',status_after:'confirmed',method:'UPI via QR',send_details:true,receipt_difference_inr:'-0.01',order_after:{design:'Custom portrait',card_type:'nfc',service_type:'full_service',total_inr:'6999',advance_inr:'2000',pickup_requested:false},evidence:[{entry_id:'source-test',instruction:'Approved total ₹6,999 with ₹2,000 advance.',approved_text:''}]}}};
 state.entries.unshift(operation);
 await button('Create order, record receipt & send details').waitFor();
 assert(await button('Create order, record receipt & send details').isDisabled());
 await page.getByRole('alert').filter({hasText:'Receipt differs from the agreed advance'}).waitFor();
 await page.getByLabel('Bank transaction reference / UTR').fill('SYNTHETICREF001');
 await page.getByLabel('I have checked that this payment was received.').check();
 assert.equal(await button('Create order, record receipt & send details').isDisabled(),false);
 if(process.env.MIRA_TEST_ARTIFACT_DIR){await mkdir(process.env.MIRA_TEST_ARTIFACT_DIR,{recursive:true});await button('Create order, record receipt & send details').scrollIntoViewIfNeeded();await page.screenshot({path:process.env.MIRA_TEST_ARTIFACT_DIR+'/operation-review.png'});}
 const executesBefore=writes.filter(w=>w.path.endsWith('/execute')).length;
 await button('Create order, record receipt & send details').click();
 await page.locator('[data-mira-entry="operation-review-test"]').getByRole('button',{name:'Task completed',exact:true}).waitFor();
 assert.equal(writes.filter(w=>w.path.endsWith('/execute')).length,executesBefore+1);
 assert.deepEqual(writes.filter(w=>w.path.endsWith('/execute')).at(-1).body,{receipt_confirmed:true,reference:'SYNTHETICREF001',review_token:'synthetic-review-operation-review-test'});
 // Recovery uses its own endpoint and never calls the receipt executor again.
 operation.status='action_review_needed';operation.result.action_preview.order_number='DEMO-002';operation.result.order_saved=true;
 operation.result.notifications=[{kind:'confirmation',status:'sent'},{kind:'details',status:'blocked'}];
 await button('Retry unsent notifications').waitFor();await button('Retry unsent notifications').click();
 await page.locator('[data-mira-entry="operation-review-test"]').getByRole('button',{name:'Task completed',exact:true}).waitFor();
 assert.equal(writes.filter(w=>w.path.endsWith('/execute')).length,executesBefore+1);
 assert.equal(writes.filter(w=>w.path.endsWith('/retry-notifications')).length,1);
 operation.status='action_review_needed';operation.result.notifications=[{kind:'confirmation',status:'unknown'},{kind:'details',status:'blocked'}];
 await page.getByText('Confirmation: Delivery uncertain; check the chat',{exact:true}).waitFor();
 assert.equal(await button('Retry unsent notifications').count(),0);
 state.entries.unshift({id:'capability-test',kind:'draft',content:'Arrange an unsupported operation.',status:'capability_missing',author:actor.name,created_at:new Date(clock+5).toISOString(),result:{answer:'Courier booking needs a supported booking operation.',operation_issue:{kind:'capability_missing',summary:'Courier booking needs a supported booking operation.'}}});
 await page.locator('[data-mira-entry="capability-test"]').getByText('Capability requested',{exact:true}).waitFor();

 // Unknown future actions never fall through to the details-form executor.
 const unknown={...structuredClone(operation),id:'unknown-operation',status:'ready',created_at:new Date(clock+6).toISOString()};
 unknown.result.action_preview.kind='future_operation';state.entries.unshift(unknown);
 await page.locator('[data-mira-entry="unknown-operation"]').getByRole('alert').waitFor();
 assert.equal(await page.locator('[data-mira-entry="unknown-operation"]').getByRole('button',{name:'Send details form',exact:true}).count(),0);
 const writesBeforeUnknown=writes.length;
 // Refreshing a review clears previously entered bank attestation and reference.
 operation.status='ready';operation.result.notifications=[];
 await button('Create order, record receipt & send details').waitFor();
 await page.getByLabel('Bank transaction reference / UTR').fill('SYNTHETICRESET');
 await page.getByText('I have checked that this payment was received.',{exact:true}).click();
 assert(!(await button('Create order, record receipt & send details').isDisabled()));
 operation.result.review_token='changed-review-token';
 await delay(16000);
 assert(await button('Create order, record receipt & send details').isDisabled());
 assert.equal(await page.getByLabel('Bank transaction reference / UTR').inputValue(),'');
 assert.equal(writes.length,writesBeforeUnknown);
 // A future server contract gives a visible reload path and disables mutations.
 state.review_contract={version:5,compatible:false};
 await page.getByRole('alert').filter({hasText:'A dashboard update is available.'}).waitFor();
 assert(await button('Ask Mira').isDisabled());
 assert(await button('Create order, record receipt & send details').isDisabled());
 state.review_contract={version:4,compatible:true};state.entries=state.entries.filter(e=>e.id!==unknown.id);
 operation.status='completed';

 // Existing ready tasks read once; extraction alone never records a payment or sends.
 const autoReceipt=structuredClone(operation);autoReceipt.id='auto-receipt-test';autoReceipt.status='ready';autoReceipt.result.receipt_evidence=undefined;autoReceipt.result.action_preview.amount_inr='2000';autoReceipt.result.review_token='before-scan-token';state.entries=[autoReceipt];
 const executesBeforeRead=writes.filter(w=>w.path.endsWith('/execute')).length;
 const autoReview=page.locator('[data-mira-entry="auto-receipt-test"]');
 await autoReview.getByText('Payment screenshot attached',{exact:true}).waitFor();
 assert.equal(writes.filter(w=>w.path.endsWith('/read-receipt')).length,1);
 assert.equal(writes.filter(w=>w.path.endsWith('/execute')).length,executesBeforeRead);
 await autoReview.getByText('Transaction reference read from screenshot: 619512345678',{exact:true}).waitFor();
 await autoReview.getByText('This differs from the amount being recorded.',{exact:false}).waitFor();
 assert(await button('Create order, record receipt & send details').isDisabled());
 await autoReview.getByText('Edit transaction reference (optional)',{exact:true}).click();
 assert.equal(await autoReview.getByLabel('Bank transaction reference / UTR').inputValue(),'619512345678');
 await autoReview.getByText('View payment screenshot',{exact:true}).click();
 await autoReview.getByRole('img',{name:'Payment screenshot used for this receipt'}).waitFor();
 // Hidden UTR keeps an empty real bank reference, and still needs receipt attestation.
 autoReceipt.result.receipt_evidence.reference=null;autoReceipt.result.review_token='hidden-reference-token';
 await autoReview.getByText('UTR is not visible. The screenshot will be saved with your receipt confirmation.',{exact:true}).waitFor();
 assert(await button('Create order, record receipt & send details').isDisabled());
 await autoReview.getByLabel('I have checked that this payment was received.').check();
 assert(!(await button('Create order, record receipt & send details').isDisabled()));
 assert.equal(writes.filter(w=>w.path.endsWith('/execute')).length,executesBeforeRead);
 if(process.env.MIRA_TEST_ARTIFACT_DIR)await page.screenshot({path:process.env.MIRA_TEST_ARTIFACT_DIR+'/screenshot-receipt-review.png'});
 await button('Create order, record receipt & send details').click();await autoReview.getByRole('button',{name:'Task completed',exact:true}).waitFor();
 assert.equal(writes.filter(w=>w.path.endsWith('/execute')).length,executesBeforeRead+1);
 assert.equal(writes.at(-1).body.reference,null);assert.equal(writes.at(-1).body.receipt_confirmed,true);
 const folder=process.env.MIRA_TEST_ARTIFACT_DIR;if(folder){await mkdir(folder,{recursive:true});await page.screenshot({path:folder+'/mira-desktop.png'});}
 // Engineering review binds one visible patch; no customer send or order execution.
 const beforeEngineering=writes.filter(w=>w.path.endsWith('/send')||w.path.endsWith('/execute')).length;
 state.entries=[{id:'engineering-test',kind:'draft',content:'Build a missing support operation.',status:'eng_review',author:actor.name,created_at:time,result:{engineering:{phase:'release_review',summary:'The helper is implemented and tests passed.',package_id:'e'.repeat(64),changed_files:['backend/app/services/customer_pilot_example.py'],tests:'12 passed',review_reason:'This changes an order operation.'},engineering_patch:'--- old\n+++ new\n+ tested helper'}}];
 await button('Close Mira panel').click();await open();
 await page.getByRole('region',{name:'Mira engineering progress'}).waitFor();
 assert(await button('Release reviewed fix').isDisabled());
 await page.getByLabel('I reviewed this change and its effect on the live system.').check();
 assert(!(await button('Release reviewed fix').isDisabled()));await button('Release reviewed fix').click();
 assert.equal(writes.at(-1).body.package_id,'e'.repeat(64));assert.equal(writes.at(-1).body.action,'release');
 assert.equal(writes.filter(w=>w.path.endsWith('/send')||w.path.endsWith('/execute')).length,beforeEngineering);
 state.entries[0].status='eng_working';state.entries[0].result.engineering.phase='testing';
 await button('Close Mira panel').click();await open();await page.getByText('Testing with disposable data',{exact:true}).waitFor();
 assert.equal(await button('Release reviewed fix').count(),0);
 await button('Cancel engineering work').click();assert.equal(writes.at(-1).body.action,'cancel');
 await page.setViewportSize({width:390,height:844});await delay(200);if(!await page.getByRole('dialog').count())await open();assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));assert(await page.getByLabel('Private instruction to Mira').isVisible());await page.getByRole('button',{name:'Context & tasks'}).click();if(folder)await page.screenshot({path:folder+'/mira-mobile.png'});
 await page.keyboard.press('Escape');await button('Work with Mira').waitFor();assert.equal(await page.getByRole('dialog').count(),0);assert.deepEqual(errors,[]);
 console.log(JSON.stringify({checks:142,errors:0,external_requests:'blocked',customer_messages:'synthetic only',desktop:true,mobile:true}));
 if(process.env.MIRA_KEEP_OPEN==='1'){await page.setViewportSize({width:1512,height:982});await open();console.log('Browser ready for inspection on CDP 9223');await new Promise(resolve=>process.on('SIGTERM',resolve));}
}finally{if(browser)await browser.close();server?.kill();}
