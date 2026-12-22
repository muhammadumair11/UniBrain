// Shared renderer, light and materials, so every part is judged in the light it will really be seen in.
import * as T from 'three';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
export const solid = new T.MeshStandardMaterial({ vertexColors: true, roughness: .82, metalness: 0, envMapIntensity: .55 });
export const glass = new T.MeshStandardMaterial({ vertexColors: true, roughness: .12, metalness: .35, envMapIntensity: 1.1 });
export const glassLit = new T.MeshStandardMaterial({ vertexColors: true, roughness: .3, metalness: 0, envMapIntensity: .8, emissive: '#ffb53d', emissiveIntensity: 0 });
export function stage(canvas) {
  const R = new T.WebGLRenderer({ antialias: true, canvas }); R.setPixelRatio(Math.min(devicePixelRatio, 2)); R.shadowMap.enabled = true; R.shadowMap.type = T.PCFShadowMap; R.toneMapping = T.NeutralToneMapping; R.toneMappingExposure = 1;
  const S = new T.Scene; const p = new T.PMREMGenerator(R); S.environment = p.fromScene(new RoomEnvironment, .04).texture;
  const hemi = new T.HemisphereLight, sun = new T.DirectionalLight; sun.castShadow = true; sun.shadow.mapSize.set(4096, 4096); sun.shadow.bias = -.0004; sun.shadow.normalBias = .06; S.add(hemi, sun, sun.target); S.fog = new T.Fog('#fff', 400, 900); S.background = new T.Color;
  const mix = (a, b, k) => new T.Color(a).lerp(new T.Color(b), k);
  /** night: 0 = warm afternoon, 1 = blue night */
  const time = n => { S.background.copy(mix('#a9d8e6', '#0a1738', n)); S.fog.color.copy(S.background); hemi.color.copy(mix('#dcecff', '#4a6cd0', n)); hemi.groundColor.copy(mix('#b98f6c', '#131c45', n)); hemi.intensity = .95 - n * .45; sun.color.copy(mix('#ffd9a0', '#7fa2ff', n)); sun.intensity = 2.7 - n * 1.95; S.environmentIntensity = .42 - n * .33; glassLit.emissiveIntensity = n * 1.5; };
  sun.position.set(-80, 88, 62); time(0);
  const span = r => { Object.assign(sun.shadow.camera, { left: -r, right: r, top: r, bottom: -r, near: 1, far: 420 }); sun.shadow.camera.updateProjectionMatrix(); }; span(30);
  return { R, S, sun, hemi, time, span };
}
export function meshes(k, { lit = false } = {}) { const { solid: s, glass: g } = k.build(), o = new T.Group; if (s) { const m = new T.Mesh(s, solid); m.castShadow = m.receiveShadow = true; o.add(m); } if (g) { const m = new T.Mesh(g, lit ? glassLit : glass); m.receiveShadow = true; o.add(m); } return o; }
