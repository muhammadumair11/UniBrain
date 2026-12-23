import {BatchedMesh,Group} from 'three';

// Retain unique meshes and individual anchors for picking. Multi-draw lets
// the GPU submit the visible walkers together without substituting models.
export function crowd(walkers,multiDraw) {
  const group=new Group();
  const batches=[];
  if(!multiDraw || walkers.length<2) {
    for(const w of walkers) group.add(w.g);
  } else {
    const parts=new Map();
    for(const {g} of walkers) for(const mesh of g.children) {
      if(!parts.has(mesh.material)) parts.set(mesh.material,[]);
      parts.get(mesh.material).push({g,geometry:mesh.geometry});
    }
    for(const [material,entries] of parts) {
      const size=entries.reduce((sum,e)=>sum+e.geometry.attributes.position.count,0);
      const batch=new BatchedMesh(entries.length,size,0,material);
      batch.frustumCulled=false; // Only the outer bound is stale. Per-instance culling remains on.
      batch.sortObjects=false;
      for(const e of entries) e.id=batch.addInstance(batch.addGeometry(e.geometry));
      batches.push({batch,entries});
      group.add(batch);
    }
  }
  return {
    group,
    sync(){
      for(const {batch,entries} of batches) for(const e of entries) {
        e.g.updateMatrix();
        batch.setMatrixAt(e.id,e.g.matrix);
      }
    },
    dispose(){
      group.removeFromParent();
      group.clear();
      for(const {batch} of batches) batch.dispose();
    }
  };
}
