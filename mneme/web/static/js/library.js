/* Navegação e tela Biblioteca */
function nav(to){
  const target=to==="activity"?"downloads":to;
  const prev=page;page=target;setNav(false);document.body.dataset.page=target;
  if(prev!==target)window.scrollTo(0,0);
  if(target==="settings")renderSettings();
  const rota=routeFor(target);if(location.hash!==rota)history.pushState(null,"",rota);
  for(const s of ["library","detail","downloads","integrity","explore","sources","settings","guide"]){
    const sec=$("#view-"+s);
    if(sec)sec.hidden=s!==target;
  }
  const system=["integrity","sources","settings","guide"];
  document.querySelectorAll(".navitem,.tab[data-page]").forEach(b=>{const on=b.dataset.page===target||(target==="detail"&&b.dataset.page==="library");b.classList.toggle("active",on);if(on)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")});
  $("#tab-more")?.classList.toggle("active",system.includes(target));
  const names={library:"Minha biblioteca",explore:"Explorar obras",downloads:"Downloads",integrity:"Integridade",sources:"Fontes",settings:"Configurações",guide:"Guia"};
  const wo=state?.obras?.find(x=>x.i===selected);
  const label=target==="detail"?(wo?workTitle(wo):"Obra"):(names[target]||"");
  $("#crumb").textContent=(system.includes(target)?"Sistema":"Biblioteca")+" / "+label;
  document.title=(target==="library"?"":label+" · ")+"Μνήμη";
  if(target==="downloads")renderDownloads();
  if(target==="integrity")renderIntegrity();
  if(target==="sources")renderSources();
  if(target==="explore")loadExploreSources();
}

document.querySelectorAll("[data-cat]").forEach(b=>b.onclick=()=>{
  categoryFilter=categoryFilter===b.dataset.cat?"all":b.dataset.cat;
  document.querySelectorAll("[data-cat]").forEach(x=>{const on=x.dataset.cat===categoryFilter;x.classList.toggle("active",on);x.setAttribute("aria-pressed",String(on))});
  renderLibrary();
});

function filteredWorks(){
  const q=($("#global-search")?.value||"").trim().toLowerCase();
  let arr=(state?.obras||[]).filter(o=>{
    if(categoryFilter!=="all"){
      const c=normalizeCat(o);
      if(c!==categoryFilter)return false;
    }
    if(q&&page==="library"){
      const m=o.metadata||{};
      const hay=[o.nome,m.title,m.title_english,m.title_native,m.author].filter(Boolean).join(" ").toLowerCase();
      if(!hay.includes(q))return false;
    }
    return true;
  });
  if(filter==="complete")arr=arr.filter(o=>o.total>0&&o.ok>=o.total);
  if(filter==="progress")arr=arr.filter(o=>o.lidos>0&&o.lidos<(o.disponiveis||o.total));
  if(filter==="error")arr=arr.filter(o=>o.erro);
  if(sort==="added")arr.sort((a,b)=>b.i-a.i);
  else if(sort==="read")arr.sort((a,b)=>(b.lidos||0)-(a.lidos||0));
  else if(sort==="chapters")arr.sort((a,b)=>(b.total||0)-(a.total||0));
  else arr.sort((a,b)=>workTitle(a).localeCompare(workTitle(b),"pt-BR"));
  return arr;
}

function resetLibraryFilters(){
  categoryFilter="all";filter="all";
  document.querySelectorAll("[data-cat]").forEach(x=>{const on=x.dataset.cat==="all";x.classList.toggle("active",on);x.setAttribute("aria-pressed",String(on))});
  const s=$("#global-search");if(s)s.value="";
  renderLibrary();
}
function renderLibrary(){
  if(!state)return;
  const box=$("#library-list"),arr=filteredWorks();
  box.className=viewMode==="grid"?"grid":"listview";
  box.replaceChildren();

  if(!arr.length&&!(state?.obras||[]).length){
    box.append(emptyState("library","Sua biblioteca está vazia","Adicione uma obra pelo link da fonte ou pesquise nas fontes cadastradas. Tudo fica salvo no seu computador.",
      el("button",{class:"primary btn-lg",onclick:()=>$("#add-work-open").click()},ic("plus"),"Adicionar a primeira obra"),
      el("button",{class:"btn-lg",onclick:()=>nav("explore")},"Explorar obras"),
      el("button",{class:"quiet btn-lg",onclick:()=>nav("guide")},"Ler o Guia")));
    return;
  }
  if(!arr.length){
    const q=($("#global-search")?.value||"").trim();
    box.append(emptyState("search","Nenhuma obra encontrada","Nenhuma obra corresponde à busca ou à categoria selecionada.",
      el("button",{onclick:resetLibraryFilters},"Limpar filtros"),
      q.length>=2?el("button",{class:"primary",onclick:launchGlobalSearch},ic("search","sm"),"Pesquisar nas fontes"):null));
    return;
  }

  for(const o of arr){
    const m=o.metadata||{},cover=coverOf(m),title=workTitle(o),catName=categoryDisplayName(o),readPct=o.read_pct||0,local=fmt(o.local??o.ok),total=fmt(o.total);
    const placeholder=()=>el("div",{class:"coverplaceholder"},title);
    const coverEl=cover
      ? el("img",{class:"cover",src:cover,loading:"lazy",alt:"",onerror:e=>e.currentTarget.replaceWith(placeholder())})
      : placeholder();

    if(viewMode==="grid"){
      box.append(el("article",{class:"workcard",tabindex:"0",role:"button","aria-label":"Abrir "+title,onclick:()=>openWork(o.i),onkeydown:e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();openWork(o.i)}}},
        el("div",{class:"workframe"},coverEl,
          el("span",{class:"workbadge"},catName),
          lastRead(o)?el("span",{class:"workchapter",title:"Último capítulo lido"},"Cap. "+lastRead(o).number):null,
          el("span",{class:"workcount",title:"Capítulos baixados / total"},local+"/"+total),
          el("div",{class:"workbar","aria-hidden":"true"},el("i",{class:(o.local??o.ok)>=o.total&&o.total?"full":"",style:{width:(o.total?Math.min(100,100*(o.local??o.ok??0)/o.total):0)+"%"}}))),
        el("div",{class:"workbody"},
          el("h3",{class:"worktitle",title},title),
          o.erro?el("div",{class:"workmeta"},el("span",{class:"badge bad"},ic("alert"),"Com erro")):null)
      ));
    }else{
      box.append(el("div",{class:"listrow",tabindex:"0",role:"button","aria-label":"Abrir "+title,onclick:()=>openWork(o.i),onkeydown:e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();openWork(o.i)}}},
        cover?el("img",{src:cover,alt:"",loading:"lazy"}):el("div",{class:"listcover"},ic("image")),
        el("div",{},el("div",{class:"listname"},title),el("div",{class:"muted"},catName+" · "+local+" de "+total+" baixados · "+fmt(o.lidos||0)+" lidos")),
        el("div",{class:"listprogress"},el("div",{class:"meter"},el("i",{style:{width:readPct+"%",background:"var(--c-accent)"}})),el("div",{class:"muted"},readPct+"% lido")),
        o.erro?el("span",{class:"badge bad"},"Com erro"):el("span",{class:"badge"},catName)
      ));
    }
  }
}
