# Μνήμη — Biblioteca Digital Pessoal

> Gerenciador local em Python para catalogar obras, preservar capítulos e páginas para consulta offline e acompanhar a leitura. Reúne uma biblioteca visual, leitor de capítulos, downloads retomáveis, fila persistente, controle de consumo, proteção contra bloqueios e ferramentas de integridade.

**Μνήμη** (Mnḗmē) é a palavra grega para "memória". O nome representa a proposta do projeto: organizar e preservar uma biblioteca pessoal para consulta local.

<p align="center">
  <img src="mneme-logo.png" alt="Μνήμη — logo" width="420">
</p>

## Visão geral

O Μνήμη começou como um gerenciador local de obras do LycanToons e evoluiu para uma aplicação com interface web local. O navegador é usado como interface; o processamento, o catálogo, os arquivos e os estados continuam no computador do usuário.

### Recursos disponíveis

* **Biblioteca visual:** capas em grade com o título abaixo, busca no cabeçalho e filtros Mangá, Manhwa e Novel.
* **Detalhes da obra:** sinopse, autor, artista, gêneros, ano, formato, idioma e outros metadados quando disponíveis.
* **Metadados externos:** pesquisa no AniList (quadrinhos e novels), no MyAnimeList (via Jikan) e na página da obra no Illusia, com edição manual.
* **Capas locais:** capas dessas fontes são armazenadas no computador para reduzir a dependência de imagens remotas.
* **Idiomas por capítulo:** indicador visual para português brasileiro (🇧🇷) e inglês (🇺🇸), quando o idioma está informado. Capítulos da fonte LycanToons recebem `pt-BR` como padrão.
* **Progresso do acervo:** quantidade de capítulos locais, total conhecido, completos, lidos e não lidos.
* **Histórico de leitura:** marcar/desmarcar capítulos individualmente ou em lote, registrar o último capítulo aberto e salvar a posição vertical do leitor.
* **Continuar leitura:** prioriza o capítulo aberto anteriormente ainda não marcado como lido; caso contrário, procura o próximo capítulo disponível não lido.
* **Leitor de quadrinhos:** páginas em rolagem vertical, carregamento sob demanda do navegador, navegação entre capítulos disponíveis, tentativa de tela cheia e atalhos de teclado.
* **Downloads:** capítulo individual com início imediato e prioridade; obra inteira ou intervalo pela fila. Um download por vez.
* **Em Fila:** tarefas pendentes ou com falha salvas localmente, com início explícito, reordenação, cancelamento, repetição de falhas e limpeza.
* **Cancelamento do download ativo:** interrupção cooperativa entre operações de página; a requisição já em andamento pode terminar antes da parada.
* **Integridade:** verificação e reconciliação de arquivos, manifesto, marcadores `.ok` e quarentena.
* **Controle de acesso:** bloqueio persistente após HTTP 403, 429 ou 503 e liberação manual mediante confirmação `LIBERAR`.
* **Orçamento:** limites diário e móvel de capítulos, persistidos entre execuções.
* **Painel de atividade:** estado do download, logs recentes e resultado da tarefa.
* **Administração do catálogo:** adicionar obra, atualizar mapa, abrir pasta, remover do catálogo preservando os arquivos, apagar a obra por completo ou apagar um capítulo.
* **Execução local:** servidor limitado a `127.0.0.1`, porta automática entre 8765 e 8799, token por sessão e validações de Host/Origin.

## Estado atual e limites conhecidos

O projeto está em evolução. É importante distinguir o que já funciona do que está apenas preparado para uma etapa futura:

| Recurso | Situação |
| :--- | :--- |
| Fonte LycanToons para quadrinhos | Implementada |
| Biblioteca visual e detalhes das obras | Implementados |
| Marcação de capítulos lidos/não lidos | Implementada |
| Retomada do último capítulo e posição de leitura | Implementadas |
| Idioma padrão `pt-BR` para a fonte LycanToons | Implementado |
| Metadados e capas via AniList | Implementados para o catálogo de mangás/quadrinhos |
| Edição manual de metadados | Implementada |
| Classificação por Mangá, Manhwa e Novel | Implementada |
| Ingestão de novels (fonte Illusia, em texto) | Implementada |
| Leitor textual de novels, com notas de rodapé | Implementado |
| Comentários dos capítulos (opcional, por obra) | Implementados; ver nota sobre o formato abaixo |
| Registro comum para despachar LycanToons e Illusia | Implementado como base arquitetural |
| Gerenciador visual de fontes e cadastro persistente | Implementado (cadastro e ciclo de vida básico) |
| Explorar obras: busca local, agregação e agrupamento de candidatos por título | Implementado; pesquisa remota nativa para LycanToons e Illusia |
| Inspeção inicial de sinais de API, sitemap e pesquisa HTML | Implementada como diagnóstico, não como scraper universal |
| Busca global na biblioteca e agregação de resultados de adaptadores pesquisáveis | Implementada; consulta os catálogos remotos nativos habilitados |
| Backup e rollback do cadastro/configuração de fontes | Implementados |
| Versionamento e rollback do código dos adaptadores | Ainda não implementados |
| Coleções personalizadas e estatísticas avançadas | Não incluídas nesta versão |

### Gerenciador de fontes (cadastro, inspeção e rollback)

Na seção **Fontes**, cadastre a URL da página inicial do site (por exemplo, `https://exemplo.com`), um identificador interno e o idioma principal. O cadastro não inicia downloads nem coleta o catálogo automaticamente. Use **Inspecionar site** para obter pistas de mecanismos públicos como sitemap, robots.txt, formulários de pesquisa e estruturas conhecidas. Esses sinais ajudam a orientar a implementação, mas não substituem um adaptador.

Uma fonte sem adaptador aparece como **Adaptador necessário**. Depois de instalar um plugin Python compatível em `fontes/adapters/` e reiniciar o Μνήμη, ele poderá ser vinculado à fonte, desde que reconheça o domínio cadastrado. O `id` do cadastro deve ser igual ao `source_id` exportado pelo adaptador. A interface só oferece vínculo com adaptadores que foram carregados com sucesso.

Toda alteração no cadastro gera um snapshot JSON em `data/backups/fontes/`. Na área **Backups de configuração**, escolha **Restaurar** para recuperar uma versão anterior. A versão atual também é salva antes da restauração. O rollback cobre o cadastro/configuração da fonte; ele não reverte código Python, conteúdo baixado, mapas de capítulos ou dados da biblioteca.

### Arquitetura de fontes (base para expansão)

A aplicação agora usa `fontes/registry.py` como ponto único de despacho. O registry identifica o adaptador pelo campo `fonte` salvo em cada obra ou pelo domínio da URL ao cadastrar uma obra. Os conectores LycanToons e Illusia continuam preservando suas implementações próprias de parsing, download, orçamento, bloqueio e integridade; o registry não tenta transformar seus mecanismos em um downloader universal.

O contrato `SourceAdapter` concentra identificação de URL/obra, mapa, download, controlador/orçamento e verificação/reconciliação. Também prevê métodos opcionais para pesquisa de catálogo e metadados. Adaptadores locais adicionais podem ser instalados em `fontes/adapters/` como módulos Python que exportam `create_adapter(context)` e retornam `SourceAdapter`; o carregador registra os plugins no início da aplicação. Plugins são código executável com as permissões do usuário: instale somente código revisado e confiável.

A seção **Fontes** permite cadastrar a URL inicial, idioma, ativar/desativar fontes, escolher o mecanismo integral de execução (**Método convencional** ou **Playwright visível**), habilitar/desabilitar o fallback Playwright por fonte, vincular um adaptador já instalado, inspecionar sinais técnicos públicos e restaurar backups do cadastro. A seção **Explorar obras** pesquisa a biblioteca local e agrega os resultados remotos de adaptadores que implementem pesquisa de catálogo; títulos equivalentes são agrupados sem apagar a identidade de cada fonte. A inspeção pode reconhecer indícios de WordPress REST, dados estruturados, formulários de pesquisa, `robots.txt` e sitemaps. Ela é apenas diagnóstica: não garante que o site possa ser pesquisado ou baixado. Cada site exige um adaptador específico, pois API, paginação, autenticação permitida, estrutura HTML, limites e integridade variam. A inspeção rejeita destinos locais/privados e não segue redirecionamentos.

O cadastro persistente fica em `data/fontes_registry.json`; snapshots anteriores ficam em `data/backups/fontes/`. Antes de cada alteração destrutiva ou atualização, o sistema cria uma cópia do cadastro atual. A restauração também cria um backup de segurança da versão que será substituída. A remoção de fontes nativas é bloqueada; elas podem ser desativadas. A seção **Explorar obras** pesquisa o catálogo local e consulta os catálogos públicos dos conectores nativos LycanToons e Illusia. Os resultados com títulos equivalentes são agrupados, mas cada candidato mantém sua fonte, URL e capa originais; ao adicionar, o usuário escolhe explicitamente a fonte. As consultas remotas respeitam o controlador e o bloqueio de cada conector; respostas de bloqueio não são contornadas. A pesquisa depende da estrutura pública atual dos sites e pode exigir atualização do parser se eles mudarem. A escolha de fonte alternativa por capítulo e a migração automática de obras entre fontes ainda não estão implementadas. O registry é uma fundação extensível, não uma afirmação de que qualquer site já seja compatível.

As tarefas da fila agora registram `source_id`; tarefas antigas sem esse campo continuam sendo interpretadas como tarefas legadas e tentam localizar a obra pelo identificador/slug.

#### Política de mecanismo por fonte (v3.2.6)

Cada registro de fonte persiste `engine` (`native` ou `playwright`) e `fallback_playwright` (padrão `true`). O mecanismo selecionado vale para pesquisa, leitura de metadados, obtenção/atualização do mapa e download dos capítulos. `playwright` abre o Microsoft Edge em uma janela visível; `native` começa pelo mecanismo convencional do adaptador e tenta Playwright somente diante de falhas recuperáveis, quando o fallback estiver habilitado. A pesquisa global executa as fontes em paralelo, cada uma com sua configuração e sessão independentes.

Respostas explícitas de bloqueio (HTTP 403, 429 ou 503), desafios, CAPTCHA e verificações de idade não acionam fallback para tentar contornar a recusa. O adaptador deve preservar o bloqueio e informar a falha. Fontes futuras devem implementar `engine` e `fallback_playwright` nos callbacks de pesquisa (`_search_catalog(query, engine=..., fallback_playwright=...)`), mapa (`_map_getter(url, engine=..., fallback_playwright=...)`) e download (`_download(work, interval, engine=..., fallback_playwright=...)`) do contrato `SourceAdapter`; adaptadores antigos que não implementem a política recebem erro explícito, em vez de ignorar silenciosamente a configuração. Uma fonte cadastrada sem adaptador continua sem poder pesquisar ou baixar.

Padrões iniciais: LycanToons usa Playwright visível; Illusia usa o método convencional com fallback Playwright habilitado. Novas fontes começam no método convencional com fallback habilitado.

#### Ajustes de pesquisa remota (v3.2.3)

* **LycanToons:** a pesquisa usa `/series?search=...`; a fonte inicia configurada para Playwright visível em todas as operações. O modo convencional também está disponível e tenta o fallback do navegador em falhas recuperáveis.
* **Illusia:** o parser remove o rótulo terminal `Capa` do título, prioriza texto/alt do cartão sobre atributos genéricos do link e consulta metadados canônicos da página quando o cartão indica esse rótulo ou não fornece capa. O parser reconhece atributos comuns de lazy-load e `srcset`, ignorando placeholders `data:image`.
* **Limite de validação:** testes automatizados usam HTML simulado. A consulta ao site real depende da conectividade do computador do usuário e da estrutura que os sites entregarem no momento da pesquisa. A confirmação de idade continua exigindo ação explícita do usuário; o conector não marca consentimento automaticamente.

As novels vêm do **Illusia** (`illusia.com.br/story/...`). Cada fonte tem controlador de requisições, orçamento e bloqueio próprios, então um bloqueio em uma fonte não trava a outra. Para novels não há imagens: o HTML de cada capítulo é lido em memória, o texto é extraído e sanitizado por lista de tags permitidas (parágrafos, ênfase, notas de rodapé), e somente o resultado limpo é gravado em `texto.json`. O HTML bruto não é guardado.

A fonte LycanToons é considerada `pt-BR` quando o capítulo não contém um idioma explícito no mapa. O suporte visual a `en` está previsto no modelo de idioma, mas uma segunda fonte ainda precisará preencher esse campo corretamente. Não há, nesta etapa, duas cópias do mesmo capítulo separadas por idioma na fonte atual.

## Requisitos

* Windows 10 ou Windows 11.
* Python 3.10 ou superior recomendado.
* Microsoft Edge instalado.
* Conexão com a internet para consultar a fonte, atualizar mapas e buscar metadados.
* Dependências listadas em `requirements.txt`:
  * `requests`
  * `playwright`

Instale as dependências:

```powershell
python -m pip install -r requirements.txt
```

O Playwright utiliza o Microsoft Edge instalado no sistema (`channel="msedge"`) em modo visível (`headless=False`), portanto abre uma janela do Edge durante a operação. Não é necessário instalar outro navegador pelo Playwright quando o Edge compatível já está instalado.

## Instalação e primeira execução

1. Baixe o repositório pelo GitHub (**Code → Download ZIP**) ou clone-o com Git.
2. Extraia os arquivos em uma pasta dedicada ao Μνήμη.
3. Instale as dependências conforme a seção anterior.
4. Mantenha os arquivos de aplicação e configuração do repositório na pasta principal. A primeira inicialização organiza automaticamente os dados locais antigos.
5. Execute `Iniciar_Gerenciador_Lycantoons.bat` (ele executa o organizador e inicia `interface_web.py`), ou execute diretamente:

```powershell
python .\interface_web.py
```

Antes de iniciar, a aplicação executa uma migração idempotente dos arquivos locais para `data/`. O servidor local escolhe uma porta livre entre `8765` e `8799` e abre o navegador automaticamente. O endereço será semelhante a `http://127.0.0.1:8765/`.

Para encerrar, feche a janela do terminal ou pressione `Ctrl+C` nela. Fechar apenas a aba do navegador não encerra o servidor Python.

Se o comando `python` não funcionar no Windows, troque-o por `py` no arquivo BAT.

## Estrutura do projeto

O Μνήμη separa o código e os arquivos distribuídos pelo Git dos dados pessoais da biblioteca. A organização atual é:

```text
Mneme/
├── interface_web.py                 # servidor e API local
├── interface_web.html               # interface
├── gerenciador_lycantoons.py         # núcleo legado de catálogo/download/integridade
├── fila_tarefas.py                  # fila persistente
├── estrutura.py                     # caminhos e migração segura do armazenamento
├── organizar_mneme.py               # organizador executável pelo usuário
├── fontes/
│   ├── __init__.py
│   ├── registry.py                  # contrato, despacho e carregador de adaptadores
│   ├── catalog.py                   # normalização e agrupamento de resultados
│   ├── manager.py                   # cadastro persistente e backups/rollback
│   ├── discovery.py                 # inspeção diagnóstica de sinais públicos
│   ├── adapters/                    # plugins Python locais revisados
│   └── illusia.py                   # implementação do conector Illusia
├── fonte_illusia.py                 # shim de compatibilidade com imports antigos
├── tests/                           # testes automatizados (sem acesso à rede)
├── .gitignore
├── config.json                      # configuração geral distribuída
├── config_fontes.json               # configuração específica de fontes
├── requirements.txt
├── Iniciar_Gerenciador_Lycantoons.bat
├── README.md
├── mneme-logo.png
├── mneme-favicon.png
│
└── data/                            # dados locais; não versionar
    ├── catalogo.json
    ├── fila_tarefas.json
    ├── fontes_registry.json
    ├── backups/fontes/             # snapshots do cadastro de fontes
    ├── quota_state.json
    ├── session_state.json
    ├── quota_state_illusia.json
    ├── session_state_illusia.json
    ├── lycantoons_leitura.json
    ├── lycantoons_metadados.json
    ├── covers/
    ├── logs/
    ├── imports/                     # mapas auxiliares importados
    ├── archive/                     # documentos legados preservados
    ├── cache/                       # caches locais
    └── obras/
        ├── minha_obra/
        │   ├── capitulos.json
        │   ├── ids.json
        │   └── 001/...
        └── outra_obra/...
```

`config.json` e `config_fontes.json` permanecem na raiz porque são configurações de instalação distribuídas com o código. Catálogo, fila, orçamento, bloqueios, histórico, metadados, capas, logs e conteúdo baixado ficam em `data/`. Cada obra fica em `data/obras/<pasta-da-obra>/`.

### Organizador interno

O script `organizar_mneme.py` existe para migrar a estrutura antiga sem exigir que você mova arquivos manualmente:

```powershell
# Apenas visualizar o que seria movido
python organizar_mneme.py --dry-run

# Executar a organização
python organizar_mneme.py
```

A migração é idempotente: executar novamente não deve mover os mesmos arquivos outra vez. Ela move somente arquivos e pastas reconhecidos, atualiza os caminhos absolutos das obras no catálogo e **nunca sobrescreve um destino existente**. Em caso de conflito, preserva o item original e informa o conflito no terminal para resolução manual. Não apaga capítulos, imagens, mapas, manifestos, estados nem logs.

O organizador é executado pelo arquivo BAT e também é chamado no início da aplicação web e do módulo principal, para que iniciar pelo Python direto não pule a migração.

### Testes locais

Os testes automatizados não acessam sites nem iniciam downloads. Para executá-los:

```powershell
python -m unittest discover -s tests -v
```

Eles cobrem migração idempotente, proteção contra sobrescrita, despacho do registry, cadastro e backup de fontes, agrupamento de catálogo e identificação da fonte nas tarefas da fila.

### O que deve ou não ir para o GitHub

O repositório deve conter o código, os arquivos de interface, os assets da identidade visual, a configuração de exemplo, as dependências e a documentação.

**Não publique sua biblioteca pessoal nem os estados locais.** Em especial, evite enviar:

* Toda a pasta `data/` — contém catálogo, fila, estados, histórico, metadados, capas, logs, mapas e capítulos locais.
* Arquivos temporários `.part`, `.tmp` e conteúdo em quarentena.

O organizador também arquiva `LEIA-ME_Mneme.txt` antigo, mapas avulsos `capitulos_*.json` e o `__pycache__` da raiz em subpastas de `data/`, sem apagá-los. O `.gitignore` fornecido já ignora `data/`, caches Python, ambientes virtuais e arquivos temporários. `config.json` e `config_fontes.json` permanecem versionados como configurações padrão; não coloque credenciais ou tokens nesses arquivos.

## Biblioteca e metadados

A tela inicial mostra as capas em grade, com o título abaixo de cada uma. O selo indica a categoria, e os cartões mostram o último capítulo lido e a contagem de capítulos locais/totais.

O topo tem os filtros **Mangá**, **Manhwa** e **Novel**: clique para filtrar e clique de novo para ver tudo. Obras de outras categorias (por exemplo, Manhua) aparecem quando nenhum filtro está marcado. Obras em quadrinhos sem categoria definida contam como Manhwa. A busca do cabeçalho, ao pressionar Enter, abre **Explorar obras**.

### AniList

A interface permite pesquisar metadados no AniList. Quando há correspondência, os dados disponíveis podem incluir:

* título principal, título em inglês e título nativo;
* descrição/sinopse;
* capa e banner;
* autor e artista, quando identificados nos créditos retornados;
* gêneros;
* ano;
* quantidade de capítulos e volumes;
* formato e país de origem;
* link da obra no AniList.

O resultado deve ser conferido antes de salvar, pois títulos semelhantes podem gerar correspondências incorretas. Os metadados podem ser editados manualmente. A opção para quadrinhos usa a categoria `MANGA` do AniList; para novels, escolha uma das opções de novels descritas abaixo. Nenhuma fonte é um agregador universal.

Quando possível, a capa é baixada para `data/covers/` e servida localmente. A biblioteca e a página da obra usam sempre a mesma capa (a cópia local, com versão para o navegador não reaproveitar uma capa antiga). Só são baixadas capas `https` de AniList, MyAnimeList e Illusia; se a imagem não puder ser armazenada, a interface avisa ao salvar.

### Página da obra e navegação

* **Ficha da obra:** a capa da própria obra é repetida como fundo desfocado e esmaecido atrás do topo da página (a capa nítida fica em primeiro plano). Título, títulos alternativos, autor, artista, tradutor, status, ano, fonte, idiomas, gêneros/categoria e sinopse aparecem somente quando existem. A sinopse preserva parágrafos e quebras de linha.
* **Progresso separado:** três cartões independentes — *Leitura* (lidos), *Download* (completos, parciais, pendentes) e *Capítulo atual* (com o próximo disponível).
* **Capítulos:** ordem crescente/decrescente; filtros por leitura, download e idioma; *Ir ao atual*. A ordenação e os filtros são salvos por obra no navegador (`localStorage`). A lista é desenhada em lotes de 100 itens, o que mantém a página leve em obras com milhares de capítulos.
* **Capítulos lidos** aparecem esmaecidos; *Ir ao atual* rola até o capítulo atual e o faz piscar.
* **Leitor em telas de toque:** um toque curto na página esconde ou mostra a barra superior. Rolar, ampliar ou segurar o dedo não a altera.
* **Celular (até 700 px):** composição vertical própria — voltar, capa, título, botão grande *Continuar leitura*, ações compactas, gêneros, sinopse com *Ler mais/Ler menos* e capítulos em cartões (não em tabela). Abaixo de 900 px o menu lateral vira uma gaveta aberta pelo botão ☰.
* **Menu lateral fixo** no desktop; a rolagem acontece na área principal. A logo leva à *Minha biblioteca* de qualquer página.
* **Guia:** último item do menu, com um resumo de como usar o sistema.

O tema claro ainda não existe; as camadas do fundo desfocado usam variáveis de cor (`--bg-rgb`) para acompanharem um tema futuro.

### Fontes de metadados

Em *Buscar metadados* você escolhe a fonte:

| Fonte | Para quê | Observações |
| :--- | :--- | :--- |
| AniList (mangá, manhwa, webtoon) | Quadrinhos | Comportamento original |
| AniList (novels) | Light novels | Mesma API, filtrando o formato `NOVEL` |
| MyAnimeList (via Jikan) | Novels e light novels | API pública `api.jikan.moe/v4`, sem chave; limite de 3 requisições/s |
| Illusia (página da obra) | Novels do Illusia | Relê autor, tradutor, sinopse, gêneros e capa da própria página, pelo controlador da fonte |

Ao escolher um resultado, os campos que a fonte não informa **mantêm o valor atual** da obra.

### Editar metadados

*Editar metadados* (na página da obra) abre direto o painel de edição, já preenchido: título, título em inglês e original, autor, artista, tradutor, ano, país, status, capítulos, volumes, formato, gêneros, tipo de conteúdo, categoria, idioma padrão, capa, sinopse e URL de origem. Nada é gravado até você clicar em salvar, e o botão *Pesquisar em outra fonte* leva à busca sem fechar o painel.

## Idiomas

O idioma é uma propriedade do capítulo, não apenas da obra. A interface reconhece os códigos `pt-BR` e `en` e apresenta as bandeiras correspondentes:

* 🇧🇷 `pt-BR` — português brasileiro.
* 🇺🇸 `en` — inglês.

Quando o mapa do capítulo não informa idioma, a interface consulta o idioma padrão da obra. Para URLs da fonte LycanToons, o padrão é `pt-BR`. Para uma futura fonte em inglês, o conector deverá registrar `en` no capítulo ou definir o idioma padrão da obra.

## Leitura e progresso

O estado de leitura é independente do estado de download. Um capítulo pode estar baixado e ainda não ter sido lido.

Na tela da obra, é possível marcar ou desmarcar um capítulo como lido. Também há uma ação em lote para marcar como lidos todos os capítulos disponíveis. A interface apresenta o total lido.

Ao abrir um capítulo, o Μνήμη registra o último capítulo aberto. A posição vertical do leitor é salva periodicamente e restaurada ao reabrir o mesmo capítulo.

O botão **Continuar leitura** segue esta lógica:

1. Retoma o último capítulo aberto, se ainda estiver disponível e não estiver marcado como lido.
2. Caso contrário, procura o próximo capítulo disponível posterior ao último capítulo marcado como lido.
3. Se não houver um próximo, procura o primeiro capítulo disponível ainda não lido.
4. Se todos estiverem lidos, abre o último capítulo disponível.

A tela do leitor solicita tela cheia automaticamente quando o navegador oferece suporte. O comportamento de tela cheia depende das permissões e capacidades do navegador; alguns navegadores móveis, especialmente versões do Safari no iOS, podem não permitir tela cheia de um elemento arbitrário.

## Downloads e fila

Apenas um download é executado por vez.

**Capítulo individual (⇩):** começa na hora, sem precisar iniciar a fila. Se um intervalo ou uma obra inteira estiver baixando, o capítulo clicado passa na frente e o lote continua depois. Vários cliques seguem a ordem em que foram feitos. Com a fila parada, o clique baixa somente os capítulos clicados. Em novels, a troca acontece quando o capítulo em andamento termina.

**Intervalo e obra inteira:** entram na seção **Em Fila** (aba Downloads) e só começam com **Iniciar fila**.

A seção **Em Fila** mostra apenas tarefas aguardando ou paradas por falha ou bloqueio. Concluídas e canceladas saem da lista. É possível reordenar, cancelar, repetir falhas e usar **Limpar fila** (o download em andamento continua). A fila fica em `data/fila_tarefas.json` e sobrevive ao fechamento do programa; depois de reiniciar, nada baixa sozinho.

O cancelamento do download ativo é cooperativo: a operação já iniciada pode terminar antes da parada.

## Apagar capítulos e obras

* **Apagar capítulo (🗑):** exclui os arquivos baixados do capítulo. Ele continua no mapa, mantém a marca de lido e pode ser baixado de novo.
* **Remover do catálogo** (menu *Mais*): tira a obra da biblioteca e preserva os arquivos.
* **Apagar obra** (menu *Mais*): exclui arquivos, capa, metadados, histórico de leitura e tarefas em fila. Não dá para desfazer.

As exclusões pedem confirmação e são recusadas enquanto o item estiver sendo baixado.

## Limites de consumo

O gerenciador aplica simultaneamente os limites definidos em `config.json`. Na configuração padrão documentada:

* 60 capítulos por data local;
* 30 capítulos em qualquer janela móvel de 6 horas.

As reservas são persistidas em `quota_state.json`. Reiniciar o programa não zera os contadores. Capítulos completos e validados localmente são pulados. Um capítulo iniciado pode consumir reserva mesmo que o download seja interrompido ou falhe.

Esses limites são controles operacionais locais; não representam uma taxa autorizada pela fonte nem garantem ausência de bloqueios. Não aumente os limites para tentar contornar restrições do serviço.

## Bloqueio e liberação manual

Respostas HTTP `403`, `429` ou `503` ativam um bloqueio persistente no `session_state.json`. Enquanto o bloqueio estiver ativo, novas operações externas são recusadas.

A interface apresenta o status, a data e o motivo conhecidos. A liberação exige digitar exatamente `LIBERAR`. Essa ação apenas registra a decisão local do operador; não testa nem garante que o servidor voltou a aceitar requisições. Aguarde o prazo apropriado e confirme o restabelecimento por um canal autorizado antes de liberar.

Não apague `session_state.json` para contornar um bloqueio.

## Verificação e reconciliação

A verificação compara o que o mapa informa com os arquivos locais. A validação considera, conforme os dados disponíveis, extensão e assinatura binária, tamanho mínimo, manifesto e hash SHA-256.

A reconciliação começa com uma auditoria. Se o operador confirmar a aplicação das correções, arquivos inválidos, duplicados ou temporários podem ser movidos para `quarentena/`, e marcadores `.ok` podem ser criados ou removidos conforme a integridade encontrada.

A reconciliação não deve apagar páginas ou manifestos. A quarentena existe para preservar arquivos suspeitos para inspeção.

## Configuração

`config.json` controla ritmo de requisições, tentativas, timeouts, intervalos de download, limites e logs. O arquivo fornecido no repositório é a configuração padrão.

| Chave | Padrão | Finalidade |
| :--- | :---: | :--- |
| `requests.min_interval_seconds` | `10.0` | Intervalo mínimo global entre requisições |
| `retry.max_attempts` | `3` | Número máximo de tentativas em falhas transitórias |
| `retry.base_delay_seconds` | `5.0` | Atraso inicial entre tentativas |
| `retry.max_delay_seconds` | `60.0` | Teto do atraso entre tentativas |
| `timeouts.http_seconds` | `40` | Timeout das consultas HTTP |
| `timeouts.browser_navigation_ms` | `60000` | Timeout de navegação do Edge |
| `download.page_interval_seconds` | `2.0` | Pausa após cada página |
| `download.chapter_interval_seconds` | `5.0` | Pausa após cada capítulo |
| `limits.daily_chapter_limit` | `60` | Limite diário |
| `limits.rolling_window_chapter_limit` | `30` | Limite na janela móvel |
| `limits.rolling_window_hours` | `6` | Duração da janela móvel |
| `logging.enabled` | `true` | Ativa/desativa logs |
| `logging.directory` | `logs` | Pasta de logs |
| `logging.max_bytes` | `2097152` | Tamanho máximo por arquivo de log |
| `logging.backup_count` | `5` | Quantidade de arquivos antigos mantidos |

As chaves conhecidas da seção Illusia são validadas na inicialização. O arquivo pode conter seções adicionais para futuras fontes; cada adaptador será responsável por validar suas próprias opções. Não remova a validação para forçar a execução.

### Fontes de novels (`config_fontes.json`)

Distribuído com os padrões do Illusia. Os limites são independentes dos de `config.json`, pois cada capítulo de novel é uma única requisição de texto.

| Chave (`illusia.`) | Padrão | Finalidade |
| :--- | :---: | :--- |
| `min_interval_seconds` | `5.0` | Intervalo mínimo entre requisições ao Illusia |
| `daily_chapter_limit` | `120` | Limite diário de capítulos |
| `rolling_window_chapter_limit` | `40` | Limite na janela móvel |
| `rolling_window_hours` | `6` | Duração da janela móvel |
| `comments_wait_ms` | `20000` | Espera máxima pelo carregamento dos comentários |

Os padrões são conservadores e podem ser ajustados por você; não existe garantia de que um valor evite bloqueios. A validação é estrita: chaves desconhecidas ou valores inválidos impedem o uso da fonte até serem corrigidos.

## Novels: formato local e comentários

Cada capítulo fica na pasta `NNN/` da obra, com `texto.json` (título, autor, tradutor, parágrafos, notas, URL de origem), `manifesto.jsonl` (SHA-256 do texto), o marcador `.ok` e, se ativado, `comentarios.json`. A verificação de integridade confere o texto e o hash; a reconciliação move arquivos divergentes para `quarentena/`.

**Adicionar uma novel:** cole o link da obra (`illusia.com.br/story/...`) em *Adicionar obra*. O mapa completo de capítulos, a sinopse, os gêneros e a capa vêm de uma única consulta.

**Comentários:** na página da obra, o botão *Comentários* liga ou desliga a coleta. Com ela ligada, o download usa o Microsoft Edge (como nos quadrinhos), faz uma navegação por capítulo e salva os comentários carregados na página. No leitor eles ficam ocultos até você clicar, pois podem ter spoilers; respostas aparecem aninhadas. Limitações atuais: só é salvo o primeiro lote que a página carrega, e o reconhecimento da estrutura é heurístico. Se a estrutura não for reconhecida, o HTML dos comentários é guardado em `comentarios_raw.html` para análise e o texto do capítulo é mantido normalmente.

## Segurança e privacidade local

* O servidor web escuta somente em `127.0.0.1`, não na rede local.
* A porta é escolhida entre `8765` e `8799`.
* A sessão utiliza token e validações de `Host` e `Origin`.
* As rotas validam identificadores de capítulo e nomes de imagem.
* O tamanho do corpo das requisições é limitado.
* A política CSP restringe as origens de conteúdo permitidas.
* O navegador não deve ser exposto por encaminhamento de porta ou proxy público.

A interface não é um serviço multiusuário e não foi projetada para hospedagem pública. Não exponha o servidor à internet.

## Solução de problemas

**O navegador não abre automaticamente.** Copie o endereço `http://127.0.0.1:PORTA/` exibido no terminal e abra-o manualmente no Edge.

**A porta 8765 está ocupada.** O programa tenta as portas seguintes até 8799. Encerre instâncias antigas se todas estiverem ocupadas.

**`python` não é reconhecido.** Instale Python para Windows e marque a opção de adicionar Python ao PATH. Alternativamente, use `py` nos comandos e no BAT.

**Erro de dependência.** Execute `python -m pip install -r requirements.txt` no mesmo ambiente Python utilizado para iniciar o programa.

**O Edge não abre ou o download falha ao iniciar.** Confirme que o Edge está instalado e que o Playwright está instalado no ambiente Python correto.

**Uma obra aparece sem capa ou sinopse.** Abra a área de metadados, pesquise novamente e confira se selecionou a obra correta. A fonte pode não ter correspondência no AniList.

**Uma novel aparece na categoria, mas não pode ser lida.** Baixe o capítulo (botão ⇩ ou fila). O leitor só abre capítulos com `texto.json` válido.

**Comentários não aparecem.** Confirme que *Comentários* está ligado na obra e baixe o capítulo de novo (o texto já salvo não é baixado outra vez). Se existir `comentarios_raw.html` na pasta do capítulo, a estrutura não foi reconhecida.

**O capítulo aparece sem bandeira.** Verifique se o mapa informa o idioma ou se a obra possui idioma padrão. A fonte LycanToons recebe `pt-BR` como fallback.

**O botão Continuar leitura abre um capítulo inesperado.** Confira a marcação lido/não lido e o último capítulo aberto. A lógica usa o histórico local salvo em `lycantoons_leitura.json`.

**Bloqueio persistente ativo.** Não tente repetir requisições. Consulte o motivo e siga o procedimento de liberação da seção "Bloqueio e liberação manual".

**Orçamento atingido.** Aguarde a liberação indicada pelo limite diário ou pela janela móvel. Não apague `quota_state.json`.

## Manutenção e compatibilidade

`gerenciador_lycantoons.py` continua com esse nome por compatibilidade com os módulos e dados da versão anterior. `fonte_illusia.py` também permanece como um pequeno shim que redireciona imports antigos para `fontes/illusia.py`. A aplicação apresentada ao usuário chama-se **Μνήμη**.

Ao atualizar uma instalação existente:

1. Faça backup da pasta inteira.
2. Atualize os arquivos de código e interface do repositório.
3. Preserve `config.json`, `config_fontes.json` e a pasta `data/`.
4. Não substitua o catálogo pessoal por um catálogo de exemplo.
5. Execute `organizar_mneme.py --dry-run` para conferir a estrutura; depois inicie a aplicação.
6. Confira a biblioteca antes de iniciar downloads.

O código-fonte é a referência final de comportamento. Quando esta documentação e a implementação divergirem, verifique a implementação antes de assumir que uma função está disponível.

## Licença e fontes externas

O projeto é um gerenciador local. O usuário é responsável por respeitar os termos de uso das fontes, direitos autorais e legislação aplicável. Metadados podem vir do AniList; consulte os termos e a política da API do provedor antes de redistribuir dados ou imagens obtidos por ele.

## Correções da busca global (v3.1)

- O campo **Buscar uma obra** no cabeçalho é a entrada única da busca global: ao pressionar Enter, abre **Explorar obras** e consulta a biblioteca local e os adaptadores remotos compatíveis.
- Removido o campo duplicado **Buscar por título** da página Minha Biblioteca.
- A filtragem local por fonte usa o `fonte` persistido na obra, sem depender de inferência do adaptador.
- Chaves de metadados e nomes de arquivos de capas agora incluem a identidade da fonte quando não há `mneme_id` global. Isso evita colisões quando dois sites usam o mesmo ID/slug para obras diferentes e impede que a capa de uma obra apareça em outra.
- A capa de resultados locais continua sendo servida pelo registro correto da obra.

Após atualizar, preserve integralmente `data/`.

## v3.2.4 — capas remotas e títulos canônicos

- A pesquisa remota agora exibe a capa diretamente pela URL fornecida pela fonte; não baixa a imagem para cache apenas para mostrá-la nos resultados.
- A interface usa `cover_url` dos candidatos agrupados e mantém um placeholder somente quando a fonte não fornece uma URL utilizável ou o navegador não consegue carregá-la.
- O parser de páginas reconhece `h1[itemprop="name"]`, incluindo a estrutura usada pelo LycanToons (`.css-v103f6` / Chakra UI), em vez de usar o texto inteiro do cartão que contém capítulo, nota e tempo de atualização.
- A extração de imagens reconhece atributos de lazy-load e `srcset`, ignorando placeholders `data:image`.
- A URL de capa relativa é resolvida em relação à página canônica da obra.
- A confirmação etária do Illusia não é simulada nem aceita automaticamente.


## v3.2.7 — interface web corrigida e Edge visível

* Corrigido erro de sintaxe JavaScript em `renderSources()` na nova interface, que impedia a execução de todo o script e deixava os controles sem resposta.
* Corrigida a renderização de resultados locais da pesquisa: elementos de texto e ações agora ficam fora do elemento `<img>`.
* Playwright agora abre o Microsoft Edge em janela visível em todas as rotas da aplicação: LycanToons, Illusia e descoberta/pesquisa via registry.
* Mantidos os mecanismos por fonte, o fallback apenas para falhas recuperáveis e os bloqueios explícitos HTTP 403/429/503.
* Validação local: JavaScript passou em `node --check`, Python passou em `compileall` e os 32 testes automatizados passaram. Não foi executado teste de download real contra os sites.

## v3.2.6 — mecanismo integral por fonte

- Adicionado seletor persistente por fonte para método convencional ou Playwright visível.
- Adicionada opção independente para habilitar/desabilitar fallback Playwright; novas fontes recebem fallback habilitado por padrão.
- Pesquisa, metadados, mapa de capítulos e downloads dos conectores nativos agora respeitam o mecanismo selecionado.
- LycanToons passa a iniciar por padrão em Playwright visível; Illusia mantém o método convencional como primário e Playwright como fallback.
- Busca global executa as fontes em paralelo, preservando isolamento por conector.
- Fallback não é acionado para HTTP 403/429/503, CAPTCHA, desafios ou verificações de idade.
- Atualizados testes automatizados de política, persistência, modo visível e preservação de bloqueios.

## Atualização de interface e fila (dezembro de 2026)

- Cabeçalho reorganizado, com filtros Mangá, Manhwa e Novel.
- Capas na proporção 2:3, com o título abaixo; sinopse justificada.
- Download por capítulo imediato e prioritário; seção **Em Fila** com opção de limpar.
- Exclusão de capítulo e exclusão completa de obra, com confirmação.
- Capítulos lidos esmaecidos e destaque animado em *Ir ao atual*.
- Barra do leitor ocultável com um toque.
- Corrigido o armazenamento local das capas, que falhava por falta do `import hashlib`.
