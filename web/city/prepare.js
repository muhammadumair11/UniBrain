import * as T from 'three';
import {solid,meshes} from './light.js';
import {plan} from './plan.js';
import {Kit,rng} from './kit.js';
import * as Sc from './scenery.js';
import * as L from './layout.js';
import {kinds as a} from './ext-a.js';
import {kinds as b} from './ext-b.js';
import {pack,packScene} from './geometry.js';

const kinds={...a,...b};
const gw = rng(23), shine = (k, lit) => k.panes.forEach(p => p.setAttribute('glow', new T.BufferAttribute(new Float32Array(p.attributes.position.count).fill(lit ? 1 : gw() < .34 ? .3 : 0), 1)));

export function prepare({graph,previous,models,streetKey},buffers) {
  const P=plan(graph,previous);
  if(!previous) {
    P.landscape=packScene([Sc.land(),Sc.streetLife([],0,true)],buffers);
    P.parks=packScene([Sc.parks()],buffers);
  }
  P.streetKey=P.growth.grid.map(b=>b.code).join('');
  if(P.streetKey!==streetKey) {
    const {grid,rings}=P.growth;
    P.streets=packScene([Sc.citySurface(P.growth),Sc.streetLife(grid,rings)],buffers);
  }
  for(const b of P.buildings) b.modelKey=JSON.stringify([b.x,b.z,b.kind,b.spec,b.lit]);
  if(models?.size===P.buildings.length && P.buildings.every(b=>models.get(b.id)===b.modelKey)) return P;
  const grounds=new Kit, flowers=new Map();
  for(const b of P.buildings) {
    const m=kinds[b.kind](b.spec),n=b.floors.length,k=new Kit;
    b.lift=m.lift||0;
    grounds.at(b.x,0,b.z,b.ry,k=>m.base?.(k));
    if(models?.get(b.id)===b.modelKey) continue;
    k.at(b.x, 0, b.z, b.ry, k => { for (let f = 0; f < n; f++) k.at(0, b.lift + f * m.floorH, 0, 0, k => m.level(k, f, n)); k.at(0, b.lift + n * m.floorH, 0, 0, k => m.roof(k, n)); });
    shine(k,b.lit);
    const shell=k.build();
    b.geometry=[pack(shell.solid,buffers),pack(shell.glass,buffers)];
  }
  const gr = rng(11), leaf = ['#6fae55', '#8cc063', '#4f9a63', '#f0a3b4', '#e8b04a'];
const occupied=new Set(P.buildings.map(b=>b.x+','+b.z));
for (const l of P.growth.grid.filter(b => L.SMALL.has(b.code)).flatMap(L.lots)) if (!occupied.has(l.x+','+l.z)) grounds.at(l.x, 0, l.z, l.ry, k => { k.box(8.4, .16, 8.4, '#9cc870'); k.box(1.3, .2, 8.4, '#ecd9b2'); k.box(8.4, .2, 1.3, '#ecd9b2'); k.cyl(1.5, 1.6, .24, '#ecd9b2', 0, 0, 0, 16); k.cyl(.7, .8, .8, '#d8d6d0', 0, .2, 0, 10); for (const [x, z] of [[-2.7, -2.7], [2.7, -2.7], [-2.7, 2.7], [2.7, 2.7]]) { const h = 1 + gr() * .8, s = .95 + gr() * .5; k.cyl(.14, .18, h, '#7a4a30', x, .1, z, 6); k.ball(s, gr.pick(leaf), x, h, z, 1, 1.15, 1, 8); for (let i = 0; i < 4; i++) {
      const color=gr.pick(['#ffcf4d', '#ee8fa0', '#ffffff', '#e07b4c']);
      const x0=x+(gr()-.5)*2.4, z0=z+(gr()-.5)*2.4;
      const matrix=k.m.clone().multiply(new T.Matrix4().makeTranslation(x0,0,z0));
      if(!flowers.has(color)) flowers.set(color,[]);
      flowers.get(color).push(matrix);
    } } });

  // Group identical flower meshes by their original colour and shading.
  const gardens=new T.Group();
  for(const [color,matrices] of flowers) {
    const kit=new Kit();
    kit.ball(.2,color,0,.16,0,1,1,1,6);
    const mesh=new T.InstancedMesh(kit.build().solid,solid,matrices.length);
    matrices.forEach((m,i)=>mesh.setMatrixAt(i,m));
    mesh.castShadow=mesh.receiveShadow=true;
    gardens.add(mesh);
  }
  P.grounds=packScene([meshes(grounds),gardens],buffers);
  return P;
}
