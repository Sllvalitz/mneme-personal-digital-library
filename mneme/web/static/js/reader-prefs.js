/* Leitor: preferências e painel de ajustes */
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
