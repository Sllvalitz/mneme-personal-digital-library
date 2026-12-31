/* Notificações (o que merece atenção) e atividades (o que foi feito) */
const SEVERITY={info:"Informação",aviso:"Aviso",erro:"Erro",critico:"Crítico"};
const RUN_STATUS={concluida:"Concluída",falhou:"Falhou",em_andamento:"Em andamento",cancelada:"Cancelada"};
const when=s=>s?new Date(s).toLocaleString("pt-BR",{dateStyle:"short",timeStyle:"short"}):"";

async function refreshBell(){
  try{const d=await api("/api/avisos/resumo"),badge=$("#bell-badge");
    badge.hidden=!d.nao_lidas;badge.textContent=d.nao_lidas>99?"99+":String(d.nao_lidas);
    $("#bell").classList.toggle("critical",d.criticas>0)}catch(_){}
}

async function renderNotices(){
  const q=new URLSearchParams({severidade:$("#notices-severity").value,categoria:$("#notices-category").value,dias:$("#notices-days").value});
  try{
    const [n,r]=await Promise.all([api("/api/avisos?"+q),api("/api/atividades?dias="+$("#notices-days").value)]);
    $("#notices-list").replaceChildren(...(n.itens.length?n.itens.map(x=>el("div",{class:"notice "+x.severidade+(x.lida?"":" unread")},
      el("div",{},el("strong",{},x.titulo),x.mensagem?el("p",{},x.mensagem):null,
        el("small",{},[SEVERITY[x.severidade],when(x.atualizada),x.vezes>1?x.vezes+" ocorrências":null,x.resolvida?"Resolvido":x.exige_acao?"Requer sua ação":null].filter(Boolean).join(" · "))),
      x.lida?null:el("button",{onclick:async()=>{await api("/api/avisos/ler",{id:x.id});renderNotices()}},"Marcar como lida"))):[el("div",{class:"empty compact"},"Nenhuma notificação.")]));
    $("#runs-list").replaceChildren(...(r.itens.length?r.itens.map(x=>{const secs=x.fim?Math.round((new Date(x.fim)-new Date(x.inicio))/1000):null;
      return el("div",{class:"notice "+x.status},el("div",{},el("strong",{},x.titulo),x.detalhes?el("p",{},x.detalhes):null,
        el("small",{},[RUN_STATUS[x.status],when(x.inicio),secs===null?null:secs+" s"].filter(Boolean).join(" · "))))}):[el("div",{class:"empty compact"},"Nenhuma atividade registrada.")]));
  }catch(e){toast(e.message,"err")}
  refreshBell();
}

$("#bell").onclick=()=>nav("notices");
for(const id of["#notices-severity","#notices-category","#notices-days"])$(id).onchange=renderNotices;
$("#notices-read-all").onclick=async()=>{await api("/api/avisos/ler",{todas:true});renderNotices()};
refreshBell();setInterval(()=>{if(!document.hidden)refreshBell()},15000);
