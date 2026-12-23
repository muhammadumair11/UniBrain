import {prepare} from './prepare.js';

// Live polling awaits each update, so only one job can be in flight.
// Keep the bundled worker local and fall back when blob workers are blocked.
let worker, disabled=false;
export async function inflate(data) {
  const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0));
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
  return new Response(stream).arrayBuffer();
}

async function run(request) {
  if(!worker) {
    const code=await inflate(__CITY_WORKER__);
    const url=URL.createObjectURL(new Blob([code],{type:'text/javascript'}));
    try { worker=new Worker(url,{name:'City geometry'}); }
    finally { URL.revokeObjectURL(url); }
  }
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error('City worker timed out')),60000);
    worker.onmessage=({data:city})=>{
      clearTimeout(timer);
      for(const r of city.records) r.edges=r.edges.map(([out,edge,i])=>({out,edge,other:city.records[i]}));
      resolve(city);
    };
    worker.onerror=worker.onmessageerror=event=>{
      event.preventDefault();
      clearTimeout(timer);
      reject(Error('City worker unavailable'));
    };
    worker.postMessage(request);
  });
}

export async function prepareCity(graph,prior) {
  const request={graph, update:!!prior, streetKey:prior?.streetKey,
    models:prior && new Map(prior.buildings.map(b=>[b.id,b.modelKey]))};
  if(!disabled) {
    try { return await run(request); }
    catch {
      worker?.terminate();
      worker=null;
      disabled=true;
      console.warn('City worker unavailable. Using local rendering fallback.');
    }
  }
  return prepare(request,new Set());
}
