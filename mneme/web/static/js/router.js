/* Rotas pelo endereço (#/...) */
const VIEWS=["library","downloads","integrity","explore","sources","settings","guide","notices"];
function workRoute(){const o=state?.obras?.find(x=>x.i===selected);return "#/obra/"+encodeURIComponent(o?.nome||"")}
function routeFor(view){return view==="detail"?workRoute():"#/"+view}
async function applyRoute(){
  const [tipo,nome,sub,cap]=location.hash.replace(/^#\//,"").split("/");
  document.querySelectorAll(".modalback").forEach(m=>m.hidden=true);document.querySelectorAll(".errorback").forEach(m=>m.remove());$("#confirm-no").click();setNav(false);
  if(!(tipo==="obra"&&sub==="ler")&&!$("#leitor").hidden)await closeReader(true);
  if(tipo!=="obra")return nav(VIEWS.includes(tipo)?tipo:"library");
  const o=state?.obras?.find(x=>x.nome===decodeURIComponent(nome||""));
  if(!o){history.replaceState(null,"","#/library");return nav("library")}
  if(page!=="detail"||selected!==o.i)await openWork(o.i);
  if(sub==="ler"){const i=chapters.findIndex(c=>String(c.numero)===decodeURIComponent(cap||""));if(i>=0)await openReader(i)}
}
window.addEventListener("popstate",applyRoute);
