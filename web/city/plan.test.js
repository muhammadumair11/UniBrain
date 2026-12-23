import test from 'node:test';
import assert from 'node:assert/strict';

const rows = (type,n) => Array.from({length:n},(_,i)=>({type,path:type+i,title:'Same title'}));
const graph = {
  schema_version:1, today:'2026-12-21',
  records:[...rows('project',1), ...rows('person',63), ...rows('opportunity',143),
    ...rows('idea',1), ...rows('custom',1), ...rows('task',1), ...rows('goal',1), ...rows('journal',2).map((r,i)=>({...r,created:(2020+i)+'-01-10'}))],
  links:rows('opportunity',143).map(r=>({src:'project0',dst:r.path})),
};

const {project} = await import('./vault.js');
const {plan} = await import('./plan.js');
const city = plan(graph);

test('path identity, directed links and duplicate titles',()=>{
  const [a,b]=project({...graph,records:rows('note',2),links:[
    {src:'note1',dst:'note0'}, {src:'note1',dst:'missing'}
  ]});
  assert.deepEqual(b.links,[a.id]);
  assert.equal(a.edges[0].out,false);
  assert.equal(b.edges[0].other,a);
  assert.throws(()=>project({...graph,records:[graph.records[0],graph.records[0]]}), /Duplicate/);
  assert.deepEqual(project({...graph,records:[]}),[]);
});

const at = p => new Map(p.buildings.map(b=>[b.id,[b.x,b.z,b.ry,b.kind,b.seed].join()]));
const moved = (before,after) => { const next=at(after); return [...at(before)].filter(([id,place])=>next.has(id) && next.get(id)!==place).length; };
const kinds = ['project','person','organization','area','source','decision','prediction','task','idea','note','journal'];
const vault = n => ({schema_version:1,today:'2026-12-21',links:[],records:Array.from({length:n},(_,i)=>({
  type:kinds[(Math.imul(i+1,2654435761)>>>8)%kinds.length],path:'folder '+i%5+'/'+(i*7919%n)+'.md',title:'Record '+i,
  created:new Date(Date.UTC(2020,0,1+i)).toISOString().slice(0,10)}))});

test('every record has a reachable address, including overflow and unknown types',()=>{
  assert.equal(city.districts.reduce((sum,d)=>sum+d.n,0),city.records.length);
  assert.equal(city.home.size,city.records.length);
  for (const r of city.records) {
    const {b,floor}=city.home.get(r.id);
    assert.ok(b.rec===r || b.floors[floor].items.includes(r), r.path);
  }
  for (const b of city.buildings) for(const f of b.floors) assert.ok(f.items.length<=80);
  const projectBuilding=city.home.get('note:project0').b;
  assert.equal(new Set(projectBuilding.floors.flatMap(f=>f.items).filter(r=>r.type==='opportunity')).size,143);
});

test('odd records still make a city that can be built',async()=>{
  const {prepare}=await import('./prepare.js');
  const make=(type,n,more)=>Array.from({length:n},(_,i)=>({type,path:`${type}/${i}.md`,title:type+i,...more}));
  const build=records=>prepare({graph:{schema_version:1,today:'2026-12-21',links:[],records}},new Set());
  // Six ships hold twelve opportunities each. The next one opens on land.
  assert.equal(build(make('opportunity',73)).buildings.filter(b=>b.code==='W').length,7);
  for(const status of ['constructor','__proto__']) build([...make('task',1,{status}),...make('source',1,{status})]);
  const months=build(make('journal',1,{details:{date:'2026-13-01'}})).buildings;
  assert.ok(months.some(b=>b.title==='Undated days'));
  const notes=(folder,n)=>Array.from({length:n},(_,i)=>({type:'note',path:`${folder}/${i}.md`,title:'n'+i}));
  const {buildings}=build([...notes('Notes',73),...notes('Notes-2',2)]);
  assert.equal(new Set(buildings.map(b=>b.id)).size,buildings.length);
});

test('an undated record goes after the dated ones, so it moves nothing either',()=>{
  const graph=vault(400), before=plan(graph);
  assert.equal(moved(before,plan({...graph,records:[...graph.records,{type:'person',path:'!undated.md',title:'New'}]})),0);
});

test('the same vault always grows the same city, whatever order it is read in',()=>{
  const graph=vault(400);
  assert.deepEqual(at(plan(graph)),at(plan({...graph,records:graph.records.toReversed()})));
});

test('a new record of any type never moves an existing building',()=>{
  for (const n of [3,60,400,1500]) {
    const graph=vault(n), before=plan(graph);
    for (const type of [...kinds,'opportunity','capture','custom']) for (const path of ['!first.md','zzz last.md']) {
      const after=plan({...graph,records:[{type,path,title:'New',created:'2026-12-21'},...graph.records]});
      assert.equal(moved(before,after),0,type+' '+path+' at '+n);
      assert.equal(after.home.size,n+1);
    }
  }
});

test('removing a record leaves nearly all of the city where it was',()=>{
  const graph=vault(1000), before=plan(graph);
  let total=0;
  for (let i=0;i<20;i++) total+=moved(before,plan({...graph,records:graph.records.filter((_,j)=>j!==i*47)}));
  assert.ok(total/20 < before.buildings.length*.08, total/20+' of '+before.buildings.length);
});

test('creation order comes from the record id when it has one',()=>{
  const id=ms=>{let s='';for(let i=0;i<10;i++){s='0123456789ABCDEFGHJKMNPQRSTVWXYZ'[ms%32]+s;ms=Math.floor(ms/32);}return s+'0'.repeat(16);};
  const [r]=project({schema_version:1,links:[],records:[{path:'a',type:'note',id:id(1798000000000),created:'2020-01-01'}]});
  assert.equal(r.born,1798000000000);
});

test('large expansions have distinct lots, green edges and connected roads',async()=>{
  const {route}=await import('./layout.js');
  const next=plan(vault(2500)), {rings,grid,half}=next.growth;
  assert.ok(rings>0);
  assert.equal(grid.length,(8+2*rings)**2);
  assert.equal(new Set(grid.map(b=>b.x+','+b.z)).size,grid.length);
  assert.equal(new Set(next.buildings.map(b=>b.x+','+b.z)).size,next.buildings.length);
  for(const b of next.buildings) assert.ok(Math.max(Math.abs(b.x),Math.abs(b.z))+b.size/2<=half);
  const homes=next.buildings.filter(b=>b.rec);
  const path=route(homes[3],homes.at(-1),rings);
  for(let i=1;i<path.length;i++) {
    const [x,z]=path[i], [u,v]=path[i-1];
    assert.ok(x===u || z===v);
    assert.ok(Math.abs(x)<=half && Math.abs(z)<=half);
  }
});

test('note text keeps its meaning: titled code, list numbers and links',async()=>{
  // Just enough of a document for the renderer, which only builds nodes.
  class Node { constructor(tag){this.tag=tag;this.childNodes=[];this.dataset={};this.style={};} append(...n){this.childNodes.push(...n);} setAttribute(k,v){this[k]=v;}
    get textContent(){return this.text ?? this.childNodes.map(c=>c.textContent ?? c).join('');} set textContent(t){this.text=t;} }
  globalThis.document={createElement:t=>new Node(t),createTextNode:t=>({textContent:t}),createDocumentFragment:()=>new Node('#')};
  const {renderMarkdown}=await import('./markdown.js');
  const all=n=>[n,...(n.childNodes||[]).flatMap(all)];
  const target={path:'Notes/Soil.md'};
  const nodes=all(renderMarkdown('```python title="a.py"\nx = 1\n```\n\nAfter\n\n5. five\n6. six\n\n[[Soil]] [[Gone]] [file](Soil.md)',
    {resolve:n=>n==='Soil'?target:null,file:u=>u==='Soil.md'?target:null}).fragment);
  const quoted=all(renderMarkdown('- outside\n\n> [!note] Plan\n> - inside\n>   - deeper\n\n[x](#100%)').fragment);
  assert.deepEqual(quoted.filter(n=>n.tag==='li').map(n=>n.childNodes[0].textContent),['outside','inside','deeper']);
  assert.equal(nodes.find(n=>n.tag==='code').textContent,'x = 1');
  assert.ok(nodes.some(n=>n.tag==='p' && n.textContent==='After'));
  assert.equal(nodes.find(n=>n.tag==='ol').start,5);
  assert.deepEqual(nodes.filter(n=>/mdWiki/.test(n.className)).map(n=>[n.textContent,n.tag]),[['Soil','button'],['Gone','span'],['file','button']]);
});

test('synapses join each linked pair of buildings once',()=>{
  const graph={...vault(60)};
  graph.links=[{src:graph.records[0].path,dst:graph.records[1].path},{src:graph.records[1].path,dst:graph.records[0].path}];
  const {synapses}=plan(graph);
  assert.equal(synapses.length,1);
  assert.equal(synapses[0].n,1);
});

test('frame pacing follows interaction and returns to ambient rates without drift',async()=>{
  const {FramePacer}=await import('./pacing.js');
  for(const hz of [60,90,120,144]){
    for(const [reading,target] of [[false,60],[true,30]]){
      const pace=new FramePacer();
      let draws=0;
      for(let i=0;i<hz*10;i++) if(pace.due(i*1000/hz,false,reading,false)) draws++;
      assert.equal(draws,target*10);
      assert.equal(pace.due(10001,true,reading,true),true);
      assert.equal(pace.due(10002,false,reading,true),false);
      pace.wake(10003);
      assert.equal(pace.due(10004,false,reading,true),true);
      assert.equal(pace.due(10500,false,reading,true),false);
    }
  }
});

test('an uneven display still gets every frame it can show',async()=>{
  const {FramePacer}=await import('./pacing.js');
  const pace=new FramePacer();
  let draws=0;
  for(let i=0;i<600;i++) if(pace.due(i*1000/60+(i%2?-1.5:1.5),false,false,false)) draws++;
  assert.ok(draws>=598,String(draws));
});

test('steering has weight, keeps what it owes and gives at the edge',async()=>{
  const {Glide,springBack}=await import('./steer.js');
  const g=new Glide();
  assert.equal(g.moving,false);
  g.push.ahead=1;
  const first=g.step(1/60).ahead;
  let last=0; for(let i=0;i<60;i++) last=g.step(1/60).ahead;
  assert.ok(first>0 && last>first*4);
  g.push.ahead=0;
  assert.ok(g.step(1/60).ahead>last*.8,'glides on when let go');
  for(let i=0;i<240;i++) g.step(1/60);
  assert.equal(g.moving,false);
  for(const hz of [30,60,144]) {
    g.owed.zoom=.5;
    let sum=0; for(let i=0;i<hz*2;i++) sum+=g.step(1/hz).zoom;
    assert.ok(Math.abs(sum-.5)<1e-6,'the same distance at '+hz);
  }
  assert.equal(springBack(90,100,.016),90);
  let x=-140; for(let i=0;i<180;i++) x=springBack(x,100,1/60);
  assert.equal(x,-100);
});

test('spatial picking retains every intersected building bound', async()=>{
  const {Box3,Ray,Vector3}=await import('three');
  const {buildingIndex}=await import('./spatial.js');
  const buildings=city.buildings.map(b=>({...b,box:new Box3().setFromCenterAndSize(
    new Vector3(b.x,9,b.z),new Vector3(b.size,18,b.size))}));
  const search=buildingIndex(buildings);
  for(const b of buildings){
    const origin=new Vector3(90,150,100);
    const ray=new Ray(origin,b.box.getCenter(new Vector3()).sub(origin).normalize());
    const hits=buildings.filter(o=>ray.intersectsBox(o.box));
    assert.deepEqual(search(ray).map(o=>o.id).sort(),hits.map(o=>o.id).sort());
  }
});

test('nearby traffic gives the same right of way as an exhaustive search',async()=>{
  const {TrafficIndex}=await import('./spatial.js');
  const cars=Array.from({length:150},(_,i)=>({
    pos:{x:i%19-9,z:i%7-3},hx:Math.cos(i),hz:Math.sin(i)
  }));
  const index=new TrafficIndex();
  for(let t=0;t<6;t++){
    index.update(cars);
    const expected=cars.map((c,i)=>cars.some((o,j)=>{
      const x=o.pos.x-c.pos.x,z=o.pos.z-c.pos.z,ahead=x*c.hx+z*c.hz;
      return i!==j && ahead>=0 && ahead<=5.4 && Math.abs(x*c.hz-z*c.hx)<=1 &&
        o.hx*c.hx+o.hz*c.hz>=.5 && (ahead>.05||j<i);
    }));
    assert.deepEqual(cars.map(c=>c.hold),expected);
    for(const c of cars){ c.pos.x+=c.hx; c.pos.z+=c.hz; }
  }
});
