type GoogleWindow = Window & { gtag?: (...args: unknown[]) => void };
type Event = {name:string; params:Record<string,unknown>; id?:string};
const pending:Event[]=[];
const seen=new Set<string>();
const KEY='cc_ga_first_paid_v1';
let listening=false;
/** Queue early events; purchases use a separate dedupe store from Meta. */
export function flushGoogleEvents():void {
  if(typeof window==='undefined')return;
  const gtag=(window as GoogleWindow).gtag;if(!gtag)return;
  while(pending.length){
    const event=pending[0],key=event.id ? event.name+':'+event.id : undefined;
    let stored:string[]=[];
    try {const raw=JSON.parse(window.localStorage.getItem(KEY)||'[]');if(Array.isArray(raw))stored=raw.filter(x=>typeof x==='string').slice(-200);}catch{/* blocked storage */}
    if(key&&(seen.has(key)||stored.includes(key))){pending.shift();continue;}
    try {gtag('event',event.name,event.params);}catch{return;}
    if(key){seen.add(key);if(seen.size>200)seen.delete(seen.values().next().value!);try{window.localStorage.setItem(KEY,JSON.stringify([...stored,key].slice(-200)));}catch{/* memory fallback */}}
    pending.shift();
  }
}
export function sendGoogleEvent(name:string,params:Record<string,unknown>,id?:string):void {
  if(typeof window==='undefined')return;
  if(!listening){window.addEventListener?.('cc:ga-ready',flushGoogleEvents);listening=true;}
  if(id&&pending.some(e=>e.id===id&&e.name===name)){flushGoogleEvents();return;}
  if(pending.length>=100){const i=pending.findIndex(e=>!e.id);pending.splice(i<0?0:i,1);}
  pending.push({name,params:{...params},id});flushGoogleEvents();
}
