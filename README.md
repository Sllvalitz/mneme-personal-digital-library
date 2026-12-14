<div align="center">

<img src="mneme-logo.png" alt="Μνήμη" width="340">

<h1>Μνήμη — Biblioteca Digital Pessoal</h1>

<p>Baixe, organize e leia mangás, manhwas e novels no seu próprio computador.</p>

<img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
<img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 e 11">
<img src="https://img.shields.io/badge/Navegador-Microsoft%20Edge-0C7C59" alt="Microsoft Edge">
<img src="https://img.shields.io/badge/Dados-locais-C9A24B" alt="Dados locais">

</div>

<p align="justify">
<b>Μνήμη</b> (<i>Mnḗmē</i>) é a palavra grega para “memória”, e a ideia do projeto é essa: guardar uma biblioteca pessoal que continue disponível mesmo sem internet. Ele é um programa em Python que usa o navegador como tela. O catálogo, os capítulos baixados e o progresso de leitura ficam no seu disco, sem conta, cadastro ou servidor externo.
</p>

<div align="center">
  <img width="1920" height="1080" alt="Tela Minha biblioteca" src="https://github.com/user-attachments/assets/bd66e6a0-1c3e-4956-bbe6-864642d0e2f1">
</div>

## Como funciona

<p align="justify">
Tudo começa pelo link de uma obra. Ao usar <b>Adicionar obra</b>, o Μνήμη consulta o site, monta o mapa de capítulos e coloca a capa na biblioteca. Nenhum capítulo é baixado nesse momento: você decide o que quer guardar. Quadrinhos vêm do <b>LycanToons</b> e são salvos como imagens; novels vêm do <b>Illusia</b> e são salvas como texto, com as notas do tradutor e, se você quiser, os comentários.
</p>

<div align="center">

```mermaid
flowchart LR
    A["Link da obra"] --> B["Mapa de capítulos"]
    B --> C{"O que baixar?"}
    C -->|"Um capítulo"| D["Download imediato"]
    C -->|"Intervalo ou obra"| E["Em Fila"]
    D --> F["Arquivos no seu disco"]
    E --> F
    F --> G["Leitor"]
    G --> H["Progresso salvo"]
```

</div>

### Biblioteca e página da obra

<p align="justify">
A biblioteca mostra as capas, com filtros por Mangá, Manhwa e Novel. Ao abrir uma obra você encontra a sinopse, os dados de autoria, o progresso e a lista de capítulos, na qual os já lidos aparecem esmaecidos. Se faltar capa ou sinopse, é possível buscá-las no AniList, no MyAnimeList ou no Illusia, ou preencher tudo à mão. Para quem não sabe onde uma obra está publicada, a tela <b>Explorar obras</b> pesquisa na biblioteca e nas fontes ao mesmo tempo.
</p>

<div align="center">
  <img width="1920" height="1080" alt="Página da obra" src="https://github.com/user-attachments/assets/f0eb9d7e-e36f-42d9-9414-b7611d62220a">
  <br><br>
  <img width="1920" height="1080" alt="Lista de capítulos" src="https://github.com/user-attachments/assets/1729765a-9ee8-4d89-9dd4-f5076c2c7f8b">
</div>

### Downloads

<p align="justify">
Apenas um download acontece por vez. O botão de baixar de um capítulo começa na hora e passa na frente de um lote que esteja em andamento, que continua depois. Já os intervalos e as obras inteiras entram na seção <b>Em Fila</b> e só começam quando você clica em <b>Iniciar fila</b>. Capítulos já completos são pulados, a fila sobrevive ao fechamento do programa e nada volta a baixar sozinho quando você o abre de novo.
</p>

<div align="center">
  <img width="1920" height="1080" alt="Downloads e Em Fila" src="https://github.com/user-attachments/assets/42e44065-e349-4087-9a1a-1bb9bdd2dbfd">
</div>

### Leitura

<p align="justify">
O leitor abre os capítulos salvos, lembra a posição em que você parou e permite marcar o que já foi lido. O botão <b>Continuar leitura</b> volta ao capítulo em aberto ou segue para o próximo disponível. Novels permitem ajustar o tamanho da fonte e, em telas estreitas ou de toque, um toque curto esconde a barra superior.
</p>

### Excluir arquivos

<p align="justify">
Há três níveis de exclusão, todos com confirmação. Vale atenção à diferença entre os dois últimos, porque apagar a obra não tem volta.
</p>

<div align="center">
<table>
  <tr><th>Ação</th><th>O que acontece</th></tr>
  <tr><td><b>Apagar capítulo</b></td><td>Exclui os arquivos do capítulo, que pode ser baixado de novo</td></tr>
  <tr><td><b>Remover do catálogo</b></td><td>Tira a obra da biblioteca e mantém os arquivos</td></tr>
  <tr><td><b>Apagar obra</b></td><td>Exclui arquivos, capa, histórico e tarefas em fila</td></tr>
</table>
</div>

## Instalação

<p align="justify">
É preciso ter Windows 10 ou 11, Python 3.10 ou superior, Microsoft Edge e internet para consultar os sites. No PowerShell, rode:
</p>

```powershell
git clone https://github.com/Sllvalitz/mneme-personal-digital-library
cd mneme-personal-digital-library
python -m pip install -r requirements.txt
python interface_web.py
```

<p align="justify">
O navegador abre sozinho em um endereço como <code>http://127.0.0.1:8765/</code>. Nas próximas vezes, basta executar o <code>Iniciar_Gerenciador_Lycantoons.bat</code>. Para encerrar, feche a janela do terminal, pois fechar só a aba não encerra o programa. Se o comando <code>python</code> não for reconhecido, use <code>py</code>.
</p>

<p align="justify">
Sua biblioteca inteira fica na pasta <code>data/</code>, que o Git ignora. Para fazer backup ou mudar de computador, copie essa pasta. Os testes automatizados não acessam os sites e rodam com <code>python -m unittest discover -s tests -v</code>.
</p>

## Limitações

<p align="justify">
O Μνήμη foi feito para uso individual e só pode ser acessado pelo computador onde está rodando. Ele suporta duas fontes; qualquer outro site exige um <a href="fontes/adapters/README.md">adaptador em Python</a>, e mudanças nos sites atuais podem interromper pesquisas e downloads até o código ser atualizado. Durante a operação, o Edge pode abrir em uma janela visível. Nas novels, apenas o primeiro lote de comentários carregado pela página é salvo. A interface tem somente tema escuro.
</p>

<p align="justify">
Para não sobrecarregar os sites, há um teto de capítulos que continua valendo mesmo após reiniciar o programa:
</p>

<div align="center">
<table>
  <tr><th>Fonte</th><th>Por dia</th><th>A cada 6 horas</th></tr>
  <tr><td>LycanToons</td><td align="center">60</td><td align="center">30</td></tr>
  <tr><td>Illusia</td><td align="center">120</td><td align="center">40</td></tr>
</table>
</div>

<p align="justify">
Se um site recusar o acesso (erros 403, 429 ou 503), o programa interrompe as operações naquela fonte. Espere, confira o site no navegador e só então libere o bloqueio digitando <code>LIBERAR</code>. Os valores de ritmo e limite ficam em <code>config.json</code> e <code>config_fontes.json</code>, e aumentá-los eleva o risco de bloqueio.
</p>

## Histórico de atualizações

<details>
<summary>Ver o que mudou em cada versão</summary>
<br>

<h3>Dezembro de 2026 — interface e fila</h3>
<ul>
<li><p align="justify">Cabeçalho reorganizado, com filtros Mangá, Manhwa e Novel.</p></li>
<li><p align="justify">Capas na proporção 2:3, com o título abaixo; sinopse justificada.</p></li>
<li><p align="justify">Download por capítulo imediato e prioritário; seção <b>Em Fila</b> com opção de limpar.</p></li>
<li><p align="justify">Exclusão de capítulo e exclusão completa de obra, com confirmação.</p></li>
<li><p align="justify">Capítulos lidos esmaecidos e destaque animado em *Ir ao atual*.</p></li>
<li><p align="justify">Barra do leitor ocultável com um toque.</p></li>
<li><p align="justify">Corrigido o armazenamento local das capas, que falhava por falta do <code>import hashlib</code>.</p></li>
</ul>

<h3>v3.2.7 — interface web corrigida e Edge visível</h3>
<ul>
<li><p align="justify">Corrigido erro de sintaxe JavaScript em <code>renderSources()</code> na nova interface, que impedia a execução de todo o script e deixava os controles sem resposta.</p></li>
<li><p align="justify">Corrigida a renderização de resultados locais da pesquisa: elementos de texto e ações agora ficam fora do elemento <code>&lt;img&gt;</code>.</p></li>
<li><p align="justify">Playwright agora abre o Microsoft Edge em janela visível em todas as rotas da aplicação: LycanToons, Illusia e descoberta/pesquisa via registry.</p></li>
<li><p align="justify">Mantidos os mecanismos por fonte, o fallback apenas para falhas recuperáveis e os bloqueios explícitos HTTP 403/429/503.</p></li>
<li><p align="justify">Validação local: JavaScript passou em <code>node --check</code>, Python passou em <code>compileall</code> e os 32 testes automatizados passaram. Não foi executado teste de download real contra os sites.</p></li>
</ul>

<h3>v3.2.6 — mecanismo integral por fonte</h3>
<ul>
<li><p align="justify">Adicionado seletor persistente por fonte para método convencional ou Playwright visível.</p></li>
<li><p align="justify">Adicionada opção independente para habilitar/desabilitar fallback Playwright; novas fontes recebem fallback habilitado por padrão.</p></li>
<li><p align="justify">Pesquisa, metadados, mapa de capítulos e downloads dos conectores nativos agora respeitam o mecanismo selecionado.</p></li>
<li><p align="justify">LycanToons passa a iniciar por padrão em Playwright visível; Illusia mantém o método convencional como primário e Playwright como fallback.</p></li>
<li><p align="justify">Busca global executa as fontes em paralelo, preservando isolamento por conector.</p></li>
<li><p align="justify">Fallback não é acionado para HTTP 403/429/503, CAPTCHA, desafios ou verificações de idade.</p></li>
<li><p align="justify">Atualizados testes automatizados de política, persistência, modo visível e preservação de bloqueios.</p></li>
</ul>

<h3>v3.2.4 — capas remotas e títulos canônicos</h3>
<ul>
<li><p align="justify">A pesquisa remota agora exibe a capa diretamente pela URL fornecida pela fonte; não baixa a imagem para cache apenas para mostrá-la nos resultados.</p></li>
<li><p align="justify">A interface usa <code>cover_url</code> dos candidatos agrupados e mantém um placeholder somente quando a fonte não fornece uma URL utilizável ou o navegador não consegue carregá-la.</p></li>
<li><p align="justify">O parser de páginas reconhece <code>h1[itemprop="name"]</code>, incluindo a estrutura usada pelo LycanToons (<code>.css-v103f6</code> / Chakra UI), em vez de usar o texto inteiro do cartão que contém capítulo, nota e tempo de atualização.</p></li>
<li><p align="justify">A extração de imagens reconhece atributos de lazy-load e <code>srcset</code>, ignorando placeholders <code>data:image</code>.</p></li>
<li><p align="justify">A URL de capa relativa é resolvida em relação à página canônica da obra.</p></li>
<li><p align="justify">A confirmação etária do Illusia não é simulada nem aceita automaticamente.</p></li>
</ul>

<h3>v3.2.3 — ajustes de pesquisa remota</h3>
<ul>
<li><p align="justify"><b>LycanToons:</b> a pesquisa usa <code>/series?search=...</code>; a fonte inicia configurada para Playwright visível em todas as operações. O modo convencional também está disponível e tenta o fallback do navegador em falhas recuperáveis.</p></li>
<li><p align="justify"><b>Illusia:</b> o parser remove o rótulo terminal <code>Capa</code> do título, prioriza texto/alt do cartão sobre atributos genéricos do link e consulta metadados canônicos da página quando o cartão indica esse rótulo ou não fornece capa. O parser reconhece atributos comuns de lazy-load e <code>srcset</code>, ignorando placeholders <code>data:image</code>.</p></li>
<li><p align="justify"><b>Limite de validação:</b> testes automatizados usam HTML simulado. A consulta ao site real depende da conectividade do computador do usuário e da estrutura que os sites entregarem no momento da pesquisa. A confirmação de idade continua exigindo ação explícita do usuário; o conector não marca consentimento automaticamente.</p></li>
</ul>

<h3>v3.1 — correções da busca global</h3>
<ul>
<li><p align="justify">O campo <b>Buscar uma obra</b> no cabeçalho é a entrada única da busca global: ao pressionar Enter, abre <b>Explorar obras</b> e consulta a biblioteca local e os adaptadores remotos compatíveis.</p></li>
<li><p align="justify">Removido o campo duplicado <b>Buscar por título</b> da página Minha Biblioteca.</p></li>
<li><p align="justify">A filtragem local por fonte usa o <code>fonte</code> persistido na obra, sem depender de inferência do adaptador.</p></li>
<li><p align="justify">Chaves de metadados e nomes de arquivos de capas agora incluem a identidade da fonte quando não há <code>mneme_id</code> global. Isso evita colisões quando dois sites usam o mesmo ID/slug para obras diferentes e impede que a capa de uma obra apareça em outra.</p></li>
<li><p align="justify">A capa de resultados locais continua sendo servida pelo registro correto da obra.</p></li>
</ul>

</details>

<hr>

<p align="justify">
<sub>Projeto de uso pessoal. Respeite os termos de uso das fontes, os direitos autorais e a legislação aplicável.</sub>
</p>
