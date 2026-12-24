/* Tela da obra e lista de capítulos */
let chapterUi={q:"",read:"all",dl:"all",lang:"all",sort:"asc"},visibleCount=CH_PAGE,filtersOpen=false,batchOpen=null,synOpen=false,uiKey="",chObserver=null,tick=0,detailSig="",chosenMeta=null,positionSaveTimer=null,releaseSource="lycantoons";
function coverOf(m){return (m&&(m.cover_local||m.cover_url||m.coverImage||m.cover))||""}
function ensurePoll(){if(!pollTimer)pollTimer=setTimeout(pollDownload,300)}
function detailSignature(){const o=(state?.obras||[]).find(x=>x.i===selected);return JSON.stringify([o?.ok,o?.local,o?.total,o?.lidos,o?.baixar_comentarios,o?.metadata?.cover_local,state?.rodando,workBlocked(selected)])}
async function refreshDetailChapters(){if(selected===null||page!=="detail")return;try{chapters=await api("/api/obra/"+selected);renderDetail();detailSig=detailSignature()}catch(_){}}
function formSnap(root){const snap={};root.querySelectorAll("input[id],select[id],textarea[id]").forEach(e=>{snap[e.id]=e.value});const a=document.activeElement;return{snap,focus:(a&&a.id&&root.contains(a))?{id:a.id,s:a.selectionStart,e:a.selectionEnd}:null,y:window.scrollY,cy:document.querySelector(".content")?.scrollTop||0,tw:document.querySelector("#chapter-table-wrap")?.scrollTop||0}}
function formRestore(root,st){let changed=false;for(const[id,v]of Object.entries(st.snap)){const e=root.querySelector("#"+id);if(e&&e.value!==v){e.value=v;changed=true}}if(changed)renderChapters();if(st.focus){const e=root.querySelector("#"+st.focus.id);if(e){e.focus();try{e.setSelectionRange(st.focus.s,st.focus.e)}catch(_){}}}window.scrollTo(0,st.y);const c=document.querySelector(".content");if(c)c.scrollTop=st.cy;const tw=document.querySelector("#chapter-table-wrap");if(tw)tw.scrollTop=st.tw}
function renderDetail(){const root=$("#detail-content"),st=formSnap(root);renderDetailRaw();formRestore(root,st)}
function loadChapterUi(name){uiKey="mneme-ch:"+name;let u={};try{u=JSON.parse(localStorage.getItem(uiKey)||"{}")}catch(_){}chapterUi={q:"",read:"all",dl:"all",lang:"all",sort:"asc",...u,q:""};visibleCount=CH_PAGE;filtersOpen=false;batchOpen=null;synOpen=false}
function saveChapterUi(){try{const{q,...rest}=chapterUi;localStorage.setItem(uiKey,JSON.stringify(rest))}catch(_){}}
function langLabel(c){return c==="pt-BR"?"Português (BR)":c==="en"?"Inglês":String(c)}
function currentIndices(o){const cur=continueChapterIndex(o);let next=-1;if(cur>=0)for(let i=cur+1;i<chapters.length;i++)if(chapters[i].baixadas&&!chapters[i].lido){next=i;break}return{cur,next}}
function cleanTitle(c){return String(c.titulo||"").trim().replace(/^Cap[ií]tulo\s+[\d.]+\s*[–—:.\-]?\s*/i,"").trim()}
function dlLabel(c){return c.status==="completo"?"Completo":c.status==="parcial"?"Parcial":"Pendente"}
function dlPill(c){const ok=c.status==="completo",warn=c.status==="parcial";return el("span",{class:"pill "+(ok?"ok":warn?"warn":""),title:"Estado do download"},ic(ok?"check":"download"),dlLabel(c))}
function readPill(c){return el("span",{class:"pill "+(c.lido?"ok":""),title:"Estado de leitura"},c.lido?ic("check"):null,c.lido?"Lido":"Não lido")}
function dlDetail(c){return isNovelSel()?(c.baixadas?"texto"+(c.palavras?" · "+fmt(c.palavras)+" pal.":"")+(c.tem_comentarios?" · comentários":""):""):((c.baixadas||0)+(c.esperadas?" / "+c.esperadas:"")+" págs.")}
function chapterRows(){const u=chapterUi,q=u.q.trim().toLowerCase();const rows=chapters.map((c,i)=>({c,i})).filter(({c})=>(u.dl==="all"||c.status===u.dl)&&(u.read==="all"||(u.read==="lido"?c.lido:!c.lido))&&(!q||String(c.numero).toLowerCase().includes(q)||String(c.titulo||"").toLowerCase().includes(q))&&(u.lang==="all"||langsFor(c).includes(u.lang)));rows.sort((a,b)=>Number(a.c.numero)-Number(b.c.numero));if(u.sort==="desc")rows.reverse();return rows}
function resetFilters(){chapterUi={...chapterUi,q:"",read:"all",dl:"all",lang:"all"};saveChapterUi();visibleCount=CH_PAGE;const s=$("#chapter-search");if(s)s.value="";for(const[id,v]of[["filter-read","all"],["filter-dl","all"],["language-filter","all"]]){const e=$("#"+id);if(e)e.value=v}renderChapters()}
async function withBusy(ev,fn){const b=ev?.currentTarget;if(b){b.classList.add("busy");b.disabled=true}try{await fn()}finally{if(b){b.classList.remove("busy");b.disabled=false}}}
function goCurrent(){const o=state?.obras?.find(x=>x.i===selected);const{cur}=currentIndices(o);if(cur<0)return toast("Ainda não há capítulo atual: baixe algum capítulo primeiro.");const pos=chapterRows().findIndex(r=>r.i===cur);if(pos<0)return toast("O capítulo atual não aparece com os filtros ativos.");visibleCount=Math.max(visibleCount,pos+CH_PAGE/2);renderChapters();const n=document.querySelector('[data-i="'+cur+'"]');if(n){n.scrollIntoView({block:"center",behavior:"smooth"});flashRow(n)}}
function flashRow(n){const start=()=>{n.classList.remove("flash");void n.offsetWidth;n.classList.add("flash");setTimeout(()=>n.classList.remove("flash"),2500)};if(!window.IntersectionObserver)return start();const io=new IntersectionObserver(es=>{if(es.some(e=>e.isIntersecting)){io.disconnect();setTimeout(start,250)}},{threshold:.9});io.observe(n)}
function isNovelWork(){return state?.obras?.find(x=>x.i===selected)?.content_type==="novel"}
function chapterTableRow(c,i,cur,next,showLang){
  const ls=langsFor(c),blocked=!!workBlocked(selected);
  const cells=[
    el("td",{class:"num"},String(c.numero),i===cur?el("span",{class:"curtag"},"ATUAL"):i===next?el("span",{class:"curtag"},"PRÓXIMO"):null),
  ];
  if(isNovelWork())cells.push(el("td",{class:"chaptertitle"},cleanTitle(c)||el("span",{class:"muted"},"Sem título")));
  if(showLang)cells.push(el("td",{},el("div",{class:"chapterlangs"},...(ls.length?ls.map(flag):[el("span",{class:"muted"},"—")]))));
  cells.push(
    el("td",{},dlPill(c),dlDetail(c)?el("div",{class:"dlsub"},dlDetail(c)):null),
    el("td",{},readPill(c)),
    el("td",{class:"actcell"},el("div",{class:"actionsm"},
      el("button",{class:"readbtn",disabled:!c.baixadas,"aria-label":"Ler capítulo "+c.numero,onclick:()=>openReader(i)},ic("play","sm"),"Ler"),
      el("button",{class:"iconbtn"+(c.lido?" on":""),disabled:!c.baixadas,title:c.lido?"Marcar como não lido":"Marcar como lido","aria-label":(c.lido?"Marcar como não lido o capítulo ":"Marcar como lido o capítulo ")+c.numero,onclick:()=>setRead(c,!c.lido)},ic("check-circle")),
      el("button",{class:"iconbtn",title:"Baixar capítulo "+c.numero,"aria-label":"Baixar capítulo "+c.numero,disabled:blocked,onclick:()=>downloadNow(c)},ic("download")),
      el("button",{class:"iconbtn trash",title:"Apagar arquivos do capítulo "+c.numero,"aria-label":"Apagar arquivos do capítulo "+c.numero,disabled:c.status==="pendente"&&!c.baixadas,onclick:()=>deleteChapter(c)},ic("trash")))));
  return el("tr",{"data-i":i,class:(i===cur?"iscurrent":i===next?"isnext":"")+(c.lido?" isread":"")},...cells);
}
function chapterCard(c,i,cur){
  const ls=langsFor(c),blocked=!!workBlocked(selected),origin=c.origem||c.fonte_capitulo||c.scanlator,multi=languagesSummary(chapters).length>1;
  return el("article",{"data-i":i,class:"chcard dl-"+(c.status||"pendente")+(i===cur?" iscurrent":"")+(c.lido?" isread":"")},
    el("div",{class:"chnum"},el("small",{},"CAP."),el("b",{},String(c.numero))),
    el("div",{class:"chmain"},
      isNovelWork()?el("div",{class:"chname"},cleanTitle(c)||"Sem título"):null,
      el("div",{class:"chpills"},
        el("button",{class:"pillbtn "+(c.lido?"ok":""),disabled:!c.baixadas,title:c.baixadas?"Alternar lido / não lido":"Baixe o capítulo para marcá-lo",onclick:()=>setRead(c,!c.lido)},c.lido?ic("check"):null,c.lido?"Lido":"Não lido"),
        dlPill(c),
        ...(multi?ls.map(flag):[]),
        origin?el("span",{class:"pill"},origin):null,
        c.baixadas&&dlDetail(c)?el("span",{class:"muted"},dlDetail(c)):null)),
    el("div",{class:"chactions"},
      c.status!=="completo"?el("button",{class:"iconbtn",title:"Baixar capítulo "+c.numero,"aria-label":"Baixar capítulo "+c.numero,disabled:blocked,onclick:()=>downloadNow(c)},ic("download")):null,
      c.status!=="pendente"||c.baixadas?el("button",{class:"iconbtn trash",title:"Apagar arquivos do capítulo "+c.numero,"aria-label":"Apagar arquivos do capítulo "+c.numero,onclick:()=>deleteChapter(c)},ic("trash")):null,
      el("button",{class:"iconbtn readgo",disabled:!c.baixadas,title:"Ler capítulo "+c.numero,"aria-label":"Ler capítulo "+c.numero,onclick:()=>openReader(i)},ic("play"))));
}
function renderChapters(){
  const box=$("#chapter-table-wrap");if(!box)return;
  if(chObserver){chObserver.disconnect();chObserver=null}
  const o=state?.obras?.find(x=>x.i===selected),{cur,next}=currentIndices(o),rows=chapterRows(),cnt=$("#ch-count");
  if(cnt)cnt.textContent=rows.length===chapters.length?fmt(chapters.length):fmt(rows.length)+" de "+fmt(chapters.length);
  if(!chapters.length){box.replaceChildren(emptyState("list","Este catálogo ainda não tem capítulos","Atualize o mapa para consultar a fonte novamente.",el("button",{class:"primary",onclick:ev=>withBusy(ev,()=>updateMap(selected))},ic("refresh","sm"),"Atualizar mapa")));return}
  if(!rows.length){box.replaceChildren(emptyState("filter","Nenhum capítulo encontrado","Nenhum capítulo corresponde à busca ou aos filtros.",el("button",{onclick:resetFilters},"Limpar filtros")));return}
  const shown=rows.slice(0,visibleCount),mobile=mqMobile.matches,showLang=languagesSummary(chapters).length>1;
  let list;
  if(mobile)list=el("div",{class:"chcards"},...shown.map(({c,i})=>chapterCard(c,i,cur)));
  else list=el("div",{class:"tablecard"},el("table",{class:"chaptertable"},
    el("thead",{},el("tr",{},...["Capítulo",isNovelWork()?"Título":null,showLang?"Idioma":null,"Download","Leitura","Ações"].filter(Boolean).map(t=>el("th",{scope:"col"},t)))),
    el("tbody",{},...shown.map(({c,i})=>chapterTableRow(c,i,cur,next,showLang)))));
  const parts=[list];
  if(rows.length>shown.length){
    const sentinel=el("div",{class:"loadmore"},el("button",{onclick:()=>{visibleCount+=CH_PAGE;renderChapters()}},"Mostrar mais ("+fmt(rows.length-shown.length)+" restantes)"));
    parts.push(sentinel);
    if(window.IntersectionObserver){chObserver=new IntersectionObserver(es=>{if(es.some(e=>e.isIntersecting)){visibleCount+=CH_PAGE;renderChapters()}},{rootMargin:"600px"});chObserver.observe(sentinel)}
  }
  box.replaceChildren(...parts);
}
function webUrl(u){return typeof u==="string"&&/^https?:\/\//i.test(u)}
function outLink(url,label,cls){return el("a",{class:cls||"",href:url,target:"_blank",rel:"noopener noreferrer"},label,ic("external","sm"))}
function renderDetailRaw(){
  const o=state?.obras?.find(x=>x.i===selected);if(!o)return;
  const m=metadata||{},root=$("#detail-content");root.replaceChildren();
  const merged={...o,metadata:{...(o.metadata||{}),...m}};
  const title=workTitle(merged),cover=coverOf(merged.metadata),langs=languagesSummary(chapters),{cur,next}=currentIndices(o),total=chapters.length||o.total||0;
  const complete=chapters.filter(c=>c.status==="completo").length,partial=chapters.filter(c=>c.status==="parcial").length,pending=Math.max(0,total-complete-partial),lidos=chapters.filter(c=>c.lido).length,hasReadable=chapters.some(c=>c.baixadas>0);
  const pct=n=>total?Math.round(n/total*100):0,srcName=o.fonte_nome||SRC_LABEL[o.fonte||"lycantoons"]||o.fonte,catLabel=categoryDisplayName(merged);

  /* Fundo: a própria capa, ampliada, desfocada e fundida ao restante da interface */
  const hero=el("div",{class:"hero"},el("div",{class:"hero-bg","aria-hidden":"true"},el("i"),el("b")));
  if(cover)hero.style.setProperty("--hero-img",'url("'+String(cover).replace(/"/g,"%22")+'")');
  hero.append(el("div",{class:"hero-top"},el("button",{class:"backbtn",onclick:()=>nav("library")},ic("chev-left"),"Minha biblioteca")));

  const ph=()=>el("div",{class:"herocover herocover-ph"},title);
  const alts=[...new Set([m.title_english,m.title_native].filter(x=>x&&x!==title))];
  const year=m.year||m.startDate?.year;
  const rows=[["Autor",m.author],["Artista",m.artist],["Tradução",m.translator],["Status",m.status],["Ano",year],["Fonte",webUrl(o.url)?outLink(o.url,srcName):srcName],["Metadados",webUrl(m.source_url)&&m.source_url!==o.url?outLink(m.source_url,new URL(m.source_url).hostname.replace(/^www\./,"")):null],["Idiomas",langs.length?el("span",{class:"chapterlangs"},...langs.map(flag)):null]].filter(([,v])=>v!==null&&v!==undefined&&String(v)!=="");
  const metalist=el("dl",{class:"metalist"});
  for(const[k,v]of rows)metalist.append(el("dt",{},k),el("dd",{},typeof v==="object"?v:String(v)));
  const metaline=el("div",{class:"metaline"},[m.author?"Autor: "+m.author:null,m.artist?"Artista: "+m.artist:null,m.translator?"Tradução: "+m.translator:null,m.status?m.status:null,year?String(year):null].filter(Boolean).join(" · "));
  const genres=el("div",{class:"genres"},el("span",{class:"tag cat"},catLabel),...(m.genres||[]).map(g=>el("span",{class:"tag"},g)));
  let syn;
  if(m.description&&m.description.trim()){
    const paras=m.description.split(/\n{2,}/).map(t=>t.trim()).filter(Boolean),long=m.description.length>230||paras.length>1;
    syn=el("div",{class:"synopsis clamp"+(synOpen?" open":"")},el("div",{class:"syninner"},...paras.map(t=>el("p",{},t))));
    const more=el("button",{class:"readmore"+(long?" show":""),"aria-expanded":String(synOpen),onclick:()=>{synOpen=!synOpen;syn.classList.toggle("open",synOpen);more.textContent=synOpen?"Ler menos":"Ler mais";more.setAttribute("aria-expanded",String(synOpen))}},synOpen?"Ler menos":"Ler mais");
    syn.append(more);
  }else syn=el("div",{class:"synopsis empty-syn"},"Esta obra ainda não tem sinopse.");

  const contBtn=el("button",{class:"primary continuebtn",disabled:!hasReadable,onclick:()=>{if(cur>=0)openReader(cur)}},ic("play"),el("span",{},hasReadable?"Continuar leitura":"Nada baixado ainda"),hasReadable&&cur>=0?el("small",{},"Cap. "+chapters[cur].numero):null);
  const act=(icon,label,short,fn,tip)=>el("button",{class:"act",title:tip||label,"aria-label":label,onclick:ev=>withBusy(ev,fn)},ic(icon),el("span",{class:"lbl"},label),el("span",{class:"lbls"},short));

  const item=(icon,cls,name,desc,fn)=>el("button",{class:cls,role:"menuitem",onclick:fn},ic(icon),el("span",{class:"popitem-body"},el("strong",{},name),el("small",{},desc)));
  const pop=el("div",{class:"popmenu",role:"menu",hidden:true},
    item("folder","","Abrir pasta","Abre o diretório local da obra no explorador",()=>openFolder(selected)),
    item("shield","","Verificar integridade","Audita capítulos baixados desta obra",()=>{nav("integrity");runIntegrity(selected,false)}),
    el("hr"),
    item("undo","warnitem","Remover do catálogo","Mantém todos os arquivos baixados no disco",()=>removeWork(selected,o.nome)),
    item("trash","dangeritem","Apagar obra","Exclui permanentemente capítulos, capa e histórico",()=>deleteWork(selected,o.nome)));
  const moreBtn=el("button",{class:"act","aria-haspopup":"menu","aria-label":"Mais ações",onclick:ev=>{ev.stopPropagation();const open=pop.hidden;document.querySelectorAll(".popmenu").forEach(p=>p.hidden=true);pop.hidden=!open}},ic("more"),el("span",{class:"lbl"},"Mais"),el("span",{class:"lbls"},"Mais"));
  const quick=el("div",{class:"quick"},
    act("search","Buscar metadados","Buscar",()=>openMetadata(selected,title)),
    act("pencil","Editar metadados","Editar",()=>openMetadataEditor(selected)),
    act("refresh","Atualizar mapa","Mapa",()=>updateMap(selected),"Reler a lista de capítulos na fonte"),
    o.fonte==="illusia"?act("message","Comentários: "+(o.baixar_comentarios?"ligados":"desligados"),"Comentários",()=>toggleComments(selected,!o.baixar_comentarios)):null,
    el("div",{class:"menuwrap"},moreBtn,pop));

  hero.append(el("div",{class:"hero-grid"},
    cover?el("img",{class:"herocover",src:cover,alt:"Capa de "+title,onerror:e=>e.currentTarget.replaceWith(ph())}):ph(),
    el("div",{class:"heroinfo"},
      el("div",{class:"eyebrow hero-eyebrow"},[catLabel,srcName].filter(Boolean).join(" · ")),
      el("h1",{class:"herotitle"},title),
      alts.length?el("div",{class:"alttitles"},...alts.map(t=>el("span",{},t))):null,
      metalist,metaline,genres,
      el("div",{class:"synblock"},syn,el("div",{class:"actions"},contBtn,quick)))));
  root.append(hero);

  const bar=(p,c)=>el("div",{class:"seg"},el("i",{style:{width:p+"%",background:c}}));
  const curC=cur>=0?chapters[cur]:null,nextC=next>=0?chapters[next]:null;
  hero.querySelector(".hero-grid").append(el("div",{class:"statuscards"},
    el("div",{class:"scard"},el("h3",{},"Leitura"),el("div",{class:"big"},pct(lidos)+"%"),el("div",{class:"sub"},fmt(lidos)+" de "+fmt(total)+" capítulos lidos"),bar(pct(lidos),"var(--c-accent)")),
    el("div",{class:"scard"},el("h3",{},"Download"),el("div",{class:"big"},pct(complete)+"%"),el("div",{class:"sub"},fmt(complete)+" completos · "+fmt(partial)+" parciais · "+fmt(pending)+" pendentes"),el("div",{class:"seg"},el("i",{style:{width:pct(complete)+"%",background:"var(--c-ok)"}}),el("i",{style:{width:pct(partial)+"%",background:"var(--c-warn)"}}))),
    el("div",{class:"scard cur"},el("h3",{},"Capítulo atual"),curC?el("div",{class:"curline"},el("span",{class:"curnum"},"Cap. "+curC.numero),o.content_type==="novel"?el("span",{class:"curtitle"},cleanTitle(curC)):null):el("div",{class:"sub"},"Ainda não há capítulo para ler."),el("div",{class:"sub"},nextC?"Próximo disponível: Cap. "+nextC.numero:(curC?"Nenhum outro capítulo baixado à frente.":"Baixe capítulos para começar.")))));

  if(chapters.length&&!hasReadable)root.append(el("div",{class:"hint"},ic("info"),el("span",{},"Nenhum capítulo foi baixado ainda. Use o botão de download em um capítulo para baixar agora ou abra Download e leitura em lote.")));

  const batch=el("details",{class:"batch",open:batchOpen??false,ontoggle:e=>{batchOpen=e.currentTarget.open}},
    el("summary",{},el("span",{class:"batch-title"},ic("stack"),"Download e leitura em lote"),ic("chev-down","sm")),
    el("div",{class:"batchbody"},
      el("input",{id:"range-start",type:"number",inputmode:"numeric",placeholder:"De","aria-label":"Capítulo inicial"}),
      el("input",{id:"range-end",type:"number",inputmode:"numeric",placeholder:"Até","aria-label":"Capítulo final"}),
      el("button",{class:"primary",onclick:()=>startRange()},"Baixar intervalo"),
      el("button",{onclick:async()=>{if(await askConfirm("Baixar obra inteira?","Todos os capítulos pendentes desta obra serão adicionados à fila de downloads.","Adicionar à fila",false))startDownload({})}},"Obra inteira"),
      el("button",{onclick:()=>markAllRead()},"Marcar disponíveis como lidos")));
  const sel=(id,key,opts)=>el("select",{id,"aria-label":opts[0][1],onchange:e=>{chapterUi[key]=e.target.value;saveChapterUi();visibleCount=CH_PAGE;renderChapters()}},...opts.map(([v,t])=>el("option",{value:v,textContent:t,selected:chapterUi[key]===v})));
  const langOpts=[["all","Todos os idiomas"],...langs.map(l=>[l,langLabel(l)])];
  const filters=el("div",{class:"filtersbox"+(filtersOpen?" open":"")},
    sel("filter-read","read",[["all","Leitura: todos"],["nao","Não lidos"],["lido","Lidos"]]),
    sel("filter-dl","dl",[["all","Download: todos"],["completo","Completos"],["parcial","Parciais"],["pendente","Pendentes"]]),
    sel("language-filter","lang",langOpts));
  const tools=el("div",{class:"chtools"},
    el("input",{id:"chapter-search",type:"search",placeholder:"Buscar capítulo…","aria-label":"Buscar capítulo",value:chapterUi.q,oninput:e=>{chapterUi.q=e.target.value;visibleCount=CH_PAGE;renderChapters()}}),
    el("button",{class:"filterstoggle",onclick:()=>{filtersOpen=!filtersOpen;filters.classList.toggle("open",filtersOpen)}},ic("filter","sm"),"Filtros"),
    filters,
    el("button",{class:"gotobtn",onclick:goCurrent,title:"Rolar até o capítulo atual"},ic("locate","sm"),"Ir ao atual"));
  const sortLabel=()=>chapterUi.sort==="asc"?"Crescente":"Decrescente";
  const sortBtn=el("button",{title:"Inverter a ordem",onclick:e=>{chapterUi.sort=chapterUi.sort==="asc"?"desc":"asc";saveChapterUi();e.currentTarget.lastChild.textContent=sortLabel();renderChapters()}},ic("sort","sm"),el("span",{},sortLabel()));
  root.append(el("section",{class:"chapters","aria-label":"Capítulos"},el("div",{class:"chhead"},el("h2",{},"Capítulos ",el("span",{class:"countpill",id:"ch-count"},fmt(chapters.length))),sortBtn),batch,tools,el("div",{id:"chapter-table-wrap"})));
  renderChapters();
}
