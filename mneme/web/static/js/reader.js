/* Leitor: capítulos, posição e controles */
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
