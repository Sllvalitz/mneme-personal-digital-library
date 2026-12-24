/* Tela Explorar: pesquisa nas fontes */
async function loadExploreSources(){try{const d=await api("/api/fontes"),sel=$("#explore-source"),old=sel.value;sel.replaceChildren(el("option",{value:"all"},"Todas as fontes"));for(const a of d.adapters||[]){const cfg=(d.sources||[]).find(x=>x.id===a.id);if(cfg?.enabled)sel.append(el("option",{value:a.id},a.name))}sel.value=[...sel.options].some(o=>o.value===old)?old:"all"}catch(e){toast(e.message)}}
/* Uma requisição por fonte: cada uma mostra o próprio andamento e entrega resultados assim que termina */
let exploreRun=0,exploreTimer=null;
function titleKey(t){return String(t||"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g," ").trim()}
function mergeGroups(map,groups){for(const g of groups||[]){const key=titleKey(g.title)||g.key;const have=map.get(key);if(have){for(const c of g.candidates||[])if(!have.candidates.some(x=>x.source_id===c.source_id&&x.url===c.url))have.candidates.push(c)}else map.set(key,{...g,candidates:[...(g.candidates||[])]})}}
/* Uma etiqueta por fonte. Com muitas fontes, só as com erro ficam à vista até pedir para ver todas. */
const COMPACT_LIMIT=8;
function sourceRow(name){
  const info=el("span",{class:"src-info"},"aguardando"),mark=el("span",{class:"src-mark"},ic("refresh","sm"));
  const row=el("div",{class:"src-chip loading"},mark,el("strong",{},name),info);
  return{row,info,start:performance.now(),done:false,
    finish(state,text,tip){this.done=true;row.className="src-chip "+state;row.title=tip||"";info.textContent=text;mark.replaceChildren(ic(state==="ok"?"check":state==="error"?"alert":"info","sm"))}};
}
$("#explore-toggle").onclick=e=>{const all=$("#explore-source-status").classList.toggle("show-all");e.currentTarget.setAttribute("aria-expanded",String(all));e.currentTarget.textContent=all?"Ocultar fontes":"Ver todas as fontes"};
async function runExploreSearch(){
  const q=$("#explore-query").value.trim();if(q.length<2)return toast("Digite pelo menos 2 caracteres.");
  const run=++exploreRun,chosen=$("#explore-source").value,button=$("#explore-search");
  clearInterval(exploreTimer);button.disabled=true;
  const box=$("#explore-source-status"),summary=$("#explore-progress-summary"),remote=$("#explore-remote"),local=$("#explore-local");
  $("#explore-progress").hidden=false;box.replaceChildren();summary.textContent="Preparando as fontes…";
  local.replaceChildren(el("div",{class:"empty compact"},"Pesquisando…"));remote.replaceChildren(el("div",{class:"empty compact"},"Aguardando as fontes responderem…"));
  $("#explore-local-count").textContent="…";$("#explore-remote-count").textContent="0";
  try{
    const f=await api("/api/fontes");
    const sources=(f.adapters||[]).filter(a=>(f.sources||[]).find(s=>s.id===a.id)?.enabled&&(chosen==="all"||chosen===a.id));
    const groups=new Map(),merged={local_results:[],remote_groups:[],remote_candidate_count:0,note:""};
    const search=source=>api("/api/explorar/buscar",{query:q,source});
    const draw=pending=>{merged.remote_groups=[...groups.values()].sort((a,b)=>titleKey(a.title).localeCompare(titleKey(b.title)));renderExploreResults(merged);if(pending&&!merged.remote_groups.length)remote.replaceChildren(el("div",{class:"empty compact"},"Aguardando as fontes responderem…"))};
    const own=await search("local");
    if(run!==exploreRun)return;
    merged.local_results=(own.local_results||[]).filter(w=>chosen==="all"||w.source_id===chosen);merged.note=own.note;
    const rows=sources.map(a=>({a,ui:sourceRow(a.name)}));box.replaceChildren(...rows.map(r=>r.ui.row));
    const compact=rows.length>COMPACT_LIMIT,toggle=$("#explore-toggle"),bar=$("#explore-bar");
    box.classList.toggle("compact",compact);box.classList.remove("show-all");toggle.hidden=!compact;toggle.textContent="Ver todas as fontes";toggle.setAttribute("aria-expanded","false");
    let done=0;
    const update=()=>{
      const errors=rows.filter(r=>r.ui.row.classList.contains("error")).length;
      summary.textContent=rows.length?[done+" de "+rows.length+(rows.length===1?" fonte concluída":" fontes concluídas"),merged.remote_candidate_count+(merged.remote_candidate_count===1?" resultado":" resultados"),errors?errors+" com erro":null].filter(Boolean).join(" · "):"Nenhuma fonte ativa para pesquisar.";
      bar.firstElementChild.style.width=(rows.length?100*done/rows.length:0)+"%";bar.classList.toggle("running",done<rows.length);
      bar.setAttribute("aria-valuemax",String(rows.length));bar.setAttribute("aria-valuenow",String(done));
    };
    update();draw(rows.length>0);
    exploreTimer=setInterval(()=>{for(const{ui}of rows)if(!ui.done)ui.info.textContent=Math.round((performance.now()-ui.start)/1000)+" s"},500);
    await Promise.all(rows.map(async({a,ui})=>{
      ui.start=performance.now();ui.info.textContent="0 s";
      const took=()=>Math.max(1,Math.round((performance.now()-ui.start)/1000))+" s";
      try{
        const d=await search(a.id);if(run!==exploreRun)return;
        const st=(d.source_status||[]).find(x=>x.source_id===a.id),n=d.remote_candidate_count||0;
        mergeGroups(groups,d.remote_groups);merged.remote_candidate_count+=n;
        if(st?.status==="error")ui.finish("error","erro",st.message||"Falha na pesquisa");
        else if(st?.status==="unsupported")ui.finish("skip","sem pesquisa","Esta fonte não oferece pesquisa");
        else ui.finish("ok",String(n),n+(n===1?" resultado":" resultados")+" em "+took());
      }catch(e){if(run!==exploreRun)return;ui.finish("error","erro",e.message)}
      done++;update();draw(done<rows.length);
    }));
  }catch(e){if(run===exploreRun){toast(e.message,"err");summary.textContent="A pesquisa não pôde ser concluída.";local.replaceChildren();remote.replaceChildren()}}
  finally{if(run===exploreRun){clearInterval(exploreTimer);button.disabled=false}}
}
$("#explore-search").onclick=runExploreSearch;$("#explore-query").addEventListener("keydown",e=>{if(e.key==="Enter")runExploreSearch()});
