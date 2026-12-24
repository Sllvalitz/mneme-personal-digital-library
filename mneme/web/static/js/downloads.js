/* Tela Downloads e fila */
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
