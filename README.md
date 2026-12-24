<div align="center">

<img src="mneme-logo.png" alt="Μνήμη" width="340">

<h1>Μνήμη — Biblioteca Digital Pessoal</h1>

<img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
<img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 e 11">
<img src="https://img.shields.io/badge/Navegador-Microsoft%20Edge-0C7C59" alt="Microsoft Edge">
<img src="https://img.shields.io/badge/Dados-locais-C9A24B" alt="Dados locais">

</div>

<p align="justify">
<b>Μνήμη</b> (<i>Mnḗmē</i>) é a palavra grega para “memória”, e a ideia do projeto é essa, uma biblioteca digital local para organizar, baixar e ler conteúdo offline. O projeto preserva obras no seu próprio computador, permitindo acesso rápido, acompanhamento de progresso e independência da disponibilidade dos sites de origem.
</p>

<div align="center">
  <img src="https://github.com/user-attachments/assets/60f7fc5d-6219-446d-baf6-a8f5c4302a00" alt="Captura da página de uma obra, com capa, sinopse e lista de capítulos" width="1920">
</div>

## Como funciona

<p align="justify">
Ao adicionar uma obra, o Μνήμη consulta a fonte correspondente, cria localmente o mapa de capítulos e registra os metadados da obra na biblioteca.
<br>
</p>

> Quadrinhos são armazenados como imagens e novels como texto, mantendo a estrutura necessária para leitura offline e acompanhamento de progresso.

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

> [!NOTE]
> O Μνήμη não baixa capítulos ao adicionar uma obra. O download acontece apenas quando solicitado, e você escolhe exatamente o que deseja preservar.

### Excluir arquivos

<p align="justify">
Há três níveis de exclusão, todos com confirmação. Vale atenção à diferença entre os dois últimos.
</p>

<div align="center">
<table>
  <tr><th align="center">Ação</th><th align="center">O que acontece</th></tr>
  <tr><td align="left"><b>Apagar capítulo</b></td><td align="left">Exclui os arquivos do capítulo, que pode ser baixado de novo</td></tr>
  <tr><td align="left"><b>Remover do catálogo</b></td><td align="left">Tira a obra da biblioteca e mantém os arquivos</td></tr>
  <tr><td align="left"><b>Apagar obra</b></td><td align="left">Exclui arquivos, capa, histórico e tarefas em fila</td></tr>
</table>
</div>

> [!CAUTION]
> **Apagar obra** não tem volta: arquivos, capa, histórico e tarefas em fila são excluídos.

## Instalação

<p align="justify">
É preciso ter Windows 10 ou 11, Python 3.10 ou superior, Git, Microsoft Edge e internet para consultar os sites. No PowerShell, rode os comandos abaixo, que instalam o programa na sua pasta Documentos e já o iniciam:
</p>

```powershell
cd ([Environment]::GetFolderPath("MyDocuments"))
git clone https://github.com/Sllvalitz/mneme-personal-digital-library
cd mneme-personal-digital-library
python -m pip install -r requirements.txt
.\Iniciar_Mneme.bat
```

<p align="justify">
O navegador abre sozinho em um endereço como <code>http://127.0.0.1:8765/</code>. Nas próximas vezes, basta executar o <code>Iniciar_Mneme.bat</code>. Se o comando <code>python</code> não for reconhecido, use <code>py</code>.
</p>

> [!IMPORTANT]
> Para encerrar, feche a janela do terminal. Fechar só a aba do navegador não encerra o programa.

<p align="justify">
Sua biblioteca inteira fica na pasta <code>data/</code>, que o Git ignora. Para entender a organização das pastas e como adicionar um site novo, leia <a href="docs/ESTRUTURA.md">docs/ESTRUTURA.md</a>. Os testes automatizados não acessam os sites e rodam com <code>python -m unittest discover -s tests -v</code>.
</p>

> [!TIP]
> Para fazer backup ou mudar de computador, copie a pasta `data/`.

## Limitações

> [!WARNING]
> O Μνήμη foi feito para uso individual e só pode ser acessado pelo computador onde está rodando. Ele suporta duas fontes; qualquer outro site exige um [adaptador em Python](mneme/sources/adapters/README.md), e mudanças nos sites atuais podem interromper pesquisas e downloads até o código ser atualizado.
>
> Durante a operação, o Edge pode abrir em uma janela visível. Nas novels, apenas o primeiro lote de comentários carregado pela página é salvo. A interface tem somente tema escuro.

<p align="justify">
Para não sobrecarregar os sites, há um teto de capítulos que continua valendo mesmo após reiniciar o programa:
</p>

<div align="center">
<table>
  <tr><th align="center">Fonte</th><th align="center">Por dia</th><th align="center">A cada 6 horas</th></tr>
  <tr><td align="left">LycanToons</td><td align="left">60</td><td align="left">30</td></tr>
  <tr><td align="left">Illusia</td><td align="left">120</td><td align="left">40</td></tr>
</table>
</div>

<p align="justify">
Se um site recusar o acesso (erros 403, 429 ou 503), o programa interrompe as operações naquela fonte. Espere, confira o site no navegador e só então libere o bloqueio digitando <code>LIBERAR</code>. Os valores de ritmo e limite ficam em <code>config.json</code> e <code>config_fontes.json</code>, e aumentá-los eleva o risco de bloqueio.
</p>

## Histórico de atualizações

<details>
<summary><b>v3.4.0 — reorganização do código</b></summary>
<br>

<ul>
<li><p align="justify">Código organizado em pacotes: <code>core</code>, <code>sources</code>, <code>web</code> e <code>tools</code>.</p></li>
<li><p align="justify">Todos os adaptadores de fontes ficam em <code>mneme/sources/adapters</code>, separados do núcleo.</p></li>
<li><p align="justify">Projeto renomeado de Lycantoons para Mneme. Os arquivos <code>lycantoons_leitura.json</code> e <code>lycantoons_metadados.json</code> passam a <code>mneme_*.json</code> sozinhos, dentro de <code>data/</code>.</p></li>
<li><p align="justify">Removidos a CLI antiga, o código sem uso e as migrações de versões antigas. Formato dos dados e rotas da API não mudaram.</p></li>
<li><p align="justify">Novo guia <code>docs/ESTRUTURA.md</code>; 46 testes automatizados.</p></li>
</ul>

</details>

<details>
<summary><b>v3.3.0 — interface e fila</b></summary>
<br>

<ul>
<li><p align="justify">Cabeçalho reorganizado, com filtros Mangá, Manhwa e Novel.</p></li>
<li><p align="justify">Capas na proporção 2:3, com o título abaixo; sinopse justificada.</p></li>
<li><p align="justify">Download por capítulo imediato e prioritário; seção <b>Em Fila</b> com opção de limpar.</p></li>
<li><p align="justify">Exclusão de capítulo e exclusão completa de obra, com confirmação.</p></li>
<li><p align="justify">Capítulos lidos esmaecidos e destaque animado em <i>Ir ao atual</i>.</p></li>
<li><p align="justify">Barra do leitor ocultável com um toque.</p></li>
<li><p align="justify">Corrigido o armazenamento local das capas, que falhava por falta do <code>import hashlib</code>.</p></li>
</ul>

</details>

<details>
<summary><b>v3.2.7 — interface web corrigida e Edge visível</b></summary>
<br>

<ul>
<li><p align="justify">Corrigido erro de sintaxe JavaScript em <code>renderSources()</code> na nova interface, que impedia a execução de todo o script e deixava os controles sem resposta.</p></li>
<li><p align="justify">Corrigida a renderização de resultados locais da pesquisa: elementos de texto e ações agora ficam fora do elemento <code>&lt;img&gt;</code>.</p></li>
<li><p align="justify">Playwright agora abre o Microsoft Edge em janela visível em todas as rotas da aplicação: LycanToons, Illusia e descoberta/pesquisa via registry.</p></li>
<li><p align="justify">Mantidos os mecanismos por fonte, o fallback apenas para falhas recuperáveis e os bloqueios explícitos HTTP 403/429/503.</p></li>
<li><p align="justify">Validação local: JavaScript passou em <code>node --check</code>, Python passou em <code>compileall</code> e os 32 testes automatizados passaram. Não foi executado teste de download real contra os sites.</p></li>
</ul>

</details>

<details>
<summary><b>v3.2.6 — mecanismo integral por fonte</b></summary>
<br>

<ul>
<li><p align="justify">Adicionado seletor persistente por fonte para método convencional ou Playwright visível.</p></li>
<li><p align="justify">Adicionada opção independente para habilitar/desabilitar fallback Playwright; novas fontes recebem fallback habilitado por padrão.</p></li>
<li><p align="justify">Pesquisa, metadados, mapa de capítulos e downloads dos conectores nativos agora respeitam o mecanismo selecionado.</p></li>
<li><p align="justify">LycanToons passa a iniciar por padrão em Playwright visível; Illusia mantém o método convencional como primário e Playwright como fallback.</p></li>
<li><p align="justify">Busca global executa as fontes em paralelo, preservando isolamento por conector.</p></li>
<li><p align="justify">Fallback não é acionado para HTTP 403/429/503, CAPTCHA, desafios ou verificações de idade.</p></li>
<li><p align="justify">Atualizados testes automatizados de política, persistência, modo visível e preservação de bloqueios.</p></li>
</ul>

</details>

<details>
<summary><b>v3.2.4 — capas remotas e títulos canônicos</b></summary>
<br>

<ul>
<li><p align="justify">A pesquisa remota agora exibe a capa diretamente pela URL fornecida pela fonte; não baixa a imagem para cache apenas para mostrá-la nos resultados.</p></li>
<li><p align="justify">A interface usa <code>cover_url</code> dos candidatos agrupados e mantém um placeholder somente quando a fonte não fornece uma URL utilizável ou o navegador não consegue carregá-la.</p></li>
<li><p align="justify">O parser de páginas reconhece <code>h1[itemprop="name"]</code>, incluindo a estrutura usada pelo LycanToons (<code>.css-v103f6</code> / Chakra UI), em vez de usar o texto inteiro do cartão que contém capítulo, nota e tempo de atualização.</p></li>
<li><p align="justify">A extração de imagens reconhece atributos de lazy-load e <code>srcset</code>, ignorando placeholders <code>data:image</code>.</p></li>
<li><p align="justify">A URL de capa relativa é resolvida em relação à página canônica da obra.</p></li>
<li><p align="justify">A confirmação etária do Illusia não é simulada nem aceita automaticamente.</p></li>
</ul>

</details>

<details>
<summary><b>v3.2.3 — ajustes de pesquisa remota</b></summary>
<br>

<ul>
<li><p align="justify"><b>LycanToons:</b> a pesquisa usa <code>/series?search=...</code>; a fonte inicia configurada para Playwright visível em todas as operações. O modo convencional também está disponível e tenta o fallback do navegador em falhas recuperáveis.</p></li>
<li><p align="justify"><b>Illusia:</b> o parser remove o rótulo terminal <code>Capa</code> do título, prioriza texto/alt do cartão sobre atributos genéricos do link e consulta metadados canônicos da página quando o cartão indica esse rótulo ou não fornece capa. O parser reconhece atributos comuns de lazy-load e <code>srcset</code>, ignorando placeholders <code>data:image</code>.</p></li>
<li><p align="justify"><b>Limite de validação:</b> testes automatizados usam HTML simulado. A consulta ao site real depende da conectividade do computador do usuário e da estrutura que os sites entregarem no momento da pesquisa. A confirmação de idade continua exigindo ação explícita do usuário; o conector não marca consentimento automaticamente.</p></li>
</ul>

</details>

<details>
<summary><b>v3.1 — correções da busca global</b></summary>
<br>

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
