import {lots, PITCH, HALF, blocks, SMALL, N} from './layout.js';

// Keep occupied addresses through edits, resorting and deletions. Vacancies
// can be reused without compacting other buildings into different streets.
function allocate(items, old, key) {
  const slots = new Map(), used = new Set();
  for (const item of items) {
    const id = key(item), slot = old?.get(id);
    if (slot != null) { slots.set(id,slot); used.add(slot); }
  }
  let free = 0;
  for (const item of items) {
    const id = key(item);
    if (slots.has(id)) continue;
    while (used.has(free)) free++;
    slots.set(id,free++);
  }
  return slots;
}

export function addresses(records, previous) {
  const groups = new Map(), slots = new Map();
  for (const r of records) {
    if (!groups.has(r.type)) groups.set(r.type,[]);
    groups.get(r.type).push(r);
  }
  for (const [type, rows] of groups) {
    slots.set(type,allocate(rows, previous?.slots.get(type), r=>r.path));
  }
  const index = r => slots.get(r.type).get(r.path);
  // The planner supplies each building's preferred district address. Overflow
  // has the same footprint as the original buildings, with no preferred lot.
  function reserve(small, build) {
    build({size:small?10:20});
  }
  function finish(buildings) {
    const plots = new Map(), occupied = new Map(), grid = [...blocks];
    const land = buildings.filter(b=>b.kind!=='ship');
    const key = p => p.x+','+p.z;
    const centers = new Map();
    for(const b of land) if(b.x!=null) {
      const center=centers.get(b.type) || {x:0,z:0,n:0};
      center.x+=b.x; center.z+=b.z; center.n++;
      centers.set(b.type,center);
    }
    let rings=0;
    function expand() {
      rings++;
      for(let r=-rings;r<N+rings;r++) for(let c=-rings;c<N+rings;c++) {
        if(Math.min(c,r,N-1-c,N-1-r)!==-rings) continue;
        grid.push({c,r,x:(c+.5)*PITCH-HALF,z:(r+.5)*PITCH-HALF,code:'.',edge:true});
      }
    }
    // A live deletion leaves a buildable vacancy, not a reshuffled skyline.
    while(rings<(previous?.rings||0)) expand();
    const free=new Map();
    function offer(block) {
      for(const lot of lots(block)) free.set(key(lot),lot);
    }
    for(const block of blocks) if(block.code!=='.') offer(block);
    function occupy(b,lot) {
      Object.assign(b,lot);
      free.delete(key(lot));
      plots.set(b.id,lot);
    }
    function zone(block,small) {
      block.code=small?'L':'P';
      occupied.set(key(block),block);
      offer(block);
    }
    for(const b of land) {
      const old=previous?.plots.get(b.id);
      if(!old || old.size!==b.size) continue;
      if(!free.has(key(old))) {
        const block=grid.find(q=>q.edge && q.code==='.' &&
          Math.abs(q.x-old.x)<10 && Math.abs(q.z-old.z)<10);
        if(block) zone(block,b.size===10);
      }
      if(free.has(key(old))) occupy(b,free.get(key(old)));
    }
    for(const b of land) {
      if(!plots.has(b.id) && free.has(key(b))) occupy(b,free.get(key(b)));
    }
    for(const b of land) {
      if(plots.has(b.id)) continue;
      const center=centers.get(b.type)||{x:0,z:0,n:1};
      const distance=p=>Math.hypot(p.x-center.x/center.n,p.z-center.z/center.n);
      const closest=items=>items.reduce((a,p)=>!a||distance(p)<distance(a)?p:a,null);
      const vacant=()=>closest([...free.values()].filter(l=>l.size===b.size));
      let lot=vacant();
      if(!lot) {
        const available=()=>closest(grid.filter(q=>q.edge&&q.code==='.'));
        if(!available()) expand();
        zone(available(),b.size===10);
        lot=vacant();
      }
      occupy(b,lot);
    }
    const half=HALF+rings*PITCH;
    const scale=(half+2.15)/(HALF+2.15);
    for(const ship of buildings.filter(b=>b.kind==='ship')) {
      ship.x=(ship.x-6.4)*scale+6.4;
      ship.z*=scale;
    }
    return {slots,blocks:occupied,plots,grid,rings,half,scale};
  }
  return {index,reserve,finish};
}
