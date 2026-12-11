# Lycantoons Local Archive Manager

> Gerenciador local em Python para catalogar obras e preservar capítulos
> e páginas para consulta offline, com retomada de downloads, limites de
> consumo, parada automática em caso de bloqueio, validação de integridade
> e fila persistente de tarefas.

## Informações do repositório

-   **Nome sugerido:** `lycantoons-local-archive-manager`
-   **Descrição curta para o GitHub:**
    `Gerenciador local em Python para catalogar obras do Lycantoons, preservar capítulos e páginas para consulta offline, retomar downloads incompletos e respeitar limites de acesso.`
-   **Plataforma-alvo:** Windows
-   **Interface:** terminal (CLI)
-   **Navegador automatizado:** Microsoft Edge (visível) via Playwright
-   **Versão documentada:** Python v6 (etapas 5 a 10) / BAT v3 / README v4

------------------------------------------------------------------------

# PARTE I --- GUIA DE INSTALAÇÃO E UTILIZAÇÃO

A Parte I é voltada a quem instala e usa o programa. A Parte II contém a
documentação técnica para manutenção do código, inclusive por IA.

## 1. Objetivo e recursos

O programa cadastra obras por URL, obtém o mapa de capítulos, consulta os
dados de páginas e salva as imagens em pastas locais. Recursos:

-   Catálogo local com múltiplas obras e importação de pastas existentes.
-   Download por capítulo, com retomada e validação de cada imagem.
-   **Limites de consumo:** 60 capítulos por dia e 30 capítulos em
    qualquer janela de 6 horas, persistidos entre execuções.
-   **Parada automática em bloqueio** (HTTP 403, 429 ou 503), com estado
    persistente que impede novas requisições até liberação manual.
-   **Intervalo mínimo entre requisições** e retentativas apenas para
    falhas transitórias.
-   **Quarentena e reconciliação** de arquivos suspeitos, sem apagar nada.
-   **Painel de progresso** (velocidade, tempo, ETA do capítulo).
-   **Fila persistente de tarefas** (obra inteira ou intervalo de
    capítulos).
-   **Logs estruturados** (JSON Lines) com rotação.

O programa funciona pelo terminal e não possui interface gráfica própria.

## 2. Estrutura dos arquivos

Coloque todos os arquivos do programa na mesma pasta (a biblioteca):

``` text
Manhwas/
├── gerenciador_lycantoons.py
├── fila_tarefas.py                # módulo obrigatório (fila de tarefas)
├── config.json                    # criado com padrões se não existir
├── Iniciar_Gerenciador_Lycantoons.bat
├── README.md
├── requirements.txt
├── catalogo.json                  # criado automaticamente
├── session_state.json             # bloqueio persistente (Circuit Breaker)
├── quota_state.json               # reservas de capítulos (criado na 1ª reserva)
├── fila_tarefas.json              # criado ao adicionar a 1ª tarefa
├── logs/
│   └── lycantoons.log             # JSON Lines, rotativo
├── necromante_catastrofico/       # uma pasta por obra
│   ├── capitulos.json
│   ├── ids.json
│   ├── falhas.txt
│   ├── api_cache/
│   ├── 001/
│   │   ├── 0001.avif ...
│   │   ├── manifesto.jsonl
│   │   ├── quarentena/            # só se houver arquivos suspeitos
│   │   └── .ok
│   └── 002/ ...
└── outra_obra/
```

A pasta que contém `gerenciador_lycantoons.py` é a raiz da biblioteca. Os
arquivos de estado (`session_state.json`, `quota_state.json`,
`fila_tarefas.json`, `catalogo.json`) ficam ao lado do script.

## 3. Requisitos

-   Windows 10 ou 11, Python 3 e Microsoft Edge instalados.
-   Conexão com a internet.
-   Dependências Python: `requests` e `playwright`.

``` powershell
python -m pip install requests playwright
```

Ou, usando o arquivo do repositório:

``` powershell
python -m pip install -r requirements.txt
```

O Playwright usa o Edge já instalado no sistema (`channel="msedge"`). O
navegador abre de forma **visível** durante os downloads.

## 4. Instalação e primeira execução

1.  Escolha ou crie a pasta da biblioteca (ex.:
    `C:\Users\SeuUsuario\Documents\Manhwas`).
2.  Baixe o repositório (**Code > Download ZIP** ou `git clone`) e
    extraia os arquivos nessa pasta: `gerenciador_lycantoons.py`,
    `fila_tarefas.py`, `config.json`, `Iniciar_Gerenciador_Lycantoons.bat`,
    `requirements.txt` e este README.
3.  Instale as dependências (seção 3).
4.  Execute `Iniciar_Gerenciador_Lycantoons.bat` ou, no PowerShell:

``` powershell
python .\gerenciador_lycantoons.py
```

Na primeira execução, `config.json` (se ausente) e `logs/` são criados. Se
não for possível criar o diretório de logs, o programa **aborta antes de
qualquer operação externa**.

**Arquivos de estado:** `session_state.json`, `quota_state.json`,
`fila_tarefas.json` e `catalogo.json` são criados pelo próprio programa e
não fazem parte do repositório. Se o `session_state.json` contiver
`"blocked": true`, nenhuma requisição ao site será feita (veja a seção
10). Ao atualizar uma instalação existente, **preserve os arquivos de
estado dela**.

## 5. Menu principal

  Opção   Função
  ------- -----------------------------------------------------------
  `1`     Adicionar nova obra pelo link
  `2`     Selecionar e continuar/gerenciar uma obra
  `3`     Verificar todas as obras cadastradas (resumo, sem rede)
  `4`     Abrir a pasta da biblioteca no Explorador de Arquivos
  `5`     Listar os nomes das obras cadastradas
  `6`     Estado de acesso / liberação manual do bloqueio
  `7`     Orçamento diário de capítulos (consulta os dois limites)
  `8`     Fila de tarefas (obras e intervalos)
  `0`     Sair

## 6. Adicionar uma obra

1.  Escolha `1` e cole o link da série (`lycantoons.com/series/slug`).
2.  O programa tenta obter o HTML da página e extrair a lista de
    capítulos.
3.  Se a obtenção online falhar, pede o caminho de um **HTML salvo
    manualmente** pelo navegador (ENTER cancela). Se a falha foi um
    bloqueio (403/429/503) e você cancelar, a operação termina com o erro
    de acesso, sem insistir.
4.  Cria a pasta da obra, grava `capitulos.json` e `ids.json` e registra a
    obra no `catalogo.json`.

## 7. Gerenciar uma obra

  Opção   Função
  ------- ----------------------------------------------------------
  `1`     Continuar / iniciar download
  `2`     Verificar capítulos e páginas baixadas (detalhado, sem rede)
  `3`     Atualizar a lista de capítulos no site
  `4`     Abrir a pasta da obra
  `5`     Remover a obra do catálogo (mantém os arquivos)
  `6`     Reconciliar arquivos e marcadores (.ok)
  `0`     Voltar

Remover a obra do catálogo **não** apaga a pasta.

## 8. Como o download funciona

Para cada capítulo do mapa local:

1.  Se existe `.ok` e todas as páginas esperadas passam na validação, o
    capítulo é pulado, sem gastar reserva nem fazer requisição.
2.  Caso contrário, o capítulo é **reservado** nos limites de consumo
    (seção 9). Se um limite estiver atingido, o download pausa.
3.  As URLs das páginas vêm do cache local (`api_cache/`) ou da API de
    páginas, consultada no Edge.
4.  Páginas já válidas são preservadas; arquivos inválidos e `.part`
    abandonados vão para a `quarentena`.
5.  Cada página faltante é aberta no Edge. A resposta precisa ser HTTP 200,
    `Content-Type` de imagem, assinatura binária reconhecida e pelo menos
    500 bytes.
6.  A imagem é gravada como `.part`, renomeada com a extensão real (AVIF,
    WebP, JPG, PNG ou GIF) e registrada no `manifesto.jsonl`.
7.  Ao final, se todas as páginas esperadas forem válidas, o `.ok` é
    criado.

Durante o processo aparecem a confirmação clássica
`Página X/Y: obtendo no Edge... OK` e o painel de progresso (seção 13).

## 9. Limites de consumo e configuração

Dois limites são aplicados **simultaneamente** e persistidos em
`quota_state.json`:

-   **60 capítulos por data local** do computador (renova ao mudar a data).
-   **30 capítulos em qualquer janela móvel de 6 horas** (atravessa a
    meia-noite; uma reserva às 10h só libera a vaga às 16h).

Regras: o capítulo é reservado antes da consulta à API; capítulos
iniciados contam mesmo se forem interrompidos ou falharem; repetir o mesmo
capítulo no mesmo dia não gera segunda reserva diária; reiniciar o programa
não zera os contadores. Se o arquivo de estado estiver ilegível, os
downloads são bloqueados (falha fechada).

Ordem de grandeza (estimativa, não garantia): 329 capítulos a 60 por dia
levam cerca de 6 dias, e com intervalo de 10 s por requisição cada
capítulo de ~10 páginas leva em torno de 2 minutos de espaçamento.

`config.json` (todas as seções e chaves são obrigatórias; chaves
desconhecidas, tipos errados e valores negativos são rejeitados):

  Seção / chave                                Padrão   Significado
  -------------------------------------------- -------- --------------------------------
  `requests.min_interval_seconds`              10.0     Intervalo mínimo global entre requisições
  `retry.max_attempts`                         3        Tentativas em falhas transitórias
  `retry.base_delay_seconds`                   5.0      Atraso base (dobra a cada tentativa)
  `retry.max_delay_seconds`                    60.0     Teto do atraso entre tentativas
  `timeouts.http_seconds`                      40       Timeout da consulta do mapa
  `timeouts.browser_navigation_ms`             60000    Timeout de navegação no Edge
  `download.page_interval_seconds`             2.0      Pausa após cada página baixada
  `download.chapter_interval_seconds`          5.0      Pausa após cada capítulo
  `limits.daily_chapter_limit`                 60       Capítulos por data local
  `limits.rolling_window_chapter_limit`        30       Capítulos por janela móvel
  `limits.rolling_window_hours`                6        Tamanho da janela (horas)
  `logging.enabled`                            true     Liga/desliga os logs
  `logging.directory`                          "logs"   Pasta dos logs
  `logging.max_bytes` / `logging.backup_count` 2097152 / 5   Rotação dos logs

Esses limites são controles operacionais **locais**: não são uma taxa
aprovada pelo site nem garantem ausência de bloqueios. Não os eleve para
tentar acelerar o processo.

## 10. Bloqueio persistente e liberação manual

Se qualquer requisição receber **HTTP 403, 429 ou 503**, o programa:

1.  grava `session_state.json` com `"blocked": true` (status, operação,
    data UTC e motivo);
2.  interrompe a operação e **não repete** a requisição;
3.  recusa qualquer nova requisição externa, inclusive em execuções
    futuras, enquanto o bloqueio estiver ativo.

A opção `6` do menu principal mostra o estado. Para registrar a liberação é
preciso digitar `LIBERAR`. Isso apenas grava uma decisão local; **não
confirma que o servidor voltou a aceitar requisições**. Libere somente
depois do prazo e de confirmar o restabelecimento por um canal autorizado
com o administrador do site. Não apague `session_state.json` para "reabrir"
o acesso.

## 11. Fila de tarefas

Menu principal, opção `8`:

  Opção   Função
  ------- -----------------------------------------------------------
  `1`     Adicionar obra inteira
  `2`     Adicionar intervalo de capítulos (inclusivo, ex.: 50 a 100)
  `3`     Listar tarefas
  `4`     Executar / retomar fila (exige digitar `EXECUTAR`)
  `5`     Recolocar tarefas com falha como pendentes (confirmação s/N)
  `0`     Voltar

Adicionar, listar e reprogramar **não acessam a internet**. A execução é
estritamente sequencial (uma obra por vez). Estados: `pending`, `running`,
`completed`, `failed`, `interrupted`, `paused_limit`. Se o programa fechar
com uma tarefa `running`, ela vira `interrupted` na próxima abertura e pode
ser retomada. A fila para quando há bloqueio persistente ou quando um limite
de consumo é atingido, preservando as tarefas restantes. Uma tarefa cuja
obra saiu do catálogo é marcada `failed`, sem apagar arquivos.

## 12. Retomar, verificar e reconciliar

**Retomar:** execute o download de novo; páginas válidas são preservadas e
só as faltantes são obtidas. Use `Ctrl+C` para interromper.

**Verificar (obra opção 2, principal opção 3):** compara a quantidade
esperada de páginas (`pageCount` ou cache da API) com os arquivos locais,
validando assinatura, extensão, tamanho mínimo e SHA-256 do manifesto
quando existir. Não usa a rede e não decodifica a imagem por completo.

**Reconciliar (obra opção 6):**

1.  Executa uma auditoria somente leitura e mostra capítulos completos e
    incompletos.
2.  Pergunta se deve aplicar correções locais (`s/N`).
3.  Se confirmado, move para `quarentena/` arquivos inválidos, duplicados e
    `.part`, cria `.ok` onde o capítulo está íntegro e remove `.ok`
    inconsistente. **Nada é apagado** e o `manifesto.jsonl` é preservado.

Dica: um capítulo íntegro sem `.ok` ainda consome reserva ao baixar; a
reconciliação recria o `.ok` sem usar a rede nem o orçamento.

## 13. Painel de progresso e logs

O painel mostra: posição do capítulo, páginas concluídas/total, velocidade
média da sessão (só páginas realmente baixadas), tempo decorrido, ETA do
**capítulo atual** (não da obra) e os contadores do dia e da janela de 6h.
Ao final, um resumo com capítulos tentados, falhas, páginas baixadas e
duração.

Os logs ficam em `logs/lycantoons.log` (JSON Lines, 2 MiB por arquivo, 5
arquivos antigos). Registram inicialização, requisições (status e duração),
retentativas, bloqueios, reservas, limites e resultado dos capítulos. URLs,
cookies, cabeçalhos e conteúdo de páginas **não** são registrados.

## 14. Atualizar a lista de capítulos

Obra opção `3`: consulta de novo a página da obra e regrava `capitulos.json`
e `ids.json`. Exige que o ID retornado coincida com o da obra cadastrada
(IDs provisórios `local:...` são substituídos pelo oficial). Faça backup
antes se houver dados importantes. A consulta usa a rede e está sujeita ao
mesmo bloqueio persistente.

## 15. Dados locais importantes

  Arquivo/pasta                Finalidade
  ---------------------------- ------------------------------------------------
  `catalogo.json`              Cadastro geral das obras
  `config.json`                Parâmetros de ritmo, limites e logs
  `session_state.json`         Bloqueio persistente (não apagar)
  `quota_state.json`           Reservas dos limites diário e móvel (preservar)
  `fila_tarefas.json`          Fila persistente de tarefas
  `logs/`                      Histórico operacional rotativo
  `capitulos.json`, `ids.json` Mapa de capítulos e IDs da API (por obra)
  `api_cache/`                 Respostas da API armazenadas localmente
  `001/`, `002/` ...           Imagens de cada capítulo (decimais: `012_5`)
  `.ok`                        Marcador de capítulo concluído e íntegro
  `manifesto.jsonl`            Registro das páginas salvas (com SHA-256)
  `quarentena/`                Arquivos suspeitos preservados
  `falhas.txt`                 Registro de falhas por obra

## 16. Solução de problemas

**`python` não é reconhecido ou abre a Microsoft Store.** Instale o
Python (`winget install -e --id Python.Python.3.12`), feche e reabra o
PowerShell. Se persistir, use `py` no lugar de `python` (e `py -m pip`);
para o `.bat`, troque `python` por `py` dentro dele.

**Erro de módulo `requests`/`playwright`.** `python -m pip install requests playwright`.

**O Edge não abre.** Confirme que o Edge está instalado e que o Playwright
está no mesmo ambiente Python usado para iniciar o programa.

**`config.json` inválido.** O programa não inicia e informa a chave com
problema; corrija o arquivo (nenhum padrão é aplicado em silêncio).

**"Bloqueio persistente ativo".** Veja a seção 10. Nenhuma requisição foi
feita.

**"Limite diário/móvel atingido".** Aguarde o horário informado na
mensagem; os limites não devem ser contornados.

**Obra não aparece no catálogo.** A pasta precisa estar diretamente dentro
da raiz e conter `capitulos.json` e `ids.json`; não há busca recursiva.

**O site retorna 403, 429, 503 ou desafio de acesso.** O programa para e
persiste o bloqueio. Ele não contorna Cloudflare, CAPTCHA, autenticação nem
controles de acesso. Solicite ao administrador do site um método de acesso
autorizado, uma liberação específica ou uma exportação oficial.

## 17. Uso responsável

Utilize o programa somente para conteúdo que você tenha autorização para
preservar e de acordo com os termos e as regras aplicáveis. A autorização
para preservar conteúdo não significa autorização para contornar
mecanismos técnicos de controle de acesso.

O projeto não implementa bypass de Cloudflare, CAPTCHA, autenticação,
fingerprint do navegador ou rotação de proxies para contornar bloqueios.

------------------------------------------------------------------------

# PARTE II --- DOCUMENTAÇÃO TÉCNICA PARA MANUTENÇÃO POR IA

**Regra de precedência:** o código-fonte (`gerenciador_lycantoons.py` e
`fila_tarefas.py`) é a implementação efetiva. Compare esta documentação com
o código antes de qualquer alteração; se divergirem, identifique a
divergência e não presuma que o texto descreve algo ainda existente.

**Base analisada:** `gerenciador_lycantoons.py` v6 (etapas 5 a 10),
`fila_tarefas.py`, `config.json` e `Iniciar_Gerenciador_Lycantoons.bat` v3,
em 11/12/2026. Os testes locais de desenvolvimento não são distribuídos
neste repositório.

## 1. Objetivo do projeto

Gerenciador local, executado no Windows pelo terminal, para organizar a
preservação de capítulos e páginas de obras do LYCANTOONS: cadastro por
URL, mapa de capítulos, consulta da API de páginas, download pelo Edge
visível (Playwright), retomada idempotente, verificação e reconciliação
locais, limites de consumo, bloqueio persistente e fila de tarefas. Não é um
navegador genérico, nem um leitor online, nem tem interface gráfica.

## 2. Arquivos do projeto

  Arquivo                                   Papel
  ----------------------------------------- ----------------------------------------------------
  `gerenciador_lycantoons.py`               Programa principal: menus, catálogo, mapa, API, download, validação, controladores
  `fila_tarefas.py`                         Fila local persistente; **não faz rede**
  `config.json`                             Parâmetros validados (ritmo, retry, timeouts, limites, logs)
  `Iniciar_Gerenciador_Lycantoons.bat`      Inicializador: UTF-8, `cd /d "%~dp0"`, `python gerenciador_lycantoons.py`, `pause`
  `requirements.txt`                        Dependências Python (`requests`, `playwright`)
  `catalogo.json`                           Lista JSON de obras (gerado)
  `session_state.json`                      Estado do Circuit Breaker
  `quota_state.json`                        Estado do orçamento de capítulos
  `fila_tarefas.json`                       Estado da fila
  `logs/lycantoons.log`                     Log JSONL rotativo

O `.bat` não contém lógica de download; não duplique nele funções do Python.

## 3. Ambiente e dependências

Python 3, Windows. Dependências: `requests` (consulta do mapa) e
`playwright` (API de páginas e imagens, `channel="msedge"`,
`headless=False`). Biblioteca padrão usada: `hashlib`, `json`, `re`, `sys`,
`time`, `shutil`, `logging` (`RotatingFileHandler`), `datetime`,
`email.utils`, `pathlib`, `urllib.parse`; `fila_tarefas.py` usa também `os`,
`tempfile` e `uuid`. Se `playwright` não estiver instalado, o menu e as
funções locais funcionam, e o download é recusado com mensagem de
instalação. Não substitua o Edge por outro navegador sem decisão explícita.

## 4. Inicialização e caminhos

``` python
BASE = Path(__file__).resolve().parent
ROOT = BASE
CATALOGO, FILA_PATH, CONFIG_PATH = ROOT/"catalogo.json", ROOT/"fila_tarefas.json", ROOT/"config.json"
```

A biblioteca é a pasta do script. **Efeitos colaterais na importação do
módulo:** carrega/cria `config.json`, configura o logger (cria `logs/`),
emite o evento `program_initialized` e instancia `DAILY_BUDGET`
(`quota_state.json`) e `REQUEST_CONTROLLER` (`session_state.json`). Testes
que importam o módulo devem isolar o diretório (ver seção 18).

## 5. Configuração (`carregar_config`)

`DEFAULT_CONFIG` define as seis seções (`requests`, `retry`, `timeouts`,
`download`, `limits`, `logging`). `_validar_config` exige exatamente essas
seções e chaves, tipos corretos, nenhum valor negativo e limites/tentativas
maiores que zero. Arquivo ausente: grava os padrões. Arquivo ilegível ou
inválido: `RuntimeError` e nenhuma requisição é iniciada (não há padrão
silencioso).

## 6. RequestController e Circuit Breaker

Todas as requisições externas (mapa, API, imagens) passam por
`REQUEST_CONTROLLER`.

-   `execute(label, operation)`: chama `ensure_allowed()`, respeita o
    intervalo mínimo global (`min_interval_seconds`), executa **uma**
    tentativa, registra duração/status e, se o status estiver em
    `BLOCK_STATUSES = {403, 429, 503}`, chama `activate_block` e levanta
    `SiteBlockedError`.
-   `execute_with_retry(...)`: repete somente exceções listadas em
    `retryable_exceptions` (`requests` ConnectionError/Timeout e timeout do
    Playwright) e respostas HTTP `RETRYABLE_HTTP_STATUSES = {500, 502,
    504}`, com atraso exponencial limitado (`base * 2^(n-1)`, teto
    `max_delay`) e respeitando `Retry-After` (segundos ou data HTTP).
    `SiteBlockedError` e `PersistentBlockError` nunca são repetidos.
-   `block_state()` lê `session_state.json` a cada operação. Estado
    ilegível levanta `PersistentBlockError` (**falha fechada**).
-   `activate_block` grava o estado de forma atômica (`.tmp` + `replace`)
    **antes** de devolver o controle; `clear_block` apenas registra a
    liberação manual (`blocked: false`, com status e data anteriores) e não
    testa o servidor.
-   O docstring da classe diz "não faz retries"; isso refere-se a `execute`.
    O retry existe em `execute_with_retry`.

Formato do estado bloqueado:

``` json
{"blocked": true, "http_status": 403, "request_label": "api_capitulo",
 "blocked_at_utc": "...", "reason": "Servidor respondeu HTTP 403."}
```

## 7. Orçamento de capítulos (`DailyChapterBudget`)

Persistido em `quota_state.json`:

``` json
{"date": "2026-12-11", "reserved": ["24:479"],
 "events": [{"key": "24:479", "at": "2026-12-11T10:00:00-03:00"}]}
```

`reserve(work_id, chapter_id)` usa a chave `"work_id:chapter_id"`. Se a
chave já consta em `reserved` no dia, devolve o snapshot sem nova reserva.
Levanta `DailyLimitReached` (limite diário) ou `RollingWindowLimitReached`
(janela móvel, com horário estimado da próxima vaga). A janela usa
timestamps absolutos e atravessa a meia-noite; o diário usa a data local e
reinicia ao mudar a data. Proteções: horário sem fuso, evento com
timestamp futuro (>60 s) ou estrutura inválida bloqueiam os downloads.
Migração conservadora do formato da etapa 5: reservas sem timestamp são
tratadas como feitas no momento da migração.

## 8. Logs estruturados

`configurar_logging` cria `logs/lycantoons.log` com `RotatingFileHandler`
e `JsonLineFormatter`. Campos de contexto permitidos por lista explícita
(`ALLOWED_CONTEXT`): `work_id`, `work_name`, `chapter_id`,
`chapter_number`, `operation`, `http_status`, `attempt`, `duration_ms`,
`error_type`, `pages_total`, `pages_downloaded`, `daily_used`,
`daily_limit`, `window_used`, `window_limit`, `wait_seconds`,
`request_label`. URLs, cookies, cabeçalhos e conteúdo **não** são logados.
Eventos: `program_initialized`, `program_terminated`, `request_finished`,
`request_failed`, `retry_scheduled`, `circuit_breaker_activated`,
`circuit_breaker_released`, `chapter_reserved`, `daily_budget_reached`,
`rolling_window_limit_reached`, `download_session_started/finished`,
`chapter_started/completed/incomplete/failed`,
`local_reconciliation_applied`. Se o log não puder ser inicializado, o
programa aborta antes de qualquer operação externa.

## 9. Catálogo e importação de obras locais

`catalogo.json` é uma lista JSON de obras (`id`, `slug`, `nome`, `url`,
`pasta`, `diretorio`, `adicionada_em`, `origem_importacao` opcional).
`diretorio` é recalculado como `ROOT / pasta` ao carregar. A gravação usa
`catalogo.tmp` + `replace`. JSON inválido interrompe o carregamento sem
sobrescrever (comportamento intencional).

`descobrir_obras_locais()` examina apenas subpastas diretas de `ROOT` com
`capitulos.json` (lista não vazia de objetos com `id` e `numero`) e
`ids.json` (objeto). Há reconhecimento explícito da pasta
`necromante_catastrofico` (slug `necromante-catastrofico`, id `24`); as
demais recebem ID provisório `local:<slug>`. A deduplicação considera
`slug` e `id`. `migrar_estrutura_antiga()` (rotina legada, com confirmação
`s/N`) pode mover pastas de `Documents`; nunca sobrescreve destino
existente.

## 10. Mapa de capítulos e API

`normalizar_link` aceita `http(s)` e os hosts `lycantoons.com` /
`www.lycantoons.com`, com caminho `/series/SLUG[...]`, e consulta
`/series/SLUG/1`. `obter_mapa` usa `requests` via
`execute_with_retry("mapa_da_obra")`; 403/429/503 levantam
`DesafioCloudflare`; se a extração falhar, pede um HTML salvo manualmente.
`extrair_series` lê os blocos `self.__next_f.push([1,"..."])`, localiza
`"seriesData":` e valida `id` e `capitulos` (**dependência frágil** da
estrutura interna do Next.js). `atualizar_mapa` exige ID igual ao
cadastrado (ou provisório `local:`) e regrava `capitulos.json` e
`ids.json`.

API: `https://lycantoons.com/api/chapters/{id}/view-pages`, consultada pelo
Edge (`page.goto`) via `execute_with_retry("api_capitulo")`. Exige HTTP 200
e `Content-Type` JSON; a resposta deve conter `pages` (lista não vazia) e é
gravada em `api_cache/<chapter_id>.json`. O cache é reutilizado
indefinidamente.

## 11. Validação, quarentena e reconciliação

-   `detectar_ext`: assinatura binária (JPG, PNG, WebP, AVIF, GIF).
-   `validar_arquivo_pagina(pasta, indice, manifesto)`: exige exatamente um
    arquivo para a página, assinatura reconhecida compatível com a
    extensão, tamanho >= 500 bytes e, se o manifesto tiver o registro, nome
    e SHA-256 coincidentes.
-   `carregar_manifesto_indice`: lê o JSONL tolerando linhas inválidas e
    mantendo o último registro por página.
-   `capitulo_completo_local`: sem `.part` pendente e todas as páginas
    válidas.
-   `_mover_para_quarentena`: move para `quarentena/` com sufixo de data e
    `.suspeito`, sem sobrescrever.
-   `reconciliar_capitulo/obra(aplicar=False)`: auditoria somente leitura
    por padrão; com `aplicar=True` move suspeitos/`.part`, cria ou remove
    `.ok`. Capítulos sem contagem esperada são listados como "sem contagem".
    Nunca apaga conteúdo nem altera o manifesto.
-   `verificar_obra` usa a mesma validação (lê cada arquivo inteiro; pode
    ser lenta em bibliotecas grandes).

## 12. Download (`baixar_obra`)

Retorna um dicionário `{"status", "chapters", "errors", "pages_downloaded"}`
com `status` em `completed`, `failed`, `paused_limit` ou `blocked`.

Fluxo por capítulo: (1) pula se `.ok` + validação completa; (2) remove `.ok`
inconsistente; (3) `DAILY_BUDGET.reserve` (limite atingido => `paused_limit`
e para); (4) `api_dados`; (5) para cada página: valida, move `.part` e
arquivo inválido para quarentena, abre a URL no Edge via
`execute_with_retry("imagem_capitulo")`, exige 200 + `image/*` + assinatura
+ >= 500 bytes, grava `.part` e renomeia, registra no manifesto
(`pagina`, `url_origem`, `arquivo`, `bytes`, `sha256`, `coletado_em_utc`,
`metodo_coleta`), imprime a confirmação clássica e aplica
`download.page_interval_seconds`; (6) revalida o capítulo e cria `.ok`;
(7) aplica `download.chapter_interval_seconds`.

Erros por capítulo vão para o terminal, para `falhas.txt` e para o log. O
download **encerra** (`blocked`) quando a exceção é `SiteBlockedError`,
`PersistentBlockError` ou a mensagem contém `HTTP 403`, `HTTP 429`,
`HTTP 503` ou `Content-Type` (esta última ocorre quando a API não devolve
JSON). Outras falhas de um capítulo (por exemplo, resposta de imagem
inválida ou HTTP 5xx após as retentativas) são registradas e o processo
segue para o próximo capítulo. O `finally` fecha o navegador e o
Playwright.

A confirmação `OK` só é impressa depois de validar a imagem, gravar o
arquivo e registrar o manifesto.

## 13. Painel de progresso (`DownloadProgress`)

Linha única atualizada com `\r`: `[pos/total] Cap. N | Páginas a/b |
Velocidade X pág/min | Decorrido | ETA capítulo | estado | dia u/l | 6h
u/l`. A velocidade usa só páginas baixadas na sessão; o ETA usa a taxa do
capítulo atual (o total de páginas só é conhecido após a consulta da API).
O painel é atualizado em linha separada e não substitui a confirmação
clássica de cada página.

## 14. Fila de tarefas (`fila_tarefas.py` e `menu_fila`)

Formato: `{"version": 1, "updated_at", "tasks": [...]}`; cada tarefa tem
`id` (12 hex), `work_id`, `slug`, `work_name`, `mode`
(`obra_inteira`/`intervalo`), `start`, `end` (strings), `status`,
`created_at`, `updated_at`, `last_result`. `carregar_fila` valida a
estrutura (arquivo inválido é preservado, com `ValueError`) e converte
`running` em `interrupted`. `salvar_fila` grava por arquivo temporário +
`fsync` + `os.replace`. `tarefas_pendentes` = `pending`, `interrupted`,
`paused_limit`. `filtrar_capitulos_intervalo` aplica o intervalo inclusivo
numérico (inicial <= final) sobre o mapa local.

Execução (`EXECUTAR`): para cada tarefa pendente localiza a obra por `id`
ou `slug` (ausente => `failed`, `work_not_in_catalog`), marca `running`,
chama `baixar_obra(obra, intervalo)` e grava o resultado; `blocked` vira
`interrupted`. Depois de cada tarefa, a fila para se houver bloqueio
persistente ou `paused_limit`. `KeyboardInterrupt` grava `interrupted` e
propaga. Sem paralelismo e sem múltiplas instâncias do Edge.

## 15. Tratamento de bloqueios e limites de acesso

O código atual **não implementa**: bypass de Cloudflare, resolução ou
contorno de CAPTCHA, falsificação de fingerprint, extração ou reutilização
de cookies/tokens de sessão, rotação de IP ou de proxies, técnicas stealth,
nem endpoints privados além do documentado no código. Em HTTP 403, 429,
503, resposta inesperada ou desafio de acesso a operação deve parar e o
bloqueio ser persistido. A orientação é solicitar ao administrador do site
um método de acesso autorizado, uma liberação específica ou uma exportação
oficial. Não introduza mecanismos de evasão. As pausas e os limites são
espaçamento de carga, não garantia de acesso.

## 16. Regras de integridade: o que futuras alterações NÃO devem quebrar

1.  **Preservar arquivos existentes.** Nunca apagar ou sobrescrever
    imagens; arquivos suspeitos vão para `quarentena`.
2.  **Não mover pastas automaticamente.** Migrações exigem confirmação e
    verificação de conflito.
3.  **Não sobrescrever catálogo, fila ou estado inválidos.** Informar o erro
    e preservar o arquivo.
4.  **Falha fechada.** `session_state.json`, `quota_state.json` e
    `config.json` ilegíveis impedem requisições/downloads; nunca liberam
    acesso por engano.
5.  **Manter o Circuit Breaker.** 403/429/503 => persistir o bloqueio, não
    repetir, não iniciar novas requisições. A liberação é manual e
    confirmada.
6.  **Manter os limites locais** (diário e janela móvel) e a reserva antes
    da consulta à API. Não reduzir salvaguardas nem aumentar limites padrão
    sem pedido explícito.
7.  **Todas as requisições externas passam pelo `RequestController`.**
8.  **Retomada idempotente.** Reexecutar não duplica páginas nem baixa de
    novo arquivos válidos.
9.  **Manter a validação binária das imagens** (assinatura, >= 500 bytes,
    SHA-256 do manifesto quando disponível). Nunca salvar HTML/JSON como
    página.
10. **`.ok` coerente:** só existe com todas as páginas esperadas válidas e
    sem `.part`.
11. **Manter o cache da API por capítulo** e o Edge visível, salvo decisão
    explícita.
12. **Fila sequencial**, sem paralelismo; adicionar/listar não faz rede;
    executar exige confirmação `EXECUTAR`.
13. **Não registrar URLs, cookies ou conteúdo nos logs.**
14. **Não adicionar bypass de bloqueios.**
15. **Compatibilidade com obras já cadastradas** e separação entre remover
    cadastro e apagar arquivos.
16. **Atualizar esta documentação** quando menus, caminhos, JSONs,
    dependências ou fluxos mudarem.

## 17. Pontos técnicos conhecidos para revisão futura

-   Importar o módulo tem efeitos colaterais (cria `config.json`, `logs/`,
    escreve `program_initialized`); testes sem isolamento poluem o log
    real.
-   O docstring de `RequestController` ("não faz retries") está
    desatualizado em relação a `execute_with_retry`.
-   Parada por texto: a decisão de encerrar o download inspeciona partes da
    mensagem de erro (`HTTP 403/429/503`, `Content-Type`); é frágil a
    mudanças de mensagem. Falhas como "resposta não é imagem" não contêm
    esses textos e não encerram o processo.
-   Um capítulo íntegro sem `.ok` consome reserva ao ser processado; a
    reconciliação evita isso.
-   O cache da API nunca expira; `atualizar_mapa` regrava os mapas sem
    versionar.
-   A descoberta de obras locais olha só subpastas diretas de `ROOT`; o
    reconhecimento por nome é fixo para `necromante_catastrofico`.
-   `verificar_obra` e a reconciliação leem cada arquivo inteiro.
-   O `.bat` usa `python`; com várias instalações pode apontar para outro
    interpretador (alternativa: `py`).
-   Os testes locais usados no desenvolvimento (`pytest`) não são
    distribuídos neste repositório; quem for alterar o código deve criar ou
    obter uma suíte com diretório temporário e dados fictícios (seção 18,
    etapa D).

## 18. Procedimento obrigatório para uma IA fazer atualizações

**Etapa A --- Inspeção.** Leia integralmente `gerenciador_lycantoons.py`,
`fila_tarefas.py`, `config.json`, o `.bat` e este README. Compare com o
código e liste divergências. Explique quais arquivos serão alterados e por
quê.

**Etapa B --- Preservação.** Não remova funcionalidades nem altere nomes de
arquivos, formatos JSON ou limites sem pedido. Preserve `catalogo.json`,
`session_state.json`, `quota_state.json`, `fila_tarefas.json`, mapas,
caches, manifestos, imagens, quarentena e logs da instalação existente;
**nunca substitua nem apague os arquivos de estado da instalação**. Não
adicione evasão de Cloudflare, CAPTCHA ou controles de acesso. Para mudanças
destrutivas, exija backup e confirmação.

**Etapa C --- Implementação.** Menor alteração possível, funções pequenas,
erros tratados e informativos (sem `except: pass`), compatibilidade
retroativa, documentação atualizada.

**Etapa D --- Testes mínimos.** Sempre com diretório temporário e dados
fictícios, sem requisições reais ao site e sem tocar a biblioteca real. A
suíte não é distribuída neste repositório; o `pytest` só se aplica a quem a
tiver localmente:

``` powershell
python -m py_compile gerenciador_lycantoons.py fila_tarefas.py
python -m pytest -q
```

Cobrir: catálogo vazio, com uma obra, importação local, duplicidade,
acentos/espaços em caminhos, retomada com páginas existentes e faltantes,
verificação sem navegador, quarentena/reconciliação (nada apagado),
Circuit Breaker (persistência e falha fechada), orçamento (relógio
simulado, meia-noite, janela móvel, estado corrompido), retry
(transitório vs. 403/429/503), config inválido, logs (JSONL sem URLs),
painel, fila (estados, `running` => `interrupted`, intervalo inclusivo) e
sintaxe do `.bat`. Isole o diretório antes de importar o módulo (seção 17).

**Etapa E --- Entrega.** Arquivos completos alterados, README atualizado
(duas partes), resumo objetivo das mudanças, testes realmente executados e
resultados, e instruções de substituição sem apagar a biblioteca. Não afirme
ter testado no Windows, no site real ou com a biblioteca real se isso não
ocorreu.

## 19. Prompt reutilizável para futuras sessões de manutenção

> Você está mantendo o projeto LYCANTOONS Gerenciador. Leia integralmente
> `README.md`, `gerenciador_lycantoons.py`, `fila_tarefas.py`,
> `config.json` e `Iniciar_Gerenciador_Lycantoons.bat` antes de propor
> alterações.
>
> O Python é a implementação real; a documentação é o mapa arquitetural e
> deve ser atualizada se ficar desatualizada. Preserve a estrutura da
> biblioteca, o catálogo, os mapas, os caches, as imagens, os manifestos, a
> quarentena, os logs e os arquivos de estado (`session_state.json`,
> `quota_state.json`, `fila_tarefas.json`). Não mova, apague ou sobrescreva
> dados existentes e não remova funcionalidades sem autorização explícita.
>
> Mantenha o Circuit Breaker, os limites de consumo e o intervalo mínimo
> entre requisições; não os afrouxe. Não implemente bypass de Cloudflare,
> CAPTCHA, autenticação ou controles de acesso. Se houver bloqueio,
> interrompa o acesso automatizado e recomende uma via autorizada pelo
> administrador do site.
>
> Faça somente a alteração solicitada, com compatibilidade retroativa.
> Valide a sintaxe, execute testes locais não destrutivos com dados
> simulados e atualize a documentação. Na entrega, forneça os arquivos
> completos, explique o que mudou, informe exatamente quais testes foram
> executados e dê instruções de substituição. Não afirme ter testado algo
> que não foi efetivamente executado.

## 20. Histórico de versão

  Data         Versão de referência               Observação
  ------------ ---------------------------------- ------------------------------------------------
  11/12/2026   Python v5 / BAT v3 / README v3     Base anterior: menu com listagem de obras, importação local de mapas existentes
  11/12/2026   Python v6, etapas 1 a 4 (inferidas)  Presentes no código e sem README próprio no material: `RequestController` (intervalo mínimo, Circuit Breaker, `session_state.json`), `config.json`, menu 6 (estado de acesso)
  11/12/2026   Python v6, etapa 5                 Orçamento diário (`quota_state.json`), reserva por capítulo, menu 7
  11/12/2026   Python v6, etapa 6                 Limites 60/dia e 30 por janela móvel de 6h, logs JSONL rotativos, retry também na API
  11/12/2026   Python v6, etapa 7                 Validação por assinatura/SHA-256, quarentena, reconciliação (menu da obra, opção 6)
  11/12/2026   Python v6, etapa 8                 Painel de progresso no terminal
  11/12/2026   Python v6, etapa 9                 Confirmação clássica `Página X/Y: obtendo no Edge... OK` restaurada; regressão (59 testes relatados)
  11/12/2026   Python v6, etapa 10                Fila persistente (`fila_tarefas.py`), menu 8, download por intervalo
  11/12/2026   README v4                          Consolidação das etapas 5 a 10 neste README, que passa a ser o único documento de leitura (LEIA-ME removido)

**Manutenção:** acrescente uma linha a cada entrega relevante, com a versão
real do Python e do BAT e um resumo da alteração.

## Fim da documentação técnica
