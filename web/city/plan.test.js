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

test('frame pacing follows interaction and returns to ambient rates without drift',async()=>{
  const {FramePacer}=await import('./pacing.js');
  for(const hz of [60,90,120,144]){
    for(const [reading,target] of [[false,30],[true,20]]){
      const pace=new FramePacer();
      let draws=0;
      for(let i=0;i<hz*10;i++) if(pace.due(i*1000/hz,false,reading,false)) draws++;
      assert.equal(draws,target*10);
      assert.equal(pace.due(10001,true,reading,true),true);
      assert.equal(pace.due(10002,false,reading,true),false);
      pace.wake(10003);
      assert.equal(pace.due(10004,false,reading,true),true);
      assert.equal(pace.due(10300,false,reading,true),false);
    }
  }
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
