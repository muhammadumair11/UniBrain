export function changes(before,after) {
  const old = new Map(before.records.map(r=>[r.path,JSON.stringify(r)]));
  const added=[],edited=[];
  for(const r of after.records) {
    if(!old.has(r.path)) added.push(r.path);
    else if(old.get(r.path)!==JSON.stringify(r)) edited.push(r.path);
    old.delete(r.path);
  }
  const links = new Set(before.links.map(e=>JSON.stringify(e)));
  const newLinks = after.links.filter(e=>!links.delete(JSON.stringify(e)));
  const summary=[];
  if(added.length) summary.push(added.length+' added');
  if(edited.length) summary.push(edited.length+' edited');
  if(old.size) summary.push(old.size+' no longer visible');
  if(newLinks.length) summary.push('+'+newLinks.length+(newLinks.length===1?' link':' links'));
  if(links.size) summary.push('−'+links.size+(links.size===1?' link':' links'));
  return {summary,paths:[...added,...edited,...newLinks.map(e=>e.src)]};
}

// One read at a time. Hidden tabs sleep and catch up immediately on return.
export function watch(initial,apply) {
  let current=initial, timer, busy=false, delay=4000;
  const status=document.getElementById('sync');
  async function check(){
    clearTimeout(timer);
    if(busy || document.hidden) return;
    busy=true;
    try {
      const response=await fetch('city-data?version='+encodeURIComponent(current.version),{
        cache:'no-store',signal:AbortSignal.timeout(30000)
      });
      if(response.status===423 || response.status===403) {
        location.reload();
        return;
      }
      if(!response.ok) throw Error();
      const next=await response.json();
      if(next && next.version!==current.version) {
        await apply(next,changes(current,next));
        current=next;
      }
      delay=4000;
      status.textContent='Live';
      status.title='Last checked '+new Date().toLocaleTimeString();
    } catch {
      delay=Math.min(delay*2,30000);
      status.textContent='Updates paused · retrying';
    } finally {
      busy=false;
      if(!document.hidden) timer=setTimeout(check,delay);
    }
  }
  document.addEventListener('visibilitychange',check);
  timer=setTimeout(check,delay);
}
