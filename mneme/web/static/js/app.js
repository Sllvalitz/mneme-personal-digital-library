/* Resultados das fontes e inicialização (carregado por último) */
function renderExploreResults(data){
  const local=$("#explore-local"),remote=$("#explore-remote");
  local.replaceChildren();remote.replaceChildren();
  $("#explore-local-count").textContent=String((data.local_results||[]).length);
  $("#explore-remote-count").textContent=String(data.remote_candidate_count||0);
  $("#explore-note").textContent=data.note||"";
  for(const w of data.local_results||[]){
    local.append(el("article",{class:"explore-row"},
      el("img",{class:"explore-cover",src:"/capa/"+w.index,alt:"Capa de "+w.title,onerror:e=>e.currentTarget.replaceWith(el("div",{class:"explore-cover"},"▧"))}),
      el("div",{},el("h3",{},w.title),el("p",{},(w.source_name||w.source_id)+" · já cadastrada")),
      el("div",{class:"queue-actions"},webUrl(state?.obras?.[w.index]?.url)?outLink(state.obras[w.index].url,"Ver na fonte","linkbtn"):null,el("button",{onclick:()=>openWork(w.index)},"Abrir obra"))));
  }
  if(!(data.local_results||[]).length)local.append(el("div",{class:"empty compact"},"Nenhuma obra correspondente na biblioteca local."));
  for(const group of data.remote_groups||[]){
    const remoteCover=(group.candidates||[]).find(c=>c.cover_url)?.cover_url;
    const coverNode=remoteCover?el("img",{class:"explore-cover",src:remoteCover,alt:"Capa de "+group.title,loading:"lazy",referrerPolicy:"no-referrer",onerror:e=>e.currentTarget.replaceWith(el("div",{class:"explore-cover"},"▧"))}):el("div",{class:"explore-cover"},"▧");
    const box=el("article",{class:"explore-row"},coverNode,el("div",{},el("h3",{},group.title)));
    const candidates=el("div",{class:"candidate-list"});
    for(const c of group.candidates||[])candidates.append(el("div",{class:"candidate"},el("div",{},el("strong",{},c.source_name||c.source_id)),
      webUrl(c.url)?outLink(c.url,"Ver na fonte","linkbtn"):null,
      el("button",{class:"primary",onclick:async()=>{try{const r=await api("/api/obras/adicionar",{url:c.url});toast(r.aviso||"Obra adicionada.");await refresh()}catch(e){showAddError(e)}}},"Adicionar desta fonte")));
    box.append(candidates);remote.append(box);
  }
  if(!(data.remote_groups||[]).length)remote.append(el("div",{class:"empty compact"},"Nenhum resultado remoto encontrado para esta busca."));
}
refresh().then(async()=>{
  const inicial=location.hash;
  if(!inicial){history.replaceState(null,"","#/library");if(state?.obras?.length===1)await openWork(state.obras[0].i)}
  else{if(inicial.includes("/ler/"))history.replaceState(null,"",inicial.split("/ler/")[0]);await applyRoute();if(inicial.includes("/ler/")){history.pushState(null,"",inicial);await applyRoute()}}
  api("/api/download").then(renderDownloadData).catch(()=>{})});
setInterval(()=>{if(!pollTimer&&!document.hidden)refresh()},30000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&!pollTimer)refresh()});
