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

test('every record has a reachable address, including overflow and unknown types',()=>{
  assert.equal(city.districts.reduce((sum,d)=>sum+d.n,0),city.records.length);
  for (const r of city.records) {
    const {b,floor}=city.home.get(r.id);
    assert.ok(b.rec===r || b.floors[floor].items.includes(r), r.path);
  }
  for (const b of city.buildings) for(const f of b.floors) assert.ok(f.items.length<=80);
  const projectBuilding=city.home.get(city.records[0].id).b;
  assert.equal(new Set(projectBuilding.floors.flatMap(f=>f.items).filter(r=>r.type==='opportunity')).size,143);
});

test('growth reuses vacant sites and keeps surviving addresses across edits',()=>{
  const graph={schema_version:1,records:rows('project',9),links:[],today:'2026-12-21'};
  const first=plan(graph);
  const at=(p,path)=>{const {x,z}=p.home.get('note:'+path).b;return [x,z]};
  assert.equal(first.growth.rings,0);
  graph.records.reverse();
  graph.records.splice(4,1);
  graph.records.unshift({type:'project',path:'another'});
  graph.links.push({src:'project8',dst:'project2'});
  const next=plan(graph,first.growth);
  for(const r of graph.records.slice(1)) assert.deepEqual(at(first,r.path),at(next,r.path));
  assert.deepEqual(at(first,'project4'),at(next,'another'));
  assert.equal(next.trips.length,1);
});

test('large expansions stay compact with distinct lots and connected roads',async()=>{
  const {route}=await import('./layout.js');
  const next=plan({...graph,records:[...rows('project',130),...rows('note',250),...rows('person',121)]});
  const {rings,grid,half}=next.growth;
  assert.ok(rings>0 && rings<=4);
  assert.equal(grid.length,(8+2*rings)**2);
  assert.equal(new Set(grid.map(b=>b.x+','+b.z)).size,grid.length);
  for(const b of next.buildings) {
    assert.ok(Math.max(Math.abs(b.x),Math.abs(b.z))+b.size/2<=half);
  }
  assert.equal(new Set(next.buildings.map(b=>b.x+','+b.z)).size,next.buildings.length);
  const a=next.home.get('note:project125').b,b=next.home.get('note:project2').b;
  const path=route(a,b,rings);
  for(let i=1;i<path.length;i++) {
    const [x,z]=path[i], [u,v]=path[i-1];
    assert.ok(x===u || z===v);
    assert.ok(Math.abs(x)<=half && Math.abs(z)<=half);
  }
  assert.equal(next.home.size,501);
});
