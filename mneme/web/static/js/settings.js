/* Tela Configurações */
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
