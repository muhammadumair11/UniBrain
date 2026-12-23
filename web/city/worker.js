import {prepare} from './prepare.js';

self.onmessage=({data})=>{
  const buffers=new Set();
  const city=prepare(data,buffers);
  self.postMessage(city,[...buffers]);
};
