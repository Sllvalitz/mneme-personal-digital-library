# Μνήμη --- Biblioteca Digital Pessoal

> Gerenciador local em Python para catalogar obras, preservar capítulos
> e páginas para consulta offline e acompanhar a leitura. Reúne uma
> biblioteca visual, leitor de capítulos, downloads retomáveis, fila
> persistente, controle de consumo, proteção contra bloqueios e
> ferramentas de integridade.

**Μνήμη** (Mnḗmē) é a palavra grega para "memória". O nome representa a
proposta do projeto: organizar e preservar uma biblioteca pessoal para
consulta local.

```{=html}
<p align="center">
```
`<img src="mneme-logo.png" alt="Μνήμη — logo" width="420">`{=html}
```{=html}
</p>
```
## Visão geral

O Μνήμη começou como um gerenciador local de obras do LycanToons e
evoluiu para uma aplicação com interface web local. O navegador é usado
como interface; o processamento, o catálogo, os arquivos e os estados
continuam no computador do usuário.

### Recursos disponíveis

-   **Biblioteca visual:** capas, títulos, pesquisa, visualização em
    grade ou lista e filtros por quadrinhos/novels.
-   **Detalhes da obra:** sinopse, autor, artista, gêneros, ano,
    formato, idioma e outros metadados quando disponíveis.
-   **Metadados externos:** pesquisa de obras no AniList (atualmente
    para mangás/quadrinhos), com possibilidade de edição manual.
-   **Capas locais:** capas obtidas pelo AniList podem ser armazenadas
    localmente para reduzir a dependência de imagens remotas.
-   **Idiomas por capítulo:** indicador visual para português brasileiro
    (🇧🇷) e inglês (🇺🇸), quando o idioma está informado. Capítulos da
    fonte LycanToons recebem `pt-BR` como padrão.
-   **Progresso do acervo:** quantidade de capítulos locais, total
    conhecido, completos, lidos e não lidos.
-   **Histórico de leitura:** marcar/desmarcar capítulos individualmente
    ou em lote, registrar o último capítulo aberto e salvar a posição
    vertical do leitor.
-   **Continuar leitura:** prioriza o capítulo aberto anteriormente
    ainda não marcado como lido; caso contrário, procura o próximo
    capítulo disponível não lido.
-   **Leitor de quadrinhos:** páginas em rolagem vertical, carregamento
    sob demanda do navegador, navegação entre capítulos disponíveis,
    tentativa de tela cheia e atalhos de teclado.
-   **Downloads:** obra inteira, intervalo ou capítulo individual,
    processados sequencialmente.
-   **Fila persistente:** tarefas salvas localmente, com início
    explícito, reordenação, cancelamento de tarefas pendentes e
    repetição de tarefas com falha.
-   **Cancelamento do download ativo:** interrupção cooperativa entre
    operações de página; a requisição já em andamento pode terminar
    antes da parada.
-   **Integridade:** verificação e reconciliação de arquivos, manifesto,
    marcadores `.ok` e quarentena.
-   **Controle de acesso:** bloqueio persistente após HTTP 403, 429 ou
    503 e liberação manual mediante confirmação `LIBERAR`.
-   **Orçamento:** limites diário e móvel de capítulos, persistidos
    entre execuções.
-   **Painel de atividade:** estado do download, logs recentes e
    resultado da tarefa.
-   **Administração do catálogo:** adicionar obra, atualizar mapa, abrir
    pasta e remover do catálogo sem apagar os arquivos.
-   **Execução local:** servidor limitado a `127.0.0.1`, porta
    automática entre 8765 e 8799, token por sessão e validações de
    Host/Origin.

## Estado atual e limites conhecidos

O projeto está em evolução. É importante distinguir o que já funciona do
que está apenas preparado para uma etapa futura:

  -----------------------------------------------------------------------
  Recurso                             Situação
  ----------------------------------- -----------------------------------
  Fonte LycanToons para quadrinhos    Implementada

  Biblioteca visual e detalhes das    Implementados
  obras                               

  Marcação de capítulos lidos/não     Implementada
  lidos                               

  Retomada do último capítulo e       Implementadas
  posição de leitura                  

  Idioma padrão `pt-BR` para a fonte  Implementado
  LycanToons                          

  Metadados e capas via AniList       Implementados para o catálogo de
                                      mangás/quadrinhos

  Edição manual de metadados          Implementada

  Classificação visual de quadrinhos  Implementada
  e novels                            

  Ingestão de novels por uma fonte    Ainda não implementada
  própria                             

  Leitor textual de novels            Ainda não implementado

  Conectores para outras fontes além  Etapa futura
  do LycanToons                       

  Coleções personalizadas e           Não incluídas nesta versão
  estatísticas avançadas              
  -----------------------------------------------------------------------

A separação "Quadrinhos" e "Novels" é uma classificação de biblioteca
nesta etapa. Ela não significa que o Μνήμη já consiga obter ou ler
arquivos de novels. A implementação de fontes e do leitor textual será
feita quando o formato de armazenamento e as fontes forem definidos.

A fonte LycanToons é considerada `pt-BR` quando o capítulo não contém um
idioma explícito no mapa. O suporte visual a `en` está previsto no
modelo de idioma, mas uma segunda fonte ainda precisará preencher esse
campo corretamente. Não há, nesta etapa, duas cópias do mesmo capítulo
separadas por idioma na fonte atual.

## Requisitos

-   Windows 10 ou Windows 11.
-   Python 3.10 ou superior recomendado.
-   Microsoft Edge instalado.
-   Conexão com a internet para consultar a fonte, atualizar mapas e
    buscar metadados.
-   Dependências listadas em `requirements.txt`:
    -   `requests`
    -   `playwright`

Instale as dependências:

``` powershell
python -m pip install -r requirements.txt
```

O Playwright utiliza o Microsoft Edge instalado no sistema
(`channel="msedge"`). O navegador abre de forma visível durante as
operações de download. Não é necessário instalar outro navegador pelo
Playwright quando o Edge compatível já está instalado.

## Instalação e primeira execução

1.  Baixe o repositório pelo GitHub (**Code → Download ZIP**) ou clone-o
    com Git.
2.  Extraia os arquivos em uma pasta dedicada ao Μνήμη.
3.  Instale as dependências conforme a seção anterior.
4.  Confirme que os arquivos abaixo estão juntos na pasta principal:
    -   `interface_web.py`
    -   `interface_web.html`
    -   `gerenciador_lycantoons.py`
    -   `fila_tarefas.py`
    -   `config.json`
    -   `requirements.txt`
    -   `mneme-logo.png`
    -   `mneme-favicon.png`
5.  Execute `Iniciar_Gerenciador_Lycantoons.bat` se ele já tiver sido
    atualizado para iniciar `interface_web.py`, ou execute diretamente:

``` powershell
python .\interface_web.py
```

O servidor local escolhe uma porta livre entre `8765` e `8799` e abre o
navegador automaticamente. O endereço será semelhante a
`http://127.0.0.1:8765/`.

Para encerrar, feche a janela do terminal ou pressione `Ctrl+C` nela.
Fechar apenas a aba do navegador não encerra o servidor Python.

### Conteúdo recomendado do arquivo BAT

O nome antigo do arquivo BAT pode ser mantido para evitar quebrar
atalhos existentes. Atualize seu conteúdo para iniciar a interface web:

``` bat
@echo off
chcp 65001 >nul
cd /d "%~dp0"
python interface_web.py
if errorlevel 1 pause
```

Se o comando `python` não funcionar no Windows, substitua-o por `py`:

``` bat
@echo off
chcp 65001 >nul
cd /d "%~dp0"
py interface_web.py
if errorlevel 1 pause
```

## Estrutura do projeto

Os arquivos de código e os dados pessoais da biblioteca devem ficar
separados conceitualmente. Uma instalação típica pode ter esta
estrutura:

``` text
Mneme/
├── interface_web.py
├── interface_web.html
├── gerenciador_lycantoons.py
├── fila_tarefas.py
├── Iniciar_Gerenciador_Lycantoons.bat
├── config.json
├── requirements.txt
├── README.md
├── mneme-logo.png
├── mneme-favicon.png
│
├── catalogo.json                 # dados locais; gerado/atualizado pelo programa
├── fila_tarefas.json             # fila persistente
├── quota_state.json              # orçamento de capítulos
├── session_state.json            # bloqueio persistente
├── lycantoons_leitura.json       # histórico e posição de leitura
├── lycantoons_metadados.json     # metadados por obra
├── covers/                       # capas armazenadas localmente
├── logs/                         # logs operacionais
│
├── necromante_catastrofico/      # exemplo de pasta de obra
│   ├── capitulos.json
│   ├── ids.json
│   ├── api_cache/
│   ├── 001/
│   │   ├── 0001.avif
│   │   ├── manifesto.jsonl
│   │   └── .ok
│   └── 002/
│
└── outra_obra/
```

Os nomes dos arquivos de dados de leitura e metadados ainda preservam o
prefixo `lycantoons` por compatibilidade com a evolução do projeto. Isso
não altera o nome da aplicação, que é Μνήμη.

### O que deve ou não ir para o GitHub

O repositório deve conter o código, os arquivos de interface, os assets
da identidade visual, a configuração de exemplo, as dependências e a
documentação.

**Não publique sua biblioteca pessoal nem os estados locais.** Em
especial, evite enviar:

-   `catalogo.json` --- pode conter nomes de obras, caminhos locais e
    informações da biblioteca.
-   `fila_tarefas.json`
-   `quota_state.json`
-   `session_state.json`
-   `lycantoons_leitura.json`
-   `lycantoons_metadados.json`
-   `covers/`
-   `logs/`
-   pastas com capítulos e imagens baixadas.
-   arquivos temporários `.part` e conteúdo de quarentena.

Use `.gitignore` para impedir que esses arquivos sejam adicionados
acidentalmente. Não ignore `config.json` se ele for o arquivo de
configuração padrão distribuído pelo projeto.

## Biblioteca e metadados

A tela inicial apresenta as obras em uma biblioteca visual com capas
grandes e títulos. A visualização em grade prioriza a descoberta visual;
a visualização em lista oferece uma leitura mais compacta para catálogos
extensos.

É possível filtrar quadrinhos e novels separadamente, pesquisar por
título e informações dos metadados e ordenar a biblioteca. Os cartões
exibem informações secundárias, como capítulos locais/totais, progresso
e idioma.

### AniList

A interface permite pesquisar metadados no AniList. Quando há
correspondência, os dados disponíveis podem incluir:

-   título principal, título em inglês e título nativo;
-   descrição/sinopse;
-   capa e banner;
-   autor e artista, quando identificados nos créditos retornados;
-   gêneros;
-   ano;
-   quantidade de capítulos e volumes;
-   formato e país de origem;
-   link da obra no AniList.

O resultado deve ser conferido antes de salvar, pois títulos semelhantes
podem gerar correspondências incorretas. Os metadados podem ser editados
manualmente. A pesquisa atual usa a categoria `MANGA` da API do AniList;
não é um agregador universal de todas as fontes e formatos.

Quando possível, a capa é baixada para `covers/` e servida localmente.
Se a imagem não puder ser armazenada, a interface ainda pode utilizar a
URL remota disponível.

## Idiomas

O idioma é uma propriedade do capítulo, não apenas da obra. A interface
reconhece os códigos `pt-BR` e `en` e apresenta as bandeiras
correspondentes:

-   🇧🇷 `pt-BR` --- português brasileiro.
-   🇺🇸 `en` --- inglês.

Quando o mapa do capítulo não informa idioma, a interface consulta o
idioma padrão da obra. Para URLs da fonte LycanToons, o padrão é
`pt-BR`. Para uma futura fonte em inglês, o conector deverá registrar
`en` no capítulo ou definir o idioma padrão da obra.

## Leitura e progresso

O estado de leitura é independente do estado de download. Um capítulo
pode estar baixado e ainda não ter sido lido.

Na tela da obra, é possível marcar ou desmarcar um capítulo como lido.
Também há ações em lote para marcar capítulos disponíveis ou capítulos
anteriores. A interface apresenta o total lido e não lido.

Ao abrir um capítulo, o Μνήμη registra o último capítulo aberto. A
posição vertical do leitor é salva periodicamente e restaurada ao
reabrir o mesmo capítulo.

O botão **Continuar leitura** segue esta lógica:

1.  Retoma o último capítulo aberto, se ainda estiver disponível e não
    estiver marcado como lido.
2.  Caso contrário, procura o próximo capítulo disponível posterior ao
    último capítulo marcado como lido.
3.  Se não houver um próximo, procura o primeiro capítulo disponível
    ainda não lido.
4.  Se todos estiverem lidos, abre o último capítulo disponível.

A tela do leitor solicita tela cheia automaticamente quando o navegador
oferece suporte. O comportamento de tela cheia depende das permissões e
capacidades do navegador; alguns navegadores móveis, especialmente
versões do Safari no iOS, podem não permitir tela cheia de um elemento
arbitrário.

## Downloads e fila

Os downloads são sequenciais: apenas uma operação de download é
executada por vez.

É possível adicionar à fila: - um capítulo; - um intervalo inclusivo de
capítulos; - uma obra inteira.

Adicionar uma tarefa não inicia automaticamente a fila. É necessário
usar **Iniciar fila**. A fila é persistida em `fila_tarefas.json`,
portanto tarefas pendentes sobrevivem ao fechamento do programa.

Estados de tarefa: - `pending` --- aguardando execução; - `running` ---
em execução; - `completed` --- concluída; - `failed` --- terminou com
falha; - `interrupted` --- interrompida, por exemplo, por bloqueio ou
encerramento; - `paused_limit` --- pausada por limite de consumo; -
`cancelled` --- cancelada.

A interface permite reordenar tarefas pendentes, cancelar tarefas que
ainda não começaram e recolocar tarefas com falha na fila. O
cancelamento do download ativo é cooperativo: a operação de página já
iniciada pode terminar antes que o programa interrompa o processamento e
deixe de iniciar novas páginas.

A fila não executa downloads em paralelo. Se uma tarefa for
interrompida, ela poderá ser retomada conforme seu estado e os controles
de acesso/orçamento.

## Limites de consumo

O gerenciador aplica simultaneamente os limites definidos em
`config.json`. Na configuração padrão documentada:

-   60 capítulos por data local;
-   30 capítulos em qualquer janela móvel de 6 horas.

As reservas são persistidas em `quota_state.json`. Reiniciar o programa
não zera os contadores. Capítulos completos e validados localmente são
pulados. Um capítulo iniciado pode consumir reserva mesmo que o download
seja interrompido ou falhe.

Esses limites são controles operacionais locais; não representam uma
taxa autorizada pela fonte nem garantem ausência de bloqueios. Não
aumente os limites para tentar contornar restrições do serviço.

## Bloqueio e liberação manual

Respostas HTTP `403`, `429` ou `503` ativam um bloqueio persistente no
`session_state.json`. Enquanto o bloqueio estiver ativo, novas operações
externas são recusadas.

A interface apresenta o status, a data e o motivo conhecidos. A
liberação exige digitar exatamente `LIBERAR`. Essa ação apenas registra
a decisão local do operador; não testa nem garante que o servidor voltou
a aceitar requisições. Aguarde o prazo apropriado e confirme o
restabelecimento por um canal autorizado antes de liberar.

Não apague `session_state.json` para contornar um bloqueio.

## Verificação e reconciliação

A verificação compara o que o mapa informa com os arquivos locais. A
validação considera, conforme os dados disponíveis, extensão e
assinatura binária, tamanho mínimo, manifesto e hash SHA-256.

A reconciliação começa com uma auditoria. Se o operador confirmar a
aplicação das correções, arquivos inválidos, duplicados ou temporários
podem ser movidos para `quarentena/`, e marcadores `.ok` podem ser
criados ou removidos conforme a integridade encontrada.

A reconciliação não deve apagar páginas ou manifestos. A quarentena
existe para preservar arquivos suspeitos para inspeção.

## Configuração

`config.json` controla ritmo de requisições, tentativas, timeouts,
intervalos de download, limites e logs. O arquivo fornecido no
repositório é a configuração padrão.

  ------------------------------------------------------------------------------------------
  Chave                                                         Padrão Finalidade
  --------------------------------------- ---------------------------- ---------------------
  `requests.min_interval_seconds`                               `10.0` Intervalo mínimo
                                                                       global entre
                                                                       requisições

  `retry.max_attempts`                                             `3` Número máximo de
                                                                       tentativas em falhas
                                                                       transitórias

  `retry.base_delay_seconds`                                     `5.0` Atraso inicial entre
                                                                       tentativas

  `retry.max_delay_seconds`                                     `60.0` Teto do atraso entre
                                                                       tentativas

  `timeouts.http_seconds`                                         `40` Timeout das consultas
                                                                       HTTP

  `timeouts.browser_navigation_ms`                             `60000` Timeout de navegação
                                                                       do Edge

  `download.page_interval_seconds`                               `2.0` Pausa após cada
                                                                       página

  `download.chapter_interval_seconds`                            `5.0` Pausa após cada
                                                                       capítulo

  `limits.daily_chapter_limit`                                    `60` Limite diário

  `limits.rolling_window_chapter_limit`                           `30` Limite na janela
                                                                       móvel

  `limits.rolling_window_hours`                                    `6` Duração da janela
                                                                       móvel

  `logging.enabled`                                             `true` Ativa/desativa logs

  `logging.directory`                                           `logs` Pasta de logs

  `logging.max_bytes`                                        `2097152` Tamanho máximo por
                                                                       arquivo de log

  `logging.backup_count`                                           `5` Quantidade de
                                                                       arquivos antigos
                                                                       mantidos
  ------------------------------------------------------------------------------------------

As seções e chaves esperadas são validadas na inicialização. Um arquivo
inválido deve ser corrigido; não remova a validação para forçar a
execução.

## Segurança e privacidade local

-   O servidor web escuta somente em `127.0.0.1`, não na rede local.
-   A porta é escolhida entre `8765` e `8799`.
-   A sessão utiliza token e validações de `Host` e `Origin`.
-   As rotas validam identificadores de capítulo e nomes de imagem.
-   O tamanho do corpo das requisições é limitado.
-   A política CSP restringe as origens de conteúdo permitidas.
-   O navegador não deve ser exposto por encaminhamento de porta ou
    proxy público.

A interface não é um serviço multiusuário e não foi projetada para
hospedagem pública. Não exponha o servidor à internet.

## Solução de problemas

**O navegador não abre automaticamente.** Copie o endereço
`http://127.0.0.1:PORTA/` exibido no terminal e abra-o manualmente no
Edge.

**A porta 8765 está ocupada.** O programa tenta as portas seguintes até
8799. Encerre instâncias antigas se todas estiverem ocupadas.

**`python` não é reconhecido.** Instale Python para Windows e marque a
opção de adicionar Python ao PATH. Alternativamente, use `py` nos
comandos e no BAT.

**Erro de dependência.** Execute
`python -m pip install -r requirements.txt` no mesmo ambiente Python
utilizado para iniciar o programa.

**O Edge não abre ou o download falha ao iniciar.** Confirme que o Edge
está instalado e que o Playwright está instalado no ambiente Python
correto.

**Uma obra aparece sem capa ou sinopse.** Abra a área de metadados,
pesquise novamente e confira se selecionou a obra correta. A fonte pode
não ter correspondência no AniList.

**Uma novel aparece na categoria, mas não pode ser lida.** A
classificação visual de novels já existe; a ingestão e o leitor textual
ainda não fazem parte desta versão.

**O capítulo aparece sem bandeira.** Verifique se o mapa informa o
idioma ou se a obra possui idioma padrão. A fonte LycanToons recebe
`pt-BR` como fallback.

**O botão Continuar leitura abre um capítulo inesperado.** Confira a
marcação lido/não lido e o último capítulo aberto. A lógica usa o
histórico local salvo em `lycantoons_leitura.json`.

**Bloqueio persistente ativo.** Não tente repetir requisições. Consulte
o motivo e siga o procedimento de liberação da seção "Bloqueio e
liberação manual".

**Orçamento atingido.** Aguarde a liberação indicada pelo limite diário
ou pela janela móvel. Não apague `quota_state.json`.

## Manutenção e compatibilidade

`gerenciador_lycantoons.py` continua com esse nome por compatibilidade
com os módulos e dados da versão anterior. A aplicação apresentada ao
usuário chama-se **Μνήμη**. Não renomeie o módulo Python sem atualizar
também os imports em `interface_web.py` e os scripts de inicialização.

Ao atualizar uma instalação existente:

1.  Faça backup da pasta inteira.
2.  Atualize os arquivos de código e interface do repositório.
3.  Preserve `config.json` e todos os dados locais.
4.  Não substitua o catálogo pessoal por um catálogo de exemplo.
5.  Execute a aplicação e confira a biblioteca antes de iniciar
    downloads.

O código-fonte é a referência final de comportamento. Quando esta
documentação e a implementação divergirem, verifique a implementação
antes de assumir que uma função está disponível.

## Licença e fontes externas

O projeto é um gerenciador local. O usuário é responsável por respeitar
os termos de uso das fontes, direitos autorais e legislação aplicável.
Metadados podem vir do AniList; consulte os termos e a política da API
do provedor antes de redistribuir dados ou imagens obtidos por ele.
