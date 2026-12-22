import {watch} from './live.js';

const data = document.getElementById('vault-data');
const graph = JSON.parse(data.textContent);
data.remove();
let update;
async function show(next,delta) {
  if(update) return update(next,delta);
  const wait=document.getElementById('wait');
  if(!next.records.length) {
    wait.textContent='No visible records yet. City will open automatically when your first record arrives.';
    const link=document.querySelector('#top a').cloneNode(true);
    wait.append(link);
    return;
  }
  const {start}=await import('./main.js');
  update=await start(next);
}
await show(graph);
watch(graph,show);
