// Local-only integration fixture: no gateway, database, email or WhatsApp access.
const http = require('node:http');
const records=[];let next=0;
const server=http.createServer(async(req,res)=>{
 let raw='';for await(const c of req)raw+=c;
 const body=raw?JSON.parse(raw):{}; const u=new URL(req.url,'http://localhost');
 const send=(status,data)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(data));};
 if(u.pathname==='/__records')return send(200,records);
 records.push({path:u.pathname,body});
 if(req.headers['x-api-key']!=='catalogue-isolated-test')return send(401,{success:false});
 if(u.pathname.endsWith('/create-razorpay-order')){
  const order=body.order;const amount=Number(u.searchParams.get('amount'));
  const deposit=order.tier==='tapnpay'?2000:1000;
  if(amount!==deposit+(order.needsPickup?400:0))return send(400,{success:false,message:'Amount rejected by test fixture'});
  return send(200,{success:true,razorpay_order_id:'order_isolated_'+(++next),razorpay_key_id:'rzp_test_isolated',amount:amount*100,currency:'INR'});
 }
 if(u.pathname.endsWith('/orders/create')){
  if(body.razorpayPaymentId==='pay_unverified')return send(409,{success:false,payment_verified:false});
  return send(200,{success:true,payment_verified:true,verified_amount:body.paymentDetails.payNow,first_paid_event_id:'cc-first-paid-12345678-1234-1234-1234-123456789abc',order_number:'CC-TEST-0001',order_token:'isolated-order-token',customer_email:'test@example.invalid',customer_phone:'9000000000'});
 }
 if(u.pathname.endsWith('/complete-details'))return send(200,{success:true});
 if(u.pathname.includes('/pincode/'))return send(200,{serviceable:true,cod:true});
 return send(404,{success:false,message:'Unmocked endpoint'});
});
server.listen(4197,'0.0.0.0',()=>console.log('Isolated mock backend on 4197'));
