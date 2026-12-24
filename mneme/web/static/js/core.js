/* Base: atalhos de DOM, API, formatação e estado */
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

