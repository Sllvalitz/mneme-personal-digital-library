/* Tela Fontes */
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
        el("button",{class:"danger",onclick:async()=>{if(!await askConfirm("Remover fonte?","Remover a fonte "+s.name+" do cadastro? As obras baixadas continuam na biblioteca. Para desfazer, use a cópia da lista criada automaticamente.","Remover fonte",true))return;try{await api("/api/fontes/remover",{id:s.id});toast("Fonte removida.","ok");renderSources()}catch(e){toast(e.message,"err")}}},"Remover"));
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

