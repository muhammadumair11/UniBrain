import {Box3} from 'three';

// A balanced tree of full building bounds. Leaves still use the normal
// triangle raycast, so empty space between architectural details is clickable.
function branch(items) {
  const box=new Box3();
  for(const b of items) box.union(b.box);
  if(items.length<=6) return {box,items};
  const axis=box.max.x-box.min.x > box.max.z-box.min.z ? 'x':'z';
  items.sort((a,b)=>a[axis]-b[axis]);
  const mid=items.length>>1;
  return {box,left:branch(items.slice(0,mid)),right:branch(items.slice(mid))};
}

export function buildingIndex(buildings) {
  const root=branch(buildings.slice());
  const candidates=[];
  function visit(node, ray) {
    if(!ray.intersectsBox(node.box)) return;
    if(node.items) {
      for(const b of node.items) if(ray.intersectsBox(b.box)) candidates.push(b);
    } else {
      visit(node.left,ray);
      visit(node.right,ray);
    }
  }
  return ray=>{
    candidates.length=0;
    if(buildings.length) visit(root,ray);
    return candidates;
  };
}

// The collision test reaches 5.4 units forward and 1 unit sideways.
// A six-unit grid therefore needs only its own cell and eight neighbours.
const cell=(x,z)=>x*1048576+z;
export class TrafficIndex {
  heads=new Map();
  update(cars) {
    this.heads.clear();
    for(let i=0;i<cars.length;i++){
      const c=cars[i];
      c.hold=false;
      if(c.hx===undefined) continue;
      c.order=i;
      c.cx=Math.floor(c.pos.x/6);
      c.cz=Math.floor(c.pos.z/6);
      const key=cell(c.cx,c.cz);
      c.nextCar=this.heads.get(key);
      this.heads.set(key,c);
    }
    for(const c of cars) if(c.hx!==undefined) c.hold=this.blocked(c);
  }
  blocked(c) {
    for(let i=c.cx-1;i<=c.cx+1;i++) for(let j=c.cz-1;j<=c.cz+1;j++) {
      for(let o=this.heads.get(cell(i,j));o;o=o.nextCar) {
        if(o===c) continue;
        const x=o.pos.x-c.pos.x,z=o.pos.z-c.pos.z,ahead=x*c.hx+z*c.hz;
        if(ahead<0 || ahead>5.4 || Math.abs(x*c.hz-z*c.hx)>1 || o.hx*c.hx+o.hz*c.hz<.5) continue;
        if(ahead>.05 || o.order<c.order) return true;
      }
    }
    return false;
  }
}
