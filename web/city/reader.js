

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.textContent = text;
  return node;
}
function row(r,caption,open) {
  const b = element('button', r.title, 'edgeButton');
  b.append(element('small', caption));
  b.onclick = () => open(r);
  return b;
}
export function directory(open,records,connections) {
  const $ = id => document.getElementById(id);
  $('count').textContent = records.length+(records.length===1?' record':' records')+' · '+connections+(connections===1?' link':' links');
  $('how').textContent = records.length ? 'Click a building, drag to move, scroll to zoom.' : 'Waiting for visible records.';
  $('refresh').onclick = () => location.reload();
  const dialog = $('library'), query = $('query'), kind = $('kind'), shelf = $('shelf');
  const filter=kind.value;
  kind.replaceChildren(new Option('All types',''));
  for(const type of [...new Set(records.map(r=>r.type))].sort()) kind.add(new Option(type,type));
  kind.value=filter; if(kind.selectedIndex<0) kind.selectedIndex=0;
  function search(){
    const terms=query.value.trim().toLowerCase().split(/\s+/);
    const matches=records.filter(r=>(!kind.value||r.type===kind.value)&&terms.every(w=>
      (r.path+' '+r.title+' '+r.tags.join(' ')).toLowerCase().includes(w)));
    shelf.replaceChildren(element('small',matches.length+' visible records'));
    shelf.scrollTop=0;
    for (const r of matches) shelf.append(row(r,r.type+' · '+r.path,()=>{dialog.close();open(r);}));
  }
  if(dialog.open) { const offset=shelf.scrollTop; search(); shelf.scrollTop=offset; } else shelf.replaceChildren();
  query.oninput=kind.onchange=search;
  dialog.onkeydown=e=>e.stopPropagation();
  $('dismiss').onclick=()=>dialog.close();
  $('directory').onclick=()=>{search();dialog.showModal();query.focus();};
}
export function reader(r, open) {
  if (!r?.path) return '';
  const box=element('div','','sourceRead');
  box.append(element('small',r.path));
  const source=element('details','');
  source.append(element('summary','Read original record'));
  box.append(source);
  let loading=false;
  source.ontoggle=async()=>{
    if(!source.open||loading)return;
    loading=true;
    const body=element('div','Loading…');
    source.append(body);
    try {
      const reply=await fetch('record?path='+encodeURIComponent(r.path),{cache:'no-store'});
      if(!reply.ok)throw Error();
      const data=await reply.json();
      if(data.path!==r.path)throw Error();
      if(!body.isConnected)return;
      body.replaceChildren();
      for(const [field,value] of Object.entries(data.properties||{})){
        if(['id','title','type','sensitivity','use_limits'].includes(field)||value==null||value==='')continue;
        body.append(element('strong',field.replaceAll('_',' ')),
          element('pre',typeof value==='object'?JSON.stringify(value,null,2):String(value)));
      }
      body.append(element('p',data.text||'No written sections.'));
    }catch{
      body.textContent='Record unavailable. Refresh to check the current vault.';
    }
  };
  if(r.edges.length){
    const links=element('details','');
    links.append(element('summary',r.edges.length+' recorded links'));
    for(const {out,edge,other} of r.edges){
      const caption=[out?'→':'←',edge.relation,edge.field,edge.heading,edge.line?'line '+edge.line:''].filter(Boolean).join(' · ');
      links.append(row(other,caption,open));
    }
    box.append(links);
  }
  return box;
}
