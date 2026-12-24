/* Leitor: paginação e E-Ink */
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
