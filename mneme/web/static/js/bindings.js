/* Ligação dos botões gerais */
$("#queue-refresh").onclick=renderQueue;$("#queue-start").onclick=queueStart;$("#queue-retry").onclick=queueRetry;$("#queue-clear").onclick=queueClear;

$("#add-work-open").onclick=()=>{$("#add-work-modal").hidden=false;$("#add-work-url").focus()};
$("#add-work-close").onclick=$("#add-work-cancel").onclick=()=>$("#add-work-modal").hidden=true;
$("#add-work-confirm").onclick=async()=>{const url=$("#add-work-url").value.trim();if(!url)return toast("Informe o link da obra.");const b=$("#add-work-confirm");b.disabled=true;b.textContent="Consultando…";try{const added=await api("/api/obras/adicionar",{url});$("#add-work-modal").hidden=true;$("#add-work-url").value="";toast(added.aviso||"Obra adicionada.");await refresh()}catch(e){showAddError(e)}finally{b.disabled=false;b.textContent="Consultar e adicionar"}};
if($("#status-filter"))$("#status-filter").onchange=e=>{filter=e.target.value;renderLibrary()};
if($("#sort"))$("#sort").onchange=e=>{sort=e.target.value;renderLibrary()};
document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>{viewMode=b.dataset.view;document.querySelectorAll("[data-view]").forEach(x=>x.classList.toggle("selected",x===b));renderLibrary()});
if($("#cache-clear"))$("#cache-clear").onclick=async()=>{if(!await askConfirm("Limpar cache de capas?","Limpar somente as capas em cache? Elas serão baixadas novamente quando necessário.","Limpar cache",false))return;try{const r=await api("/api/cache/capas/limpar",{});toast(r.message||"Cache de capas limpo.","ok");await refresh()}catch(e){toast(e.message,"err")}};
$("#release-open").onclick=()=>{releaseSource=activeBlocks()[0]?.fonte||"lycantoons";$("#release-modal").hidden=false;$("#release-detail").textContent=$("#blocktext").textContent};$("#release-close").onclick=$("#release-cancel").onclick=()=>$("#release-modal").hidden=true;$("#release-confirm").onclick=async()=>{try{await api("/api/liberar",{confirmacao:$("#release-input").value.trim(),fonte:releaseSource});$("#release-input").value="";$("#release-modal").hidden=true;toast("Liberação registrada.");await refresh()}catch(e){toast(e.message)}};
document.querySelectorAll(".navitem,.tab[data-page]").forEach(b=>b.onclick=()=>nav(b.dataset.page));
function launchGlobalSearch(){const q=$("#global-search").value.trim();if(q.length<2)return toast("Digite pelo menos 2 caracteres para pesquisar.");nav("explore");$("#explore-query").value=q;runExploreSearch()}
$("#global-search").addEventListener("input",()=>{if(page==="library")renderLibrary()});
$("#global-search").addEventListener("keydown",e=>{if(e.key==="Enter")launchGlobalSearch()});
