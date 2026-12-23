import {prepare} from './prepare.js';

self.onmessage=({data})=>{
  const buffers=new Set();
  const city=prepare(data,buffers);
  // Linked records point at each other. Sent as they are, a well-linked vault is too deep to
  // copy between threads, so links cross as positions in the record list. planner.js joins them.
  const at=new Map(city.records.map((r,i)=>[r,i]));
  for(const r of city.records) r.edges=r.edges.map(e=>[e.out,e.edge,at.get(e.other)]);
  self.postMessage(city,[...buffers]);
};
