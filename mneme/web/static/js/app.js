const TOKEN=document.querySelector('meta[name="mneme-token"]').content,$=s=>document.querySelector(s),el=(tag,props={},...kids)=>{const e=document.createElement(tag);for(const[k,v]of Object.entries(props)){if(k==="class")e.className=v;else if(k.startsWith("on"))e.addEventListener(k.slice(2),v);else if(k==="style"&&typeof v==="object")Object.assign(e.style,v);else if(k in e)e[k]=v;else e.setAttribute(k,v)}e.append(...kids.filter(x=>x!==null&&x!==undefined));return e};
/* Ícones: usa o sprite definido em index.html */
const SVGNS="http://www.w3.org/2000/svg";
function ic(name,cls){const s=document.createElementNS(SVGNS,"svg");s.setAttribute("class","icon"+(cls?" "+cls:""));s.setAttribute("aria-hidden","true");const u=document.createElementNS(SVGNS,"use");u.setAttribute("href","#i-"+name);s.append(u);return s}
function emptyState(icon,title,text,...actions){return el("div",{class:"empty"},el("div",{class:"empty-icon"},ic(icon,"lg")),el("h3",{},title),text?el("p",{},text):null,actions.length?el("div",{class:"empty-actions"},...actions):null)}
function statusTone(s){const k=String(s||"").toLowerCase();return/conclu|complet|finish/.test(k)?"ok":/andamento|ongoing|releas|public/.test(k)?"info":/hiat|paus/.test(k)?"warn":/cancel|drop/.test(k)?"bad":""}
async function api(path,body){const opt=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Token":TOKEN},body:JSON.stringify(body)};const r=await fetch(path,opt);let d={};try{d=await r.json()}catch(_){}if(!r.ok){const e=new Error(d.erro||("Erro HTTP "+r.status));e.detalhe=d.detalhe;throw e}return d}

let state=null,selected=null,chapters=[],metadata=null,viewMode="grid",page="library",filter="all",sort="name",readerIndex=-1,pollTimer=null,toastTimer=null,categoryFilter="all";
const mqMobile=window.matchMedia?window.matchMedia("(max-width:700px)"): {matches:false,addEventListener(){}};
const CH_PAGE=100,SRC_LABEL={illusia:"Illusia",lycantoons:"LycanToons",orangemanga:"OrangeManga"};

function normalizeCat(o){
  const m=o.metadata||{};
  const raw=String(m.category||o.category||"").toLowerCase().trim();
  if(raw==="manga"||raw==="mangá"||raw==="comic")return"manga";
  if(raw==="manhwa"||raw==="webtoon")return"manhwa";
  if(raw==="manhua")return"manhua";
  if(raw==="novel"||raw==="web_novel"||raw==="light_novel"||o.content_type==="novel")return"novel";
  return raw?"all":"manhwa";
}
function categoryDisplayName(o){
  const key=normalizeCat(o);
  return({manga:"Mangá",manhwa:"Manhwa",manhua:"Manhua",novel:"Novel"}[key])||(o.metadata?.category_label||"Obra");
}
function prettifySlug(s){
  const raw=String(s||"").trim();
  if(!raw)return"Sem título";
  if(!raw.includes(" ")&&/[-_]/.test(raw)){
    return raw.replace(/[-_]+/g," ").replace(/\b\w/g,ch=>ch.toUpperCase());
  }
  return raw;
}
function workTitle(o){
  const m=o?.metadata||{};
  return String(m.title_english||"").trim()||String(m.title||"").trim()||prettifySlug(o?.nome);
}

function toast(s,kind){const t=$("#toast");t.textContent=s;kind=kind||(/erro|falh|inválid|não foi possível|bloquead|recusou|http \d{3}/i.test(s)?"err":/salv|conclu|adicionad|removid|atualizad|iniciada|marcad|registrada|ligados|desligados/i.test(s)?"ok":"");t.className="toast"+(kind?" "+kind:"");t.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,3800)}
function fmt(n){return Number(n||0).toLocaleString("pt-BR")}
function langsFor(c){let raw=c.idiomas??c.languages??c.language??c.lang??c.idioma??c.translatedLanguage??c.scanlationLanguage??["pt-BR"];if(!Array.isArray(raw))raw=[raw];return [...new Set(raw.map(x=>{if(x&&typeof x==="object")x=x.code||x.language||x.name||x.lang;let s=String(x||"").trim().toLowerCase().replace("_","-");if(["pt-br","ptbr","brazilian portuguese","português brasileiro"].includes(s))return"pt-BR";if(["en","eng","english","inglês"].includes(s))return"en";return s?String(x):""}).filter(Boolean))]}
function flag(code){const names={"pt-BR":"Português brasileiro",en:"Inglês"},short={"pt-BR":"PT-BR",en:"EN"}[code]||String(code).toUpperCase();return el("span",{class:"flag",title:names[code]||String(code)},short)}
function languagesSummary(cs){const set=new Set(cs.flatMap(langsFor));return [...set]}
function progress(ob){return ob.total?Math.round(ob.ok/ob.total*100):0}
function lastRead(ob){return ob?.last_read?{number:ob.last_read}:null}
function continueChapterIndex(ob){if(!chapters.length)return -1;const a=chapters.map((c,i)=>({c,i})).filter(x=>x.c.baixadas>0);if(!a.length)return -1;const opened=a.find(x=>String(x.c.numero)===String(ob?.last_opened)&&!x.c.lido);if(opened)return opened.i;const last=Number(ob?.last_read);const next=a.find(x=>!x.c.lido&&Number(x.c.numero)>last);if(next)return next.i;const first=a.find(x=>!x.c.lido);return first?first.i:a[a.length-1].i}
async function setRead(chapter,lido){try{await api("/api/leitura/marcar",{obra:selected,numero:String(chapter.numero),lido});chapter.lido=lido;await refresh();renderDetail();renderLibrary();updateReaderReadButton();toast(lido?"Capítulo marcado como lido.":"Capítulo marcado como não lido.")}catch(e){toast(e.message)}}

const VIEWS=["library","downloads","integrity","explore","sources","settings","guide"];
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
function settingField(c,inputs){
  const limit=c.tipo==="limite",id="cfg-"+Math.random().toString(36).slice(2,9);
  const input=el("input",{id,type:"number",step:limit?"1":"0.5",min:c.minimo,max:c.maximo,value:c.valor,inputmode:limit?"numeric":"decimal"});
  const warn=el("div",{class:"cfg-warn",role:"status"},ic("alert","sm"),limit?"Acima do recomendado: maior risco de bloqueio.":"Abaixo do recomendado: maior risco de bloqueio.");
  const check=()=>{const v=Number(input.value);warn.hidden=input.value===""||(limit?v<=c.recomendado:v>=c.recomendado)};
  input.addEventListener("input",check);inputs[c.chave]={input,check,recomendado:c.recomendado};check();
  return el("div",{class:"cfg-row"},
    el("div",{class:"cfg-text"},el("label",{for:id},c.rotulo),el("p",{},c.ajuda),warn),
    el("div",{class:"cfg-control"},
      el("div",{class:"cfg-input"},input,el("span",{},limit?"capítulos":"segundos")),
      el("div",{class:"cfg-refs"},el("span",{class:"ref min"},"Mínimo ",el("b",{},String(c.minimo))),el("span",{class:"ref rec"},"Recomendado ",el("b",{},String(c.recomendado))))));
}
let settingsTab=null,settingsData=[];
function filterSettings(){const q=($("#settings-filter")?.value||"").trim().toLowerCase();for(const b of document.querySelectorAll(".cfg-tab"))b.hidden=!!q&&!b.dataset.name.includes(q)}
function showSettingsTab(id){
  settingsTab=id;const f=settingsData.find(x=>x.id===id);if(!f)return;
  for(const b of document.querySelectorAll(".cfg-tab")){const on=b.dataset.id===id;b.classList.toggle("active",on);b.setAttribute("aria-selected",String(on));b.tabIndex=on?0:-1}
  const inputs={},group=(tipo,title)=>el("div",{class:"cfg-group"},el("h3",{},title),...f.campos.filter(c=>(c.tipo||"tempo")===tipo).map(c=>settingField(c,inputs)));
  const save=async()=>{try{const r=await api("/api/config/salvar",{fonte:f.id,valores:Object.fromEntries(Object.entries(inputs).map(([k,x])=>[k,x.input.value]))});toast("Configuração de "+f.nome+" salva.","ok");renderSettings(r.fontes);refresh()}catch(e){toast(e.message,"err")}};
  $("#settings-list").replaceChildren(el("section",{class:"cfg-panel","aria-label":f.nome},el("h2",{},f.nome),
    group("limite","Limites de download"),group("tempo","Velocidade"),
    el("div",{class:"cfg-actions"},
      el("button",{onclick:()=>{for(const x of Object.values(inputs)){x.input.value=x.recomendado;x.check()}toast("Valores recomendados preenchidos. Clique em Salvar para aplicar.")}},"Usar recomendados"),
      el("button",{class:"primary",onclick:save},"Salvar"))));
}
async function renderSettings(fontes){
  try{
    settingsData=fontes||(await api("/api/config/ler",{})).fontes;
    $("#settings-tabs").replaceChildren(...settingsData.map(f=>el("button",{class:"cfg-tab",role:"tab","data-id":f.id,"data-name":f.nome.toLowerCase(),onclick:()=>showSettingsTab(f.id),
      onkeydown:e=>{const step={ArrowDown:1,ArrowRight:1,ArrowUp:-1,ArrowLeft:-1}[e.key];if(!step)return;e.preventDefault();const tabs=[...document.querySelectorAll(".cfg-tab:not([hidden])")],n=tabs[(tabs.indexOf(e.currentTarget)+step+tabs.length)%tabs.length];n.focus();showSettingsTab(n.dataset.id)}},f.nome)));
    $("#settings-filter").closest(".search").hidden=settingsData.length<7;
    showSettingsTab(settingsData.some(f=>f.id===settingsTab)?settingsTab:settingsData[0]?.id);
    filterSettings();
  }catch(e){toast(e.message,"err")}
}
$("#settings-filter").addEventListener("input",filterSettings);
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
function stat(label,value,note){return el("div",{class:"stat"},el("div",{class:"label"},label),el("strong",{},value),el("small",{},note))}
async function pollDownload(){pollTimer=null;try{const d=await api("/api/download");renderDownloadData(d);if(page==="downloads")renderQueue();if(d.rodando||d.fila_ativa){pollTimer=setTimeout(pollDownload,1000);if(tick++%3===0)await refresh()}else{await refresh();await refreshDetailChapters();if(page==="downloads")renderQueue()}}catch(_){pollTimer=setTimeout(pollDownload,2500)}}
const jobCards=new Map();
const RESULT_LABEL={completed:"Concluído",failed:"Terminou com falhas",paused_limit:"Parado: limite atingido",blocked:"Interrompido: acesso bloqueado",cancelled:"Cancelado"};
async function pauseDownload(fonte,pausar){try{await api("/api/fila/pausar",{fonte,pausar});toast(pausar?"Download pausado. A página em curso termina antes de parar.":"Download retomado.","ok");ensurePoll()}catch(e){toast(e.message,"err")}}
async function cancelDownload(fonte,nome){if(!await askConfirm("Cancelar o download de "+nome+"?","Interrompe após a operação em curso. Os arquivos já baixados ficam.","Cancelar download",true))return;try{await api("/api/fila/cancelar-atual",{fonte});toast("Cancelamento solicitado.","ok")}catch(e){toast(e.message,"err")}}
function jobCard(){
  const name=el("span",{class:"badge accent"}),work=el("h3",{}),status=el("span",{class:"pill"}),current=el("p",{class:"job-current"}),log=el("pre",{class:"job-log"});
  const pause=el("button",{}),cancel=el("button",{class:"danger"},"Cancelar");
  const card=el("article",{class:"downloadcard job"},el("div",{class:"job-head"},name,work,status),current,el("div",{class:"queue-actions"},pause,cancel),el("details",{open:true},el("summary",{},"Log desta fonte"),log));
  return{card,name,work,status,current,log,pause,cancel};
}
function renderDownloadData(d){
  const box=$("#download-jobs"),jobs=d.jobs||[];
  for(const[key,ui]of jobCards)if(!jobs.some(x=>x.fonte===key)){ui.card.remove();jobCards.delete(key)}
  box.querySelector(".empty")?.remove();
  for(const job of jobs){
    let ui=jobCards.get(job.fonte);if(!ui){ui=jobCard();jobCards.set(job.fonte,ui);box.append(ui.card)}
    const r=job.resultado;
    ui.name.textContent=job.nome;ui.work.textContent=job.obra||"Download";
    ui.status.textContent=job.rodando?(job.pausado?"Pausado":"Baixando"):r?(RESULT_LABEL[r.status]||r.status):"Encerrado";
    ui.status.className="pill "+(job.rodando?(job.pausado?"warn":"gold"):r?.status==="completed"?"ok":"");
    ui.current.textContent=job.rodando?(job.pausado?"Pausado. Clique em Continuar para retomar.":job.atual||"Trabalhando…"):(r?.reason||"");
    ui.pause.hidden=ui.cancel.hidden=!job.rodando;
    ui.pause.textContent=job.pausado?"Continuar":"Pausar";ui.pause.className=job.pausado?"primary":"";
    ui.pause.onclick=()=>pauseDownload(job.fonte,!job.pausado);ui.cancel.onclick=()=>cancelDownload(job.fonte,job.nome);
    const atEnd=ui.log.scrollTop+ui.log.clientHeight>=ui.log.scrollHeight-8,text=(job.linhas||[]).concat(job.atual?[job.atual]:[]).join("\n")||"Sem mensagens ainda.";
    if(ui.log.textContent!==text){ui.log.textContent=text;if(atEnd)ui.log.scrollTop=ui.log.scrollHeight}
  }
  if(!jobs.length)box.append(el("div",{class:"empty compact"},d.fila_ativa?"Fila ativa, aguardando.":"Nenhum download em andamento."));
  const running=jobs.filter(x=>x.rodando);
  $("#pause-all").hidden=!running.length;
  const allPaused=running.length&&running.every(x=>x.pausado);
  $("#pause-all").textContent=allPaused?"Continuar todos":"Pausar todos";$("#pause-all").onclick=()=>pauseDownload("",!allPaused);
}
async function renderDownloads(){let d={};try{d=await api("/api/download")}catch(_){}renderDownloadData(d);let falhas=0;try{falhas=(await api("/api/fila")).tasks.filter(t=>t.status!=="pending"&&t.status!=="running").length}catch(_){}const jobs=(d.jobs||[]).filter(x=>x.rodando);$("#download-stats").replaceChildren(stat("Estado",d.rodando?"Em andamento":(d.fila_ativa?"Fila ativa":"Pronto"),"gerenciador"),stat("Downloads ativos",fmt(jobs.length),"um por fonte"),stat("Bloqueio",activeBlocks().length?"Ativo":"Não","controle de acesso"),stat("Falhas",fmt(falhas),"na fila"));await renderQueue()}
async function renderQueue(){const box=$("#queue-list");if(!box)return;try{const d=await api("/api/fila");const names={pending:"Aguardando",running:"Baixando",failed:"Falhou",interrupted:"Interrompida",paused_limit:"Pausada pelo limite"},tasks=d.tasks||[];box.replaceChildren();for(const t of tasks){const alvo=t.mode!=="intervalo"?"Obra inteira":String(t.start)===String(t.end)?"Capítulo "+t.start:"Capítulos "+t.start+"–"+t.end;box.append(el("div",{class:"queue-item"},el("div",{},el("strong",{},t.work_name),el("small",{},alvo+(t.last_result?.reason?" · "+t.last_result.reason:""))),el("div",{class:"queue-actions"},el("span",{class:"pill "+(t.status==="pending"?"":"warn")},names[t.status]||t.status),el("button",{class:"iconbtn quiet","aria-label":"Subir na fila",title:"Subir na fila",onclick:()=>queueMove(t.id,-1)},ic("up","sm")),el("button",{class:"iconbtn quiet","aria-label":"Descer na fila",title:"Descer na fila",onclick:()=>queueMove(t.id,1)},ic("down","sm")),t.status==="failed"?null:el("button",{class:"quiet danger",onclick:()=>queueCancel(t.id)},"Cancelar"))))}$("#queue-clear").disabled=!tasks.length;if(!tasks.length)box.append(el("div",{class:"empty compact"},"Nada em fila."))}catch(e){box.replaceChildren(el("p",{class:"danger"},e.message))}}
function showAddError(e){
  const d=e.detalhe;if(!d)return toast(e.message,"err");
  const texto=[["Erro",d.erro],["Endereço",d.url],["Código HTTP",d.http_status],["Termo detectado",d.indicador],["Trecho da página",d.trecho],["Falha anterior (sem navegador)",d.erro_nativo],["Log",d.log]].filter(x=>x[1]).map(x=>x[0]+": "+x[1]).join("\n");
  const fundo=el("div",{class:"errorback"},el("div",{class:"errorbox",role:"alertdialog"},
    el("h3",{},"Não foi possível adicionar a obra"),el("p",{},d.causa),
    el("ul",{},...d.sugestoes.map(s=>el("li",{},s))),
    el("details",{},el("summary",{},"Detalhes técnicos"),el("pre",{},texto)),
    el("div",{class:"queue-actions"},
      el("button",{onclick:()=>navigator.clipboard.writeText(texto).then(()=>toast("Relatório copiado.","ok"))},"Copiar relatório"),
      el("button",{class:"primary",onclick:()=>fundo.remove()},"Fechar"))));
  document.body.append(fundo);
}
function askConfirm(title,text,ok,destructive=true){const m=$("#confirm-modal"),yes=$("#confirm-yes"),no=$("#confirm-no");$("#confirm-title").textContent=title;$("#confirm-text").textContent=text;yes.textContent=ok;yes.className=destructive?"destructive":"primary";m.hidden=false;no.focus();return new Promise(res=>{const done=v=>{m.hidden=true;document.removeEventListener("keydown",key);res(v)},key=e=>{if(e.key==="Escape")done(false)};yes.onclick=()=>done(true);no.onclick=()=>done(false);m.onclick=e=>{if(e.target===m)done(false)};document.addEventListener("keydown",key)})}
async function downloadNow(c){try{const d=await api("/api/fila/baixar-agora",{obra:selected,numero:String(c.numero)});toast(d.pausado?"O download desta fonte está pausado. Continue em Downloads para baixar.":d.repetido?"O capítulo "+c.numero+" já está na vez.":d.na_frente?"Capítulo "+c.numero+" na fila: "+d.na_frente+" antes dele.":"Baixando o capítulo "+c.numero+"…","ok");ensurePoll();await renderQueue();await refresh()}catch(e){toast(e.message,"err")}}
async function deleteChapter(c){const obra=selected;if(!await askConfirm("Apagar o capítulo "+c.numero+"?","Os arquivos baixados deste capítulo serão excluídos do computador. Ele continua na lista e pode ser baixado de novo.","Apagar capítulo"))return;try{await api("/api/capitulos/apagar",{obra,numero:String(c.numero)});toast("Capítulo "+c.numero+" apagado.","ok");await refresh();await refreshDetailChapters()}catch(e){toast(e.message,"err")}}
async function deleteWork(i,name){if(!await askConfirm('Apagar "'+name+'" permanentemente?',"Exclui os capítulos baixados, a capa, os metadados, o histórico de leitura e as tarefas em fila desta obra. Não dá para desfazer.","Apagar obra"))return;try{await api("/api/obras/apagar",{obra:i,confirmacao:name});try{localStorage.removeItem("mneme-ch:"+name)}catch(_){}selected=null;metadata=null;chapters=[];uiKey="";nav("library");await refresh();toast("Obra apagada.","ok")}catch(e){toast(e.message,"err")}}
async function queueClear(){if(!await askConfirm("Limpar a fila?","Todas as tarefas em fila serão removidas. O download em andamento continua e os arquivos já baixados ficam.","Limpar fila"))return;try{await api("/api/fila/limpar",{});toast("Fila limpa.","ok");await renderQueue()}catch(e){toast(e.message,"err")}}
async function queueCancel(id){try{await api("/api/fila/cancelar",{id});renderQueue();toast("Tarefa cancelada.")}catch(e){toast(e.message)}}
async function queueMove(id,delta){try{await api("/api/fila/mover",{id,delta});renderQueue()}catch(e){toast(e.message)}}
async function queueStart(){try{await api("/api/fila/iniciar",{});toast("Fila iniciada.");ensurePoll();await renderQueue();await refresh()}catch(e){toast(e.message)}}
async function queueRetry(){try{const d=await api("/api/fila/repetir-falhas",{});toast(d.reprogramadas+" tarefa(s) recolocada(s) na fila.");await renderQueue()}catch(e){toast(e.message)}}
async function markAllRead(){const xs=chapters.filter(c=>c.baixadas>0&&!c.lido);if(!xs.length)return toast("Não há capítulos disponíveis não lidos.");if(!await askConfirm("Marcar capítulos como lidos?","Marcar "+xs.length+" capítulo(s) disponível(is) como lidos?","Marcar como lidos",false))return;try{await api("/api/leitura/marcar-lote",{obra:selected,numeros:xs.map(x=>String(x.numero)),lido:true});xs.forEach(x=>x.lido=true);await refresh();renderDetail();toast("Capítulos marcados como lidos.","ok")}catch(e){toast(e.message,"err")}}
async function updateMap(i){if(!await askConfirm("Atualizar mapa de capítulos?","A lista de capítulos será consultada novamente na fonte original.","Atualizar mapa",false))return;try{const d=await api("/api/obras/atualizar-mapa",{obra:i});toast("Mapa atualizado: "+d.capitulos+" capítulos.","ok");await refresh();if(selected===i)await openWork(i)}catch(e){toast(e.message,"err")}}
async function openFolder(i){try{await api("/api/obras/abrir-pasta",{obra:i});toast("Pasta solicitada ao sistema.")}catch(e){toast(e.message)}}
async function removeWork(i,name){if(!await askConfirm('Remover "'+name+'" do catálogo?',"A obra sairá da lista do Μνήμη, mas todos os capítulos e arquivos baixados continuarão preservados na pasta do computador.","Remover do catálogo"))return;try{await api("/api/obras/remover",{obra:i,confirmacao:name});selected=null;nav("library");await refresh();toast("Obra removida do catálogo; arquivos preservados.","ok")}catch(e){toast(e.message,"err")}}
function renderIntegrity(){const obs=state?.obras||[];$("#integrity-stats").replaceChildren(stat("Obras",fmt(obs.length),"catalogadas"),stat("Com erro",fmt(obs.filter(o=>o.erro).length),"erros reportados"),stat("Capítulos completos",fmt(obs.reduce((a,o)=>a+o.ok,0)),"marcados como completos"));$("#integrity-list").replaceChildren(...(obs.length?obs.map(o=>el("div",{class:"integrity-row"},el("div",{class:"integrity-ico"+(o.erro?" bad":"")},ic(o.erro?"alert":"shield")),el("div",{},el("div",{class:"listname"},workTitle(o)),el("div",{class:"muted"},o.erro||fmt(o.ok)+" de "+fmt(o.total)+" completos")),el("div",{class:"queue-actions"},el("button",{"data-tip":"Só confere: conta os capítulos completos e incompletos. Não move nem apaga nada.",onclick:()=>runIntegrity(o.i,false)},"Verificar"),el("button",{"data-tip":"Corrige: move arquivos inválidos ou interrompidos para a quarentena (não apaga) e ajusta as marcas de capítulo completo.",onclick:()=>runIntegrity(o.i,true)},"Reconciliar")))):[el("div",{class:"empty compact"},"Nenhuma obra no catálogo.")]))}
async function runIntegrity(i,apply){if(apply&&!await askConfirm("Reconciliar integridade?","A reconciliação pode mover arquivos inválidos para quarentena e ajustar marcadores no catálogo.","Reconciliar"))return;try{const d=await api("/api/integridade/"+(apply?"reconciliar":"verificar"),{obra:i,aplicar:!!apply});toast(apply?"Reconciliação concluída.":"Verificação: "+(d.completos||0)+" completos, "+(d.incompletos||0)+" incompletos.");await refresh()}catch(e){toast(e.message)}}
function safeInline(html){const tpl=document.createElement("template");tpl.innerHTML=html;const out=document.createDocumentFragment();const ok={EM:"em",STRONG:"strong",U:"u",S:"s",SUB:"sub",BR:"br"};(function walk(src,dst){for(const n of src.childNodes){if(n.nodeType===3)dst.append(document.createTextNode(n.nodeValue));else if(n.nodeType===1){if(n.tagName==="SUP"){const f=n.dataset.fn||"";if(/^\d{1,3}$/.test(f)){const e=document.createElement("sup");e.className="fnref";e.dataset.fn=f;e.textContent=f;dst.append(e)}}else if(n.tagName==="SCRIPT"||n.tagName==="STYLE"){}else if(ok[n.tagName]){const e=document.createElement(ok[n.tagName]);if(n.tagName!=="BR")walk(n,e);dst.append(e)}else walk(n,dst)}}})(tpl.content,out);return out}
function whenText(v){if(!v)return"";const d=new Date(v);return isNaN(d)?String(v):d.toLocaleString("pt-BR")}
function renderComments(host,d){host.replaceChildren(el("h3",{},"Comentários ("+fmt(d.total||0)+")"));if(d.coletado_em_utc)host.append(el("p",{class:"muted"},"Coletados em "+whenText(d.coletado_em_utc)+". Podem conter spoilers."));if(d.aviso)host.append(el("p",{class:"muted"},d.aviso));if(!(d.comentarios||[]).length){host.append(el("p",{class:"muted"},"Nenhum comentário salvo para este capítulo."));return}const build=(c,depth)=>{const item=el("div",{class:"ncomment"+(depth?" reply":"")});const meta=[whenText(c.data),c.likes?"👍 "+c.likes:null].filter(Boolean).join(" · ");item.append(el("div",{class:"nchead"},el("strong",{},c.autor||"Anônimo"),el("span",{class:"muted"},meta)));const body=el("div",{class:"ncbody"},...(c.texto||[]).map(t=>el("p",{},t)));if(c.spoiler){body.classList.add("spoilerhide");const b=el("button",{class:"quiet",onclick:()=>{body.classList.remove("spoilerhide");b.remove()}},"Mostrar spoiler");item.append(b)}item.append(body);for(const r of c.respostas||[])item.append(build(r,depth+1));return item};for(const c of d.comentarios)host.append(build(c,0))}
async function readNovel(c,box){try{const d=await api("/api/novel/"+selected+"/"+encodeURIComponent(c.pasta));const art=el("article",{class:"novel"});art.append(el("h1",{},d.titulo||("Capítulo "+c.numero)));const credit=[d.autor?"Autor: "+d.autor:null,d.tradutor?"Tradução: "+d.tradutor:null,d.palavras?fmt(d.palavras)+" palavras":null].filter(Boolean).join(" · ");if(credit)art.append(el("p",{class:"novelcredit"},credit));for(const b of d.blocos||[]){if(b.t==="hr"){art.append(el("hr"));continue}const e=el(b.t==="h"?"h3":b.t==="q"?"blockquote":"p");e.append(safeInline(b.h||""));art.append(e)}if((d.notas||[]).length){const ol=el("ol",{class:"novelnotes"});for(const n of d.notas){const li=el("li",{id:"nota-"+n.n,value:n.n});li.append(safeInline(n.h||""));ol.append(li)}art.append(el("h4",{},"Notas do tradutor"),ol)}art.addEventListener("click",ev=>{const r=ev.target.closest&&ev.target.closest("sup.fnref");if(!r)return;const t=art.querySelector("#nota-"+r.dataset.fn);if(t){if($("#reader-pages").classList.contains("paged"))revealInPager(t);else t.scrollIntoView({block:"center",behavior:"smooth"});t.classList.add("flash");setTimeout(()=>t.classList.remove("flash"),1600)}});const com=el("section",{class:"novelcomments"});if(d.tem_comentarios){const b=el("button",{onclick:async()=>{b.disabled=true;b.textContent="Carregando…";try{renderComments(com,await api("/api/novel/"+selected+"/"+encodeURIComponent(c.pasta)+"/comentarios"))}catch(e){b.disabled=false;b.textContent="Mostrar comentários";toast(e.message)}}},"Mostrar comentários (podem conter spoilers)");com.append(b)}else com.append(el("p",{class:"muted"},"Comentários não baixados para este capítulo."));art.append(com);box.replaceChildren(art,readerEndEl());box.scrollTop=0;setupPager(0);await restoreReaderPosition(c,box,false)}catch(e){box.replaceChildren(emptyState("alert","Não foi possível abrir o capítulo",e.message));rdReady=true}}
function isNovelSel(){return state?.obras?.find(x=>x.i===selected)?.content_type==="novel"}
function activeBlocks(){const out=[];const l=state?.bloqueio;if(l?.ativo)out.push({...l,fonte:"lycantoons",nome:"LycanToons"});for(const[id,f]of Object.entries(state?.fontes||{})){if(id!=="lycantoons"&&f?.bloqueio?.ativo)out.push({...f.bloqueio,fonte:id,nome:f.nome||id})}return out}
function workBlocked(i){const f=state?.obras?.find(x=>x.i===i)?.fonte||"lycantoons";return f==="lycantoons"?!!state?.bloqueio?.ativo:!!state?.fontes?.[f]?.bloqueio?.ativo}
async function toggleComments(i,ativo){try{await api("/api/obras/comentarios",{obra:i,ativo});toast(ativo?"Comentários ligados.":"Comentários desligados.");await refresh()}catch(e){toast(e.message)}}
/* ==========================================================================
   Leitores. Um contêiner (#leitor) com duas experiências:
   data-kind="novel" (texto) e data-kind="manga" (imagens).
   ========================================================================== */
const RD_KEY="mneme-reader-prefs";
const RD_DEFAULTS={novel:{size:19,line:1.8,measure:"medium",font:"serif",theme:"dark",align:"left",para:"normal",layout:"single",eink:"flash"},comic:{width:"narrow",gap:"none"}};
function loadReaderPrefs(){
  let s={};try{s=JSON.parse(localStorage.getItem(RD_KEY)||"{}")||{}}catch(_){}
  try{const f=Number(localStorage.getItem("mneme-novel-font"));if(f&&!s.novel)s.novel={size:Math.min(30,Math.max(14,f))}}catch(_){}
  return{novel:{...RD_DEFAULTS.novel,...(s.novel||{})},comic:{...RD_DEFAULTS.comic,...(s.comic||{})}};
}
let readerPrefs=loadReaderPrefs(),rdReady=false,rdQuietUntil=0,rdLastTop=0,rdSegs=[],rdAppending=false,rdMarked=new Set(),rdDirty=false,rdSession=0;
function saveReaderPrefs(){try{localStorage.setItem(RD_KEY,JSON.stringify(readerPrefs))}catch(_){}}
function readerKind(){return $("#leitor").dataset.kind}
function applyReaderPrefs(){
  const r=$("#leitor");
  if(r.dataset.kind==="novel"){
    const p=readerPrefs.novel;
    Object.assign(r.dataset,{theme:p.theme,font:p.font,measure:p.measure,align:p.align,para:p.para});
    delete r.dataset.width;delete r.dataset.gap;
    r.style.setProperty("--rd-size",p.size+"px");r.style.setProperty("--rd-line-height",String(p.line));
  }else{
    const p=readerPrefs.comic;
    Object.assign(r.dataset,{theme:"dark",width:p.width,gap:p.gap});
    for(const k of["font","measure","align","para"])delete r.dataset[k];
  }
}
function setChrome(on){const r=$("#leitor");r.dataset.chrome=on?"on":"off";if(!on)closeReaderPanel()}
function closeReaderPanel(){const p=$("#reader-panel");if(p)p.hidden=true;$("#reader-settings")?.setAttribute("aria-expanded","false")}
function rdSeg(opts,cur,pick){const g=el("div",{class:"segmented",role:"group"});for(const[v,t]of opts){const b=el("button",{type:"button",class:v===cur?"active":"","aria-pressed":String(v===cur),onclick:()=>{pick(v);for(const x of g.children){const on=x===b;x.classList.toggle("active",on);x.setAttribute("aria-pressed",String(on))}}},t);g.append(b)}return g}
function rdRow(label,control){return el("div",{class:"rd-row"},el("div",{class:"rd-label"},label),control)}
function buildReaderPanel(){
  const panel=$("#reader-panel"),k=readerKind(),g=readerPrefs[k==="novel"?"novel":"comic"];
  const set=(key,val)=>{const at=k==="novel"?readerRatio():0;g[key]=val;saveReaderPrefs();applyReaderPrefs();if(k==="novel"){setupPager(at);buildReaderPanel()}};
  const rows=[];
  if(k==="novel"){
    const out=el("output",{"aria-live":"polite"},g.size+" px");
    const step=d=>{set("size",Math.min(30,Math.max(14,g.size+d)));out.textContent=g.size+" px"};
    rows.push(rdRow("Tamanho da letra",el("div",{class:"rd-stepper"},el("button",{type:"button","aria-label":"Diminuir a letra",title:"Diminuir a letra",onclick:()=>step(-1)},"A−"),out,el("button",{type:"button","aria-label":"Aumentar a letra",title:"Aumentar a letra",onclick:()=>step(1)},"A+"))));
    const sw=el("div",{class:"rd-swatches",role:"group","aria-label":"Tema de leitura"});
    for(const[v,t]of[["dark","Escuro"],["black","Preto"],["sepia","Sépia"],["paper","Papel"],["kindle","Kindle"]]){const b=el("button",{type:"button",class:"rd-swatch"+(g.theme===v?" active":""),"data-theme":v,"aria-pressed":String(g.theme===v),title:t,onclick:()=>{set("theme",v);for(const x of sw.children){const on=x===b;x.classList.toggle("active",on);x.setAttribute("aria-pressed",String(on))}}},"Aa",el("small",{style:{fontWeight:"500",fontSize:"10px"}},t));sw.append(b)}
    rows.push(rdRow("Tema",sw));
    if(g.theme==="kindle")rows.push(rdRow("Atualização da tela E-Ink",rdSeg([["flash","Com piscada"],["soft","Sem piscada"]],g.eink,v=>set("eink",v))));
    rows.push(rdRow("Formato",rdSeg([["single","Uma coluna"],["spread","Livro aberto"]],g.layout,v=>set("layout",v))));
    rows.push(rdRow("Fonte",rdSeg([["serif","Serifada"],["sans","Sem serifa"]],g.font,v=>set("font",v))));
    rows.push(rdRow("Largura da coluna",rdSeg([["narrow","Estreita"],["medium","Média"],["wide","Larga"]],g.measure,v=>set("measure",v))));
    rows.push(rdRow("Altura da linha",rdSeg([["1.55","Compacta"],["1.8","Normal"],["2.05","Ampla"]],String(g.line),v=>set("line",Number(v)))));
    rows.push(rdRow("Espaço entre parágrafos",rdSeg([["tight","Curto"],["normal","Normal"],["loose","Amplo"]],g.para,v=>set("para",v))));
    rows.push(rdRow("Alinhamento",rdSeg([["left","Esquerda"],["justify","Justificado"]],g.align,v=>set("align",v))));
  }else{
    rows.push(rdRow("Largura das páginas",rdSeg([["narrow","Estreita"],["wide","Larga"],["full","Total"]],g.width,v=>set("width",v))));
    rows.push(rdRow("Espaço entre páginas",rdSeg([["none","Nenhum"],["small","Pequeno"],["large","Grande"]],g.gap,v=>set("gap",v))));
    rows.push(el("div",{class:"rd-row"},el("p",{class:"muted",style:{color:"var(--rd-chrome-muted)"}},"Clique ou toque na página para ocultar ou mostrar as barras.")));
  }
  panel.replaceChildren(...rows);
}
function updateReaderReadButton(){
  const c=chapters[readerIndex],b=$("#reader-mark-read");if(!b||!c)return;
  b.classList.toggle("isread",!!c.lido);b.setAttribute("aria-pressed",String(!!c.lido));
  b.title=c.lido?"Lido. Clique para desmarcar":"Marcar este capítulo como lido";b.setAttribute("aria-label",c.lido?"Capítulo lido. Desmarcar":"Marcar capítulo como lido");
  b.querySelector(".lbl").textContent=c.lido?"Lido":"Marcar como lido";
  const e=document.querySelector(".rd-end-read");if(e)e.textContent=c.lido?"Desmarcar como lido":"Marcar como lido";
}
/* Paginação (livro aberto e Kindle): o texto é dividido em colunas e viramos uma tela por vez */
const pager={at:0,total:1,step:0,turns:0,busy:false,openAtEnd:false,observer:null};
function isPaged(){const p=readerPrefs.novel;return readerKind()==="novel"&&(p.layout==="spread"||p.theme==="kindle")}
function resetPager(){pager.observer?.disconnect();pager.observer=null;pager.at=0;pager.total=1;pager.busy=false;const box=$("#reader-pages");box.classList.remove("paged")}
function setupPager(ratio){
  const box=$("#reader-pages"),art=box.querySelector("article.novel");if(!art)return;
  const end=box.querySelector(".rd-end");
  if(!isPaged()){
    if(!box.classList.contains("paged"))return;
    resetPager();art.removeAttribute("style");box.replaceChildren(art,...(end?[end]:[]));
    rdQuietUntil=performance.now()+600;box.scrollTop=(box.scrollHeight-box.clientHeight)*ratio;return;
  }
  if(!box.classList.contains("paged")){
    const view=el("div",{class:"book"});if(end)art.append(end);box.replaceChildren(view);view.append(art);box.classList.add("paged");box.scrollTop=0;
    let timer=0;pager.observer=new MutationObserver(()=>{clearTimeout(timer);timer=setTimeout(()=>paginate(readerRatio()),80)});pager.observer.observe(art,{childList:true,subtree:true});
  }
  paginate(ratio);
}
function paginate(ratio){
  const box=$("#reader-pages"),view=box.querySelector(".book");if(!view)return;
  const art=view.querySelector("article.novel"),two=readerPrefs.novel.layout==="spread"&&box.clientWidth>=820,gap=two?96:48;
  view.classList.toggle("two",two);view.querySelector(".eink-ghost")?.remove();
  art.style.columnCount=two?"2":"1";art.style.columnGap=gap+"px";art.style.height=view.clientHeight+"px";art.style.transform="none";
  pager.step=view.clientWidth+gap;pager.total=Math.max(1,Math.ceil((art.scrollWidth+gap)/pager.step-.05));
  showSpread(Math.round(ratio*(pager.total-1)));
}
function showSpread(n){
  const art=$("#reader-pages .book article.novel");if(!art)return;
  pager.at=Math.min(pager.total-1,Math.max(0,n));
  art.style.transform="translateX("+(-pager.at*pager.step)+"px)";
  updateReaderProgress(pager.total>1?pager.at/(pager.total-1):1,(pager.at+1)+"/"+pager.total);
  if(rdReady){clearTimeout(positionSaveTimer);positionSaveTimer=setTimeout(saveReaderPositionNow,700)}
}
function revealInPager(node){const art=$("#reader-pages .book article.novel");showSpread(Math.floor((node.getBoundingClientRect().left-art.getBoundingClientRect().left)/pager.step))}
function turnPage(dir){
  if(pager.busy||!rdReady)return;
  const next=pager.at+dir;
  if(next>=pager.total){if(neighbor(1)>=0)$("#reader-next").click();return}
  if(next<0){if(neighbor(-1)>=0){pager.openAtEnd=true;$("#reader-prev").click()}return}
  if(readerPrefs.novel.theme!=="kindle"){setChrome(false);showSpread(next);return}
  einkTurn(next);
}
/* E-Ink: atraso de atualização, piscada (parcial a cada página, completa a cada 6) e "fantasma" da página anterior */
function einkTurn(next){
  const view=$("#reader-pages .book"),art=view.querySelector("article.novel"),session=rdSession;
  const calm=readerPrefs.novel.eink!=="flash"||matchMedia("(prefers-reduced-motion: reduce)").matches;
  pager.busy=true;pager.turns++;setChrome(false);
  view.querySelector(".eink-ghost")?.remove();
  const ghost=art.cloneNode(true);ghost.classList.add("eink-ghost");ghost.setAttribute("aria-hidden","true");for(const x of ghost.querySelectorAll("[id]"))x.removeAttribute("id");
  const full=!calm&&pager.turns%6===0,leitor=$("#leitor");
  if(!calm)leitor.dataset.flash=full?"black":"partial";
  const finish=()=>{if(session!==rdSession)return;delete leitor.dataset.flash;view.append(ghost);showSpread(next);pager.busy=false};
  if(full)setTimeout(()=>{leitor.dataset.flash="white";setTimeout(finish,120)},120);
  else setTimeout(finish,calm?160:110);
}
(()=>{
  const box=$("#reader-pages");let wheelAt=0,touch=null,resize=0;
  box.addEventListener("wheel",e=>{if(!box.classList.contains("paged"))return;e.preventDefault();if(Math.abs(e.deltaY)<20||performance.now()-wheelAt<350)return;wheelAt=performance.now();turnPage(e.deltaY>0?1:-1)},{passive:false});
  box.addEventListener("touchstart",e=>{touch=e.touches[0].clientX},{passive:true});
  box.addEventListener("touchend",e=>{if(touch===null||!box.classList.contains("paged"))return;const d=e.changedTouches[0].clientX-touch;touch=null;if(Math.abs(d)>50){e.preventDefault();turnPage(d<0?1:-1)}});
  window.addEventListener("resize",()=>{clearTimeout(resize);resize=setTimeout(()=>{if(box.classList.contains("paged"))paginate(readerRatio())},150)});
})();
function neighbor(step){for(let i=readerIndex+step;i>=0&&i<chapters.length;i+=step)if(chapters[i].baixadas)return i;return -1}
function updateReaderProgress(ratio,pageInfo){
  const p=$("#reader-progress");if(!p||readerIndex<0)return;
  const pct=Math.min(100,Math.max(0,Math.round((ratio||0)*100)));
  p.textContent="Cap. "+chapters[readerIndex].numero+(pageInfo?" · pág. "+pageInfo:"")+" · "+pct+"%";
  $("#rd-line-fill").style.width=pct+"%";$("#rd-track-fill").style.width=pct+"%";
}
/* Posição (0 a 1) dentro do capítulo atual; na leitura contínua há vários na mesma rolagem */
function readerRatio(){
  const box=$("#reader-pages");
  if(box.classList.contains("paged"))return pager.total>1?pager.at/(pager.total-1):0;
  const seg=rdSegs.find(s=>s.idx===readerIndex);
  if(seg){const bar=rdSegs[0].el.offsetTop,max=seg.el.offsetHeight-box.clientHeight+bar;return max>0?Math.min(1,Math.max(0,(box.scrollTop-seg.el.offsetTop+bar)/max)):0}
  const max=box.scrollHeight-box.clientHeight;return max>0?box.scrollTop/max:0;
}
function saveReaderPositionNow(){clearTimeout(positionSaveTimer);if(readerIndex<0||selected===null||!rdReady)return;const c=chapters[readerIndex];if(c)api("/api/leitura/posicao",{obra:selected,numero:String(c.numero),scroll_ratio:readerRatio()}).catch(()=>{})}
function setReaderTitle(){
  const c=chapters[readerIndex],work=state?.obras?.find(o=>o.i===selected),langs=langsFor(c),novel=work?.content_type==="novel";
  $("#reader-title").textContent=work?workTitle(work):"";
  $("#reader-subtitle").textContent="Capítulo "+c.numero+(novel&&cleanTitle(c)?" · "+cleanTitle(c):"")+(langs.length>1?" · "+langs.join(" / "):"");
  $("#reader-prev").disabled=neighbor(-1)<0;$("#reader-next").disabled=neighbor(1)<0;
}
function nextDownloaded(from){for(let i=from+1;i<chapters.length;i++)if(chapters[i].baixadas)return i;return -1}
async function loadSegment(idx,eager){
  const c=chapters[idx],d=await api("/api/leitor/"+selected+"/"+encodeURIComponent(c.pasta));
  const image=a=>el("img",{loading:eager?"eager":"lazy",decoding:"async",alt:"Capítulo "+c.numero+", página "+a,src:"/img/"+selected+"/"+encodeURIComponent(c.pasta)+"/"+encodeURIComponent(a),onload:e=>{e.currentTarget.classList.add("loaded");onReaderScroll()},onerror:e=>e.currentTarget.classList.add("loaded","broken")});
  const missing=n=>el("div",{class:"rd-missing",role:"note"},ic("alert","lg"),el("strong",{},"Página "+n+" não está disponível"),el("span",{},"Ela não pôde ser baixada. Baixe o capítulo de novo para tentar outra vez."));
  const byNumber=new Map(d.arquivos.map(a=>[parseInt(a,10),a])),pages=[];
  if(d.ausentes?.length)for(let n=1;n<=d.total;n++)pages.push(byNumber.has(n)?image(byNumber.get(n)):missing(n));
  else pages.push(...d.arquivos.map(image));
  const imgs=pages.filter(x=>x.tagName==="IMG");
  return{idx,imgs,pages,el:el("section",{class:"rd-chapter","aria-label":"Capítulo "+c.numero},...(pages.length?pages:[el("p",{class:"rd-note"},"O capítulo "+c.numero+" não tem imagens salvas.")]))};
}
async function appendNextChapter(){
  if(rdAppending||!rdSegs.length)return;
  const session=rdSession,box=$("#reader-pages"),last=rdSegs[rdSegs.length-1],n=nextDownloaded(last.idx);
  if(n<0){if(!box.querySelector(".rd-last"))box.append(el("p",{class:"rd-note rd-last"},"Você chegou ao último capítulo baixado."));return}
  rdAppending=true;
  try{
    const seg=await loadSegment(n,false);
    if(session!==rdSession)return;
    seg.el.prepend(el("h2",{class:"rd-divider"},"Capítulo "+chapters[n].numero));
    box.append(seg.el);rdSegs.push(seg);
  }catch(e){if(session===rdSession){toast(e.message,"err");await new Promise(r=>setTimeout(r,4000))}}
  finally{if(session===rdSession)rdAppending=false}
}
/* Marca como lido quando o fim do capítulo aparece na tela, com todas as páginas carregadas */
function autoMarkRead(){
  const box=$("#reader-pages"),limit=box.getBoundingClientRect().bottom+8;
  for(const seg of rdSegs){
    const c=chapters[seg.idx];
    if(!c||c.lido||rdMarked.has(seg.idx)||!seg.imgs.length||!seg.imgs.every(i=>i.complete&&i.naturalWidth>0))continue;
    if(seg.pages[seg.pages.length-1].getBoundingClientRect().bottom>limit)continue;
    rdMarked.add(seg.idx);c.lido=true;rdDirty=true;updateReaderReadButton();
    api("/api/leitura/marcar",{obra:selected,numero:String(c.numero),lido:true}).catch(e=>{c.lido=false;rdMarked.delete(seg.idx);updateReaderReadButton();toast(e.message,"err")});
  }
}
function followChapter(){
  const box=$("#reader-pages"),y=box.scrollTop+box.clientHeight*.4;
  let seg=rdSegs[0];for(const s of rdSegs)if(s.el.offsetTop<=y)seg=s;
  if(seg.idx!==readerIndex){
    readerIndex=seg.idx;const c=chapters[readerIndex];
    setReaderTitle();updateReaderReadButton();
    history.replaceState(null,"",workRoute()+"/ler/"+encodeURIComponent(c.numero));
    const work=state?.obras?.find(o=>o.i===selected);if(work)work.last_opened=c.numero;
    api("/api/leitura/ultimo",{obra:selected,numero:String(c.numero)}).catch(()=>{});
  }
  return seg;
}
function readerSkeleton(novel){return el("div",{class:"rd-loading",role:"status","aria-label":novel?"Carregando texto":"Carregando páginas"},...(novel?[70,95,88,92,60,0,90,85,94,50]:[100,100,100]).map(w=>w?el("div",{class:"skeleton sk-line",style:novel?{width:w+"%"}:{height:"60vh",borderRadius:"12px"}}):el("div",{style:{height:"12px"}})))}
function readerEndEl(){
  const c=chapters[readerIndex],n=neighbor(1),acts=[];
  if(n>=0)acts.push(el("button",{class:"primary btn-lg",onclick:()=>$("#reader-next").click()},"Próximo capítulo",ic("chev-right","sm")));
  acts.push(el("button",{class:"btn-lg rd-end-read",onclick:()=>c&&setRead(c,!c.lido)},c?.lido?"Desmarcar como lido":"Marcar como lido"));
  return el("section",{class:"rd-end","aria-label":"Fim do capítulo"},ic("check-circle","xl"),el("h3",{},"Fim do capítulo "+(c?c.numero:"")),el("p",{},n>=0?"O próximo capítulo baixado é o "+chapters[n].numero+".":"Não há outro capítulo baixado à frente."),el("div",{class:"rd-end-actions"},...acts));
}
async function restoreReaderPosition(c,box,waitImages){
  const session=rdSession,pos=await api("/api/leitura/posicao?obra="+selected+"&numero="+encodeURIComponent(c.numero)).catch(()=>null);
  let ratio=Number(pos?.scroll_ratio)||0;if(ratio>.98)ratio=0;
  if(ratio>0){
    const seg=rdSegs[0];
    if(waitImages&&seg)await Promise.race([Promise.all(seg.imgs.map(i=>i.complete?1:new Promise(r=>{i.addEventListener("load",r,{once:true});i.addEventListener("error",r,{once:true})}))),new Promise(r=>setTimeout(r,8000))]);
    if(session!==rdSession)return;
    rdQuietUntil=performance.now()+600;
    if(box.classList.contains("paged")){showSpread(Math.round(ratio*(pager.total-1)));rdReady=true;return}
    const bar=seg?seg.el.offsetTop:0,height=seg?seg.el.offsetHeight+bar:box.scrollHeight;
    box.scrollTop=Math.max(0,(height-box.clientHeight)*ratio);
  }
  if(session!==rdSession)return;
  rdReady=true;
  if(box.classList.contains("paged"))showSpread(pager.openAtEnd?pager.total-1:pager.at);
  pager.openAtEnd=false;onReaderScroll();
}
async function openReader(i){
  const c=chapters[i];if(!c)return;readerIndex=i;rdReady=false;rdSegs=[];rdAppending=false;rdLastTop=0;rdMarked=new Set();const session=++rdSession;
  const work=state?.obras?.find(o=>o.i===selected);
  if(work){work.last_opened=c.numero;api("/api/leitura/ultimo",{obra:selected,numero:String(c.numero)}).catch(()=>{})}
  const reader=$("#leitor"),rotaLeitor=workRoute()+"/ler/"+encodeURIComponent(c.numero);
  if(location.hash!==rotaLeitor)history[reader.hidden?"pushState":"replaceState"](null,"",rotaLeitor);
  const nv=work?.content_type==="novel";
  reader.dataset.kind=nv?"novel":"manga";
  applyReaderPrefs();buildReaderPanel();closeReaderPanel();
  $("#reader-settings use").setAttribute("href",nv?"#i-textsize":"#i-width");
  reader.hidden=false;document.body.classList.add("reader-open");setChrome(true);
  let fsPromise=null;
  if(!document.fullscreenElement&&reader.requestFullscreen){try{fsPromise=reader.requestFullscreen();fsPromise?.catch(()=>{})}catch(_){}}
  setReaderTitle();updateReaderReadButton();updateReaderProgress(0);
  const box=$("#reader-pages");resetPager();box.scrollTop=0;box.replaceChildren(readerSkeleton(nv));
  if(nv)await readNovel(c,box);
  else try{
    const eager=!!(await api("/api/leitura/posicao?obra="+selected+"&numero="+encodeURIComponent(c.numero)).catch(()=>null))?.scroll_ratio;
    const seg=await loadSegment(i,eager);
    if(session!==rdSession)return;
    rdSegs=[seg];box.replaceChildren(seg.el);
    await restoreReaderPosition(c,box,eager);
  }catch(e){box.replaceChildren(emptyState("alert","Não foi possível abrir o capítulo",e.message));rdReady=true}
  if(fsPromise){try{await fsPromise}catch(_){}}
  requestAnimationFrame(()=>box.focus({preventScroll:true}));
}
async function closeReader(viaRota){
  if($("#leitor").hidden)return;
  saveReaderPositionNow();rdReady=false;rdSession++;closeReaderPanel();
  if(document.fullscreenElement){try{await document.exitFullscreen()}catch(_){}}
  $("#leitor").hidden=true;document.body.classList.remove("reader-open");$("#reader-pages").replaceChildren();resetPager();rdSegs=[];
  if(rdDirty){rdDirty=false;refresh().then(()=>{renderDetail();renderLibrary()}).catch(()=>{})}
  if(viaRota!==true&&location.hash.includes("/ler/"))history.back();
}
function onReaderScroll(){
  if(readerIndex<0||selected===null||$("#leitor").hidden||$("#reader-pages").classList.contains("paged"))return;
  const box=$("#reader-pages"),top=box.scrollTop,max=box.scrollHeight-box.clientHeight,comic=readerKind()==="manga"&&rdSegs.length>0;
  let pageInfo="";
  if(comic&&rdReady){
    const seg=followChapter(),y=top+box.clientHeight*.4;
    if(seg.pages.length){let n=0;while(n<seg.pages.length-1&&seg.pages[n+1].offsetTop<=y)n++;pageInfo=(n+1)+"/"+seg.pages.length}
    autoMarkRead();
    if(max-top<box.clientHeight*2)appendNextChapter();
  }
  const ratio=readerRatio();
  updateReaderProgress(ratio,pageInfo);
  const d=top-rdLastTop;
  if(Math.abs(d)>14){
    if(performance.now()>rdQuietUntil){if(d>0&&top>120&&top<max-4)setChrome(false);else if(d<0)setChrome(true)}
    rdLastTop=top;
  }
  if(!rdReady)return;
  clearTimeout(positionSaveTimer);
  positionSaveTimer=setTimeout(saveReaderPositionNow,700);
}
(()=>{
  const box=$("#reader-pages"),reader=$("#leitor");let raf=0;
  box.addEventListener("scroll",()=>{if(raf)return;raf=requestAnimationFrame(()=>{raf=0;onReaderScroll()})},{passive:true});
  box.addEventListener("click",e=>{
    if(e.target.closest("button,a,sup,input,select,textarea,.novelcomments,.rd-end,summary"))return;
    if(String(window.getSelection?.()||"").length)return;
    if(!$("#reader-panel").hidden){closeReaderPanel();return}
    if(box.classList.contains("paged")){const x=e.clientX/innerWidth;if(x<.3)return turnPage(-1);if(x>.7)return turnPage(1)}
    setChrome(reader.dataset.chrome!=="on");
  });
  reader.addEventListener("mousemove",e=>{if(reader.dataset.chrome==="off"&&(e.clientY<72||e.clientY>innerHeight-100))setChrome(true)});
  document.addEventListener("pointerdown",e=>{const p=$("#reader-panel");if(!reader.hidden&&p&&!p.hidden&&!e.target.closest("#reader-panel,#reader-settings"))closeReaderPanel()});
})();
$("#reader-close").onclick=()=>closeReader();
$("#reader-settings").onclick=e=>{e.stopPropagation();const p=$("#reader-panel"),open=p.hidden;p.hidden=!open;e.currentTarget.setAttribute("aria-expanded",String(open))};
$("#reader-mark-read").onclick=()=>{const c=chapters[readerIndex];rdMarked.add(readerIndex);if(c)setRead(c,!c.lido)};
$("#reader-prev").onclick=()=>{saveReaderPositionNow();const i=neighbor(-1);if(i>=0)openReader(i)};
$("#reader-next").onclick=()=>{saveReaderPositionNow();const i=neighbor(1);if(i>=0)openReader(i)};
document.addEventListener("keydown",e=>{
  if($("#leitor").hidden)return;
  if(e.key==="Escape"){if(!$("#reader-panel").hidden){closeReaderPanel();return}if(!document.fullscreenElement)closeReader();return}
  if(e.key==="Tab")setChrome(true);
  if(e.target.closest&&e.target.closest("input,textarea,select"))return;
  if($("#reader-pages").classList.contains("paged")){
    if(["ArrowRight","PageDown"," "].includes(e.key)){if(e.key===" "&&e.target.closest?.("button"))return;e.preventDefault();turnPage(1)}
    if(["ArrowLeft","PageUp"].includes(e.key)){e.preventDefault();turnPage(-1)}
    return;
  }
  if(e.key==="ArrowRight")$("#reader-next").click();
  if(e.key==="ArrowLeft")$("#reader-prev").click();
});
async function openMetadata(i=selected,q=""){$("#metadata-modal").hidden=false;$("#metadata-query").value=q;$("#metadata-results").replaceChildren();$("#metadata-results").hidden=false;const target=$("#metadata-target");target.replaceChildren(...(state?.obras||[]).map(o=>el("option",{value:String(o.i),textContent:workTitle(o),selected:i===o.i})));if(i!==null&&i!==undefined)target.value=String(i);$("#metadata-target-label").hidden=!(state?.obras||[]).length;defaultProvider();if(i!==null&&i!==undefined){let m={};try{m=await api("/api/metadados/"+i)}catch(_){}chosenMeta=m;fillMetaForm(m,state?.obras?.find(x=>x.i===i))}setMetaMode("search")}
function defaultProvider(){const ot=state?.obras?.find(o=>o.i===Number($("#metadata-target").value));$("#metadata-provider").value=ot?.content_type==="novel"?(ot.fonte==="illusia"?"illusia":"jikan"):"anilist"}$("#metadata-target").onchange=defaultProvider;$("#metadata-back-search").onclick=()=>{setMetaMode("search");defaultProvider();$("#metadata-query").focus()};if($("#metadata-open"))$("#metadata-open").onclick=()=>openMetadata(null,$("#global-search").value);$("#metadata-close").onclick=$("#metadata-cancel").onclick=()=>$("#metadata-modal").hidden=true;$("#tab-meta-search").onclick=()=>{setMetaMode("search");$("#metadata-query").focus()};$("#tab-meta-edit").onclick=async()=>{const tid=Number($("#metadata-target").value||selected);if(!Number.isNaN(tid)&&$("#metadata-editor").dataset.obra!==String(tid)){let m={};try{m=await api("/api/metadados/"+tid)}catch(_){}chosenMeta=m;fillMetaForm(m,state?.obras?.find(o=>o.i===tid))}setMetaMode("editor")};$("#metadata-search").onclick=async()=>{const q=$("#metadata-query").value.trim();if(!q&&$("#metadata-provider").value!=="illusia")return toast("Digite o nome da obra.");const box=$("#metadata-results");box.replaceChildren(el("p",{class:"muted"},"Consultando…"));try{const d=await api("/api/metadados/buscar",{query:q,provider:$("#metadata-provider").value,obra:Number($("#metadata-target").value)});box.replaceChildren();if(!d.results?.length){box.append(el("div",{class:"empty compact"},"Nenhum resultado encontrado."));return}for(const m of d.results){const row=el("div",{class:"result"},m.cover_url?el("img",{src:m.cover_url,alt:"Capa"}):el("div",{class:"listcover"}),el("div",{},el("strong",{},m.title||"Sem título"),el("p",{},[m.provider,m.title_english,m.year,m.format,m.status,m.country].filter(Boolean).join(" · ")),el("p",{},m.description||"Sem sinopse disponível.")),el("button",{class:"primary",onclick:()=>chooseMetadata(m)},"Selecionar"));box.append(row)}}catch(e){box.replaceChildren(el("p",{class:"danger"},e.message))}};
function setMetaMode(mode){$("#metadata-search-box").hidden=mode!=="search";$("#metadata-editor").hidden=mode!=="editor";$("#tab-meta-search").classList.toggle("active",mode==="search");$("#tab-meta-search").setAttribute("aria-selected",String(mode==="search"));$("#tab-meta-edit").classList.toggle("active",mode==="editor");$("#tab-meta-edit").setAttribute("aria-selected",String(mode==="editor"));$("#metadata-intro").textContent=mode==="editor"?"Edite qualquer campo e salve na obra selecionada.":"Pesquise numa fonte externa para preencher automaticamente ou alterne para Editar campos."}
function setStatus(valor){
  const s=$("#m-status"),k=valor.trim().toLowerCase().replace(/[_-]+/g," ");
  const nome=[[/^(releasing|publishing|ongoing|em andamento|em lançamento|ativ[oa])$/,"Em andamento"],[/^(finished|completed?|conclu[ií]d[oa]|complet[oa]|finalizad[oa])$/,"Concluída"],[/^(hiatus|on hiatus|hiato|em hiato|pausad[oa])$/,"Hiato"],[/^(cancell?ed|discontinued|cancelad[oa]|dropad[oa])$/,"Cancelada"],[/^(not yet released|not yet published|não lançad[oa])$/,"Não lançada"]].find(([r])=>r.test(k))?.[1]||valor;
  s.querySelector("[data-extra]")?.remove();
  if(nome&&![...s.options].some(o=>o.value===nome))s.append(el("option",{value:nome,textContent:nome,"data-extra":""}));
  s.value=nome;
}
function fillMetaForm(m,o){$("#metadata-editor").dataset.obra=String(o?.i);const v=x=>x===null||x===undefined?"":String(x);const type=o?.content_type||m.content_type||"comics";$("#m-title-english").value=v(m.title_english);$("#m-title-native").value=v(m.title_native);$("#m-author").value=v(m.author);$("#m-artist").value=v(m.artist);$("#m-translator").value=v(m.translator);$("#m-year").value=v(m.year);$("#m-country").value=v(m.country);setStatus(v(m.status));$("#m-chapters").value=o?.total??"";$("#m-volumes").value=v(m.volumes);$("#m-genres").value=(m.genres||[]).join(", ");$("#m-cover").value=v(m.cover_url);$("#m-description").value=v(m.description);$("#m-source").value=v(m.source_url);const fonte=o?.fonte;for(const op of $("#m-category").options){const texto=op.value.includes("novel");op.hidden=op.disabled=fonte==="illusia"?!texto:fonte==="lycantoons"&&texto}$("#m-category").value=m.category||(type==="novel"?"novel":"manhwa");$("#m-language").value=m.default_language||o?.idioma_padrao||"pt-BR"}
async function openMetadataEditor(i){selected=i;let m={};try{m=await api("/api/metadados/"+i)}catch(_){}const o=state?.obras?.find(x=>x.i===i);chosenMeta=m;$("#metadata-target").replaceChildren(el("option",{value:String(i),textContent:workTitle(o),selected:true}));$("#metadata-target").value=String(i);$("#metadata-results").replaceChildren();$("#metadata-query").value=workTitle(o);fillMetaForm(m,o);setMetaMode("editor");$("#metadata-modal").hidden=false}
async function chooseMetadata(m){const alvo=Number($("#metadata-target").value);let cur={};try{cur=await api("/api/metadados/"+alvo)}catch(_){}const keep={...cur};for(const[k,x]of Object.entries(m)){if(x!==""&&x!==null&&x!==undefined&&!(Array.isArray(x)&&!x.length))keep[k]=x}chosenMeta=keep;fillMetaForm(keep,state?.obras?.find(o=>o.i===alvo));setMetaMode("editor")}
$("#metadata-save").onclick=async()=>{const targetId=Number($("#metadata-target")?.value);const obraId=!Number.isNaN(targetId)&&$("#metadata-target")?.value!==""?targetId:selected;if(obraId===null||obraId===undefined||Number.isNaN(obraId))return toast("Selecione uma obra antes de salvar os metadados.","err");const m={...(chosenMeta||{}),title:$("#m-title-english").value.trim()||chosenMeta?.title||state?.obras?.find(o=>o.i===obraId)?.nome||"",author:$("#m-author").value,artist:$("#m-artist").value,year:$("#m-year").value,genres:$("#m-genres").value.split(",").map(x=>x.trim()).filter(Boolean),cover_url:$("#m-cover").value,description:$("#m-description").value,source_url:$("#m-source").value,content_type:$("#m-category").value.includes("novel")?"novel":"comics",category:$("#m-category").value,default_language:$("#m-language").value,title_english:$("#m-title-english").value,title_native:$("#m-title-native").value,translator:$("#m-translator").value,status:$("#m-status").value,country:$("#m-country").value,chapters:$("#m-chapters").value,volumes:$("#m-volumes").value};try{const saved=await api("/api/metadados/salvar",{obra:obraId,metadata:m});if(obraId===selected)metadata=saved;$("#metadata-modal").hidden=true;toast(saved.aviso||"Metadados salvos.");await refresh();if(obraId===selected){metadata=await api("/api/metadados/"+selected).catch(()=>metadata);renderDetail()}renderLibrary()}catch(e){toast(e.message)}};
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
function backupLabel(name){return /antes_adicionar/.test(name)?"Lista antes de adicionar uma fonte":/antes_atualizar/.test(name)?"Lista antes de alterar uma fonte":/antes_remover/.test(name)?"Lista antes de remover uma fonte":/antes_restaurar/.test(name)?"Lista antes de uma restauração":"Cópia da lista de fontes"}
async function renderSources(){
  const list=$("#source-list"),backs=$("#source-backups");
  list.replaceChildren(el("div",{class:"empty compact"},"Carregando fontes…"));
  try{
    const d=await api("/api/fontes");
    list.replaceChildren();
    for(const s of d.sources||[]){
      const ready=!!s.adapter_id;
      const engineSelect=el("select",{});
      engineSelect.append(el("option",{value:"native"},"Método convencional"),el("option",{value:"playwright"},"Playwright (visível)"));
      engineSelect.value=s.engine||"native";
      engineSelect.onchange=async()=>{try{await api("/api/fontes/atualizar",{id:s.id,engine:engineSelect.value});toast("Mecanismo atualizado.");renderSources()}catch(e){toast(e.message)}};
      const fallbackLabel=el("label",{class:"source-engine-fallback"},
        el("input",{type:"checkbox",checked:s.fallback_playwright!==false,onchange:async e=>{try{await api("/api/fontes/atualizar",{id:s.id,fallback_playwright:e.currentTarget.checked});toast("Fallback atualizado.")}catch(err){toast(err.message);renderSources()}}}),
        " Usar Playwright como fallback em falhas recuperáveis");
      const actions=el("div",{class:"source-actions"},
        el("label",{class:"fieldlabel"},"Mecanismo",engineSelect),fallbackLabel,
        el("button",{onclick:async()=>{try{await api("/api/fontes/atualizar",{id:s.id,enabled:!s.enabled});toast(s.enabled?"Fonte desativada.":"Fonte ativada.");renderSources()}catch(e){toast(e.message)}}},s.enabled?"Desativar":"Ativar"),
        ((d.adapters||[]).some(a=>a.id===s.id)?null:el("button",{class:"danger",onclick:async()=>{if(!await askConfirm("Remover fonte?","Remover a fonte "+s.name+" do cadastro? Um backup automático será criado.","Remover fonte",true))return;try{await api("/api/fontes/remover",{id:s.id});toast("Fonte removida.","ok");renderSources()}catch(e){toast(e.message,"err")}}},"Remover")));
      list.append(el("article",{class:"source-card"},
        el("div",{},el("h3",{},s.name),el("p",{},s.base_url),el("p",{},"ID: "+s.id+" · Idioma: "+s.language),
          el("span",{class:"source-badge"},ready?"Adaptador instalado":"Aguardando o adaptador"),el("span",{class:"source-badge"},s.enabled?"Ativa":"Desativada")),actions));
    }
    if(!(d.sources||[]).length)list.append(el("div",{class:"empty compact"},"Nenhuma fonte cadastrada."));
    $("#source-errors").replaceChildren(...(d.plugin_errors||[]).map(x=>el("div",{class:"blockbanner"},ic("alert","lg"),el("div",{},el("strong",{},"O adaptador "+x.file+" não carregou"),el("br"),el("span",{},x.error+". Envie esta mensagem à IA que criou o arquivo.")))));
    backs.replaceChildren();
    for(const b of d.backups||[])backs.append(el("div",{class:"source-backup-row"},
      el("div",{},el("strong",{title:b.name},backupLabel(b.name)),el("div",{class:"muted"},"Salva em "+new Date(b.modified).toLocaleString("pt-BR"))),
      el("button",{onclick:async()=>{if(!await askConfirm("Restaurar a lista de fontes?","A lista de fontes volta a ficar como estava nesta cópia. A lista atual também é guardada antes.","Restaurar",false))return;try{await api("/api/fontes/restaurar",{backup:b.name});toast("Cadastro de fontes restaurado.","ok");renderSources()}catch(e){toast(e.message,"err")}}},"Restaurar")));
    if(!(d.backups||[]).length)backs.append(el("div",{class:"empty compact"},"Ainda não há cópias. A primeira é criada quando você mudar alguma fonte."));
  }catch(e){list.replaceChildren(el("div",{class:"empty compact"},e.message))}
}
async function loadExploreSources(){try{const d=await api("/api/fontes"),sel=$("#explore-source"),old=sel.value;sel.replaceChildren(el("option",{value:"all"},"Todas as fontes"));for(const a of d.adapters||[]){const cfg=(d.sources||[]).find(x=>x.id===a.id);if(cfg?.enabled)sel.append(el("option",{value:a.id},a.name))}sel.value=[...sel.options].some(o=>o.value===old)?old:"all"}catch(e){toast(e.message)}}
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
function renderInspection(info){
  const nomes={api_hint:"Pode ter uma API do WordPress (acesso a dados de forma organizada)",search_form:"Parece ter uma busca no próprio site",structured_data:"Tem dados estruturados sobre as páginas",cms_hint:"Parece ser feito em WordPress",robots_sitemap:"Informa um mapa do site (sitemap)",sitemap:"O mapa do site (sitemap) está acessível"};
  const lista=(titulo,itens)=>itens.length?[el("h4",{},titulo),el("ul",{},...itens.map(t=>el("li",{},t)))]:[];
  $("#source-inspection-view").replaceChildren(
    el("p",{},el("strong",{},info.reachable?"O site respondeu":"O site não respondeu como esperado"),info.http_status?" (código "+info.http_status+")":""),
    ...lista("O que foi encontrado",(info.signals||[]).map(s=>nomes[s.type]||s.detail)),
    ...lista("Avisos",info.warnings||[]),
    el("h4",{},"Próximo passo"),
    el("p",{},info.adapter_required?"Ainda não dá para baixar deste site. É preciso criar um adaptador: gere o relatório para IA acima.":info.recommendation||""));
}
$("#source-inspect").onclick=async()=>{const box=$("#source-inspection"),sum=$("#source-inspection-summary"),pre=$("#source-inspection-pre");box.hidden=false;box.open=true;sum.textContent="Inspecionando site…";pre.textContent="";$("#source-inspection-view").replaceChildren();try{const r=await api("/api/fontes/inspecionar",{base_url:$("#source-url").value.trim()});const info=r.inspection||{};sum.textContent="Inspeção concluída";renderInspection(info);pre.textContent=JSON.stringify(info,null,2)}catch(e){sum.textContent="Falha na inspeção";pre.textContent="Erro: "+e.message}};
$("#source-report").onclick=async e=>{const b=e.currentTarget,url=$("#source-url").value.trim();if(!url)return toast("Cole o link de uma obra no campo de URL.","err");b.disabled=true;b.textContent="Coletando…";try{const r=await api("/api/fontes/diagnosticar",{base_url:url});const a=el("a",{href:URL.createObjectURL(new Blob([r.relatorio],{type:"text/markdown"})),download:"relatorio_adaptador.md"});a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);toast("Relatório baixado.","ok")}catch(err){toast(err.message,"err")}finally{b.disabled=false;b.textContent="Gerar relatório para IA"}};
$("#source-refresh").onclick=renderSources;

refresh().then(async()=>{
  const inicial=location.hash;
  if(!inicial){history.replaceState(null,"","#/library");if(state?.obras?.length===1)await openWork(state.obras[0].i)}
  else{if(inicial.includes("/ler/"))history.replaceState(null,"",inicial.split("/ler/")[0]);await applyRoute();if(inicial.includes("/ler/")){history.pushState(null,"",inicial);await applyRoute()}}
  api("/api/download").then(renderDownloadData).catch(()=>{})});
setInterval(()=>{if(!pollTimer&&!document.hidden)refresh()},30000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&!pollTimer)refresh()});
