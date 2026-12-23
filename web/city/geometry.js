import * as T from 'three';
import {solid,glass,glassLit} from './light.js';

// Only static, identity-transform Kit output crosses the worker boundary.
// Preserve the exact typed arrays, normalized colours and per-window glow.
const materials = [solid,glass,glassLit];
export function pack(geometry, buffers) {
  if (!geometry) return null;
  if (geometry.index) throw Error('Expected non-indexed city geometry');
  const attributes = {};
  for (const [name,a] of Object.entries(geometry.attributes)) {
    attributes[name]=[a.array,a.itemSize,a.normalized];
    buffers.add(a.array.buffer);
  }
  return attributes;
}

export function unpack(attributes) {
  if (!attributes) return null;
  const geometry = new T.BufferGeometry();
  for(const [name,args] of Object.entries(attributes)) {
    const attribute=new T.BufferAttribute(...args);
    // Picking only needs positions. The rest lives on the GPU once it has been sent there.
    if(name!=='position') attribute.onUpload(function() { this.array=null; });
    geometry.setAttribute(name,attribute);
  }
  return geometry;
}

/** Let a mesh be picked by its positions alone, since its other data is only on the GPU. */
export function pickable(mesh) {
  const shape=new T.BufferGeometry().setAttribute('position',mesh.geometry.attributes.position);
  mesh.raycast=(ray,hits)=>{
    const drawn=mesh.geometry;
    mesh.geometry=shape;
    T.Mesh.prototype.raycast.call(mesh,ray,hits);
    mesh.geometry=drawn;
  };
}

export function packScene(groups,buffers) {
  return groups.flatMap(group=>group.children.map(mesh=>{
    const material=materials.indexOf(mesh.material);
    if(material<0) throw Error('Unknown city material');
    const matrix=mesh.instanceMatrix?.array, colors=mesh.instanceColor?.array;
    if(matrix) buffers.add(matrix.buffer);
    if(colors) buffers.add(colors.buffer);
    return {geometry:pack(mesh.geometry,buffers), material, matrix, colors,
      cast:mesh.castShadow,receive:mesh.receiveShadow};
  }));
}

export function unpackScene(parts) {
  const group=new T.Group();
  for(const part of parts) {
    const geometry=unpack(part.geometry), material=materials[part.material];
    const mesh=part.matrix ? new T.InstancedMesh(geometry,material,part.matrix.length/16)
      : new T.Mesh(geometry,material);
    if(part.matrix) mesh.instanceMatrix.array.set(part.matrix);
    if(part.colors) mesh.instanceColor=new T.InstancedBufferAttribute(part.colors,3);
    mesh.castShadow=part.cast;
    mesh.receiveShadow=part.receive;
    group.add(mesh);
  }
  return group;
}
