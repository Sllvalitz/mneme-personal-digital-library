/* Menu, abertura de obra e atualização do estado */
function setNav(open){document.body.classList.toggle("navopen",open);const b=$("#menu-toggle");if(b)b.setAttribute("aria-expanded",String(open));$("#tab-more")?.setAttribute("aria-expanded",String(open));const k=$("#nav-backdrop");if(k)k.hidden=!open}
$("#menu-toggle").onclick=()=>setNav(!document.body.classList.contains("navopen"));$("#nav-backdrop").onclick=()=>setNav(false);$("#brand-home").onclick=async e=>{e.preventDefault();setNav(false);if(!$("#leitor").hidden)await closeReader();nav("library")};$("#sidefoot-btn").onclick=()=>nav("downloads");document.addEventListener("keydown",e=>{if(e.key==="Escape"){setNav(false);document.querySelectorAll(".popmenu").forEach(p=>p.hidden=true)}});document.addEventListener("click",()=>document.querySelectorAll(".popmenu").forEach(p=>p.hidden=true));mqMobile.addEventListener&&mqMobile.addEventListener("change",()=>{if(page==="detail")renderChapters()});document.querySelectorAll(".guidetoc a").forEach(a=>a.onclick=e=>{e.preventDefault();const t=document.getElementById(a.getAttribute("href").slice(1));if(t){t.open=true;t.scrollIntoView({behavior:"smooth",block:"start"})}});window.addEventListener("resize",()=>{if(innerWidth>900)setNav(false)});
$("#sheet-close").onclick=()=>setNav(false);
$("#tab-more").onclick=()=>setNav(!document.body.classList.contains("navopen"));
async function openWork(i){const prevSel=selected;selected=i;try{const _o=state?.obras?.find(x=>x.i===i);if(prevSel!==i||!uiKey)loadChapterUi(_o?.nome||String(i));chapters=await api("/api/obra/"+i);metadata=await api("/api/metadados/"+i).catch(()=>null);nav("detail");renderDetail();detailSig=detailSignature()}catch(e){toast(e.message)}}
async function startDownload(extra){try{await api("/api/fila/adicionar",{obra:selected,...extra});toast("Tarefa adicionada à fila.");await renderQueue();await refresh()}catch(e){toast(e.message)}}
function startRange(){const a=$("#range-start").value,b=$("#range-end").value;if(!a||!b)return toast("Informe o capítulo inicial e final.");if(Number(a)>Number(b))return toast("O capítulo inicial deve ser menor ou igual ao final.");startDownload({inicio:a,fim:b})}
async function refresh(){try{state=await api("/api/estado");renderState();if((state.rodando||state.fila_ativa)&&!pollTimer)ensurePoll()}catch(e){toast(e.message)}}
function renderState(){
  if(!state)return;
  const blocks=activeBlocks();const b=blocks[0]||{};
  $("#blockbanner").hidden=!b.ativo;
  const sf=$("#sidefoot-btn");
  sf.classList.toggle("is-blocked",!!b.ativo);
  sf.classList.toggle("is-busy",!b.ativo&&!!(state.rodando||state.fila_ativa));
  $("#side-status span:last-child").textContent=b.ativo?"Acesso bloqueado":(state.rodando||state.fila_ativa?"Downloads":"Biblioteca local");
  $("#side-sub").textContent=b.ativo?(b.reason||"Download suspenso"):state.rodando?"Download em andamento":(state.fila_ativa?"Fila ativa":"Pronto");
  const dlBadge=$("#nav-dl-badge"),tabBadge=$("#tab-dl-badge");
  if(dlBadge){
    if(b.ativo){dlBadge.hidden=false;dlBadge.textContent="!"}
    else if(state.rodando||state.fila_ativa){dlBadge.hidden=false;dlBadge.textContent="Ativo"}
    else dlBadge.hidden=true;
  }
  if(tabBadge&&dlBadge){tabBadge.hidden=dlBadge.hidden;tabBadge.textContent=dlBadge.textContent}
  const obs=state.obras||[];
  const errCount=obs.filter(o=>o.erro).length;
  const errBadge=$("#nav-err-badge");
  if(errBadge){errBadge.hidden=!errCount;errBadge.textContent=fmt(errCount)}
  if(b.ativo)$("#blocktext").textContent=(blocks.length>1?"("+blocks.length+" fontes bloqueadas) ":"")+(b.nome?b.nome+" — ":"")+[b.http_status?"HTTP "+b.http_status:null,b.blocked_at_utc?"desde "+new Date(b.blocked_at_utc).toLocaleString("pt-BR"):null,b.reason].filter(Boolean).join(" · ");
  const total=obs.reduce((a,o)=>a+(o.total||0),0),local=obs.reduce((a,o)=>a+(o.local??o.ok??0),0);
  const stBox=$("#stats");if(stBox)stBox.replaceChildren(stat("Obras",fmt(obs.length),"no catálogo"),stat("Capítulos locais",fmt(local),"com conteúdo salvo"),stat("Capítulos no catálogo",fmt(total),"total conhecido"),stat("Pendências",fmt(Math.max(0,total-local)),"sem cópia local"));
  renderLibrary();
  const _s=detailSignature();
  if(selected!==null&&page==="detail"&&_s!==detailSig){detailSig=_s;refreshDetailChapters()}
}
