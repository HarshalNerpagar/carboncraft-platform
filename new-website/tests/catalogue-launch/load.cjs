const assert=require('node:assert/strict');const data=require('../../components/catalogue-preview/catalogue.json');const old=require('../../lib/data/designs.json');
const base=process.env.CATALOGUE_ORIGIN||'http://127.0.0.1:4196';
if(!['localhost','127.0.0.1'].includes(new URL(base).hostname))throw Error('Load tests are restricted to an isolated local candidate');
(async()=>{
 const paths=['/','/designs','/legacy-designs','/checkout','/api/health','/sitemap.xml',...data.collections.map(c=>'/designs/'+c.id),...data.designs.flatMap(d=>['/design/'+d.id.toLowerCase(),'/catalogue-preview-assets/'+d.image,'/catalogue-preview-assets/'+d.thumb]),...old.map(d=>'/design/'+d.slug)];
 const timings=[];const failures=[];let i=0;const start=performance.now();
 await Promise.all(Array.from({length:20},async()=>{while(i<paths.length){const path=paths[i++],s=performance.now();try{const r=await fetch(base+path,{signal:AbortSignal.timeout(30000)});const body=await r.arrayBuffer();timings.push(performance.now()-s);if(r.status!==200||!body.byteLength)failures.push({path,status:r.status});}catch(e){failures.push({path,error:e.message});}}}));
 timings.sort((a,b)=>a-b);console.log(JSON.stringify({requests:paths.length,concurrency:20,seconds:(performance.now()-start)/1000,p50ms:timings[Math.floor(timings.length*.5)],p95ms:timings[Math.floor(timings.length*.95)],maxms:timings.at(-1),failures},null,2));assert.deepEqual(failures,[]);
 const map=await fetch(base+'/sitemap.xml').then(r=>r.text());for(const d of data.designs)assert(map.includes('/design/'+d.id.toLowerCase()));
 const main=await fetch(base+'/designs').then(r=>r.text());assert(/310(?:<!-- -->)? designs/.test(main));assert(!main.includes('content="noindex'));
 const archive=await fetch(base+'/legacy-designs').then(r=>r.text());assert(archive.includes('The original collection.'));assert(archive.includes('/legacy-designs/executive'));
 assert.equal((await fetch(base+'/design/not-a-design')).status,404);assert.equal((await fetch(base+'/designs/not-a-collection')).status,404);
 console.log('All 310 new products, 219 legacy products, 620 design images, categories, sitemap and archive passed');
})().catch(e=>{console.error(e);process.exit(1)});
