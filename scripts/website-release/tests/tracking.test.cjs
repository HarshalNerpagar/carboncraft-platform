const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const { probe, evaluateEvidence, requestAllowed } = require('../check-tracking.cjs');
const { validate } = require('../../../new-website/scripts/check-production-build.cjs');
const pixel = '957103396186636';
test('network allows live hydration loader but blocks analytics and mutations', () => {
  const base = { method:'GET',origin:'https://carboncraft.in',resourceType:'script',navigation:false };
  for (const pathname of ['/_next/static/app.js','/cdn-cgi/scripts/abc123/cloudflare-static/rocket-loader.min.js']) assert.equal(requestAllowed({...base,pathname},base.origin),true);
  for (const pathname of ['/api/analytics','/metrics/tag.js','/cdn-cgi/scripts/abc123/cloudflare-static/other.js']) assert.equal(requestAllowed({...base,pathname},base.origin),false);
  assert.equal(requestAllowed({...base,pathname:'/_next/static/app.js',method:'POST'},base.origin),false);
  assert.equal(requestAllowed({...base,pathname:'/_next/static/app.js',origin:'https://external.example'},base.origin),false);
});
test('build configuration: production exact Pixel and existing GA, isolated preview', () => {
  assert.equal(validate({ NEXT_PUBLIC_META_PIXEL_ID: pixel, NEXT_PUBLIC_GA_ID:'G-LLXMY0GFRC' }).length, 0);
  for (const value of [undefined, '', '123', '957103396186637']) assert.ok(validate({ NEXT_PUBLIC_META_PIXEL_ID: value }).length);
  assert.ok(validate({ NEXT_PUBLIC_META_PIXEL_ID: pixel, NEXT_PUBLIC_GA_ID: 'broken' }).length);
  assert.equal(validate({ CATALOGUE_PREVIEW_BUILD: '1' }).length, 0);
});
test('evidence rejects wrong, missing, duplicate and unexecuted browser tracking', () => {
  const good = { status:200, htmlPixel:true, fbq:'function', init:[pixel], pageViews:1, sdkAttempt:true, pageErrors:0, htmlGA:true, gtag:'function',gaConfig:['G-LLXMY0GFRC'],gaAttempt:true };
  assert.deepEqual(evaluateEvidence(good), []);
  for (const bad of [{ status:403 }, { htmlPixel:false }, { fbq:'undefined' }, { init:['123'] }, { init:[] }, { init:[pixel,pixel] }, { pageViews:0 }, { pageViews:2 }, { sdkAttempt:false }, { pageErrors:1 }, { previewBuild:true }, { htmlGA:false }, {gaConfig:[]}, {gaAttempt:false}]) assert.ok(evaluateEvidence({ ...good, ...bad }).length);
});
test('real browser: dynamic SDK attempt and queued PageView pass; writes never reach server', async () => {
  let writes = 0;
  const server = http.createServer((req, res) => {
    if (req.method !== 'GET' || req.url.startsWith('/api/')) writes++;
    res.setHeader('Content-Type', 'text/html');
    res.end(`<html><script>
      window.fbq=function(){fbq.queue.push(arguments)};fbq.queue=[];
      fbq('init','${pixel}');fbq('track','PageView');
      const s=document.createElement('script');s.src='https://connect.facebook.net/en_US/fbevents.js';document.head.append(s);
      window.dataLayer=[];window.gtag=function(){dataLayer.push(arguments)};gtag('config','G-LLXMY0GFRC');
      const g=document.createElement('script');g.src='https://www.googletagmanager.com/gtag/js?id=G-LLXMY0GFRC';document.head.append(g);
      fetch('/api/analytics',{method:'POST',body:'test'}).catch(()=>{});
      fetch('/api/analytics?event=test').catch(()=>{});
    </script></html>`);
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  try { const result=await probe('http://127.0.0.1:'+server.address().port, { queueTimeout:500 }); assert.equal(result.passed,true); assert.equal(result.meta_delivery_verified,false); assert.equal(writes,0); }
  finally { await new Promise(r => server.close(r)); }
});
test('real browser: Pixel ID text and runtime environment alone cannot fake a working Pixel', async () => {
  const server = http.createServer((_,res)=>res.end(`<html>${pixel}<script>window.NEXT_PUBLIC_META_PIXEL_ID='${pixel}';</script></html>`));
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  try { const result=await probe('http://127.0.0.1:'+server.address().port, { queueTimeout:500 }); assert.equal(result.passed,false); assert.ok(result.routes.every(r=>r.errors.includes('pixel_queue_missing'))); }
  finally { await new Promise(r => server.close(r)); }
});
