# Lycantoons Local Archive Manager

> Gerenciador local em Python para catalogar obras e preservar capítulos
> e páginas para consulta offline, com retomada de downloads e
> verificação de integridade básica dos arquivos.

## Informações do repositório

-   **Nome sugerido:** `lycantoons-local-archive-manager`
-   **Descrição curta para o GitHub:**
    `Gerenciador local em Python para catalogar obras do Lycantoons, preservar capítulos e páginas para consulta offline e retomar downloads incompletos.`
-   **Plataforma-alvo:** Windows
-   **Interface:** terminal (CLI)
-   **Navegador automatizado:** Microsoft Edge via Playwright

------------------------------------------------------------------------

# PARTE I --- GUIA DE INSTALAÇÃO E UTILIZAÇÃO

Esta parte é voltada a quem deseja instalar, configurar e utilizar o
programa. A Parte II contém a documentação técnica destinada à
manutenção do código, inclusive por ferramentas de IA.

## 1. Objetivo

O Lycantoons Local Archive Manager organiza uma biblioteca local de
obras do site Lycantoons. O programa cadastra obras por URL, obtém o
mapa de capítulos, consulta os dados de páginas e salva as imagens em
pastas locais.

Principais recursos:

-   Cadastro de obras por link.
-   Catálogo local com múltiplas obras.
-   Importação de pastas existentes que já contenham mapas de capítulos.
-   Download de páginas por capítulo.
-   Retomada de downloads interrompidos.
-   Verificação local de capítulos e páginas faltantes.
-   Atualização do mapa de capítulos.
-   Listagem das obras cadastradas.
-   Abertura das pastas da biblioteca e de cada obra.

O programa funciona pelo terminal. Não possui interface gráfica própria.

## 2. Estrutura dos arquivos

Coloque os arquivos do programa na mesma pasta. Exemplo:

``` text
Manhwas/
├── gerenciador_lycantoons.py
├── Iniciar_Gerenciador_Lycantoons.bat
├── README.md
├── catalogo.json                 # criado automaticamente
├── necromante_catastrofico/      # uma pasta por obra
│   ├── capitulos.json
│   ├── ids.json
│   ├── api_cache/
│   ├── 001/
│   ├── 002/
│   └── ...
└── outra_obra/
```

A pasta que contém `gerenciador_lycantoons.py` é a raiz da biblioteca. O
catálogo e as pastas das obras ficam nela. Não é necessário criar
manualmente uma pasta `Obras`.

## 3. Requisitos

-   Windows 10 ou 11.
-   Python 3 instalado e disponível pelo comando `python`.
-   Microsoft Edge instalado.
-   Conexão com a internet para consultar o site e baixar páginas.

Dependências Python:

-   `requests`
-   `playwright`

Instale-as pelo PowerShell:

``` powershell
python -m pip install requests playwright
```

O Playwright utiliza o Microsoft Edge instalado no sistema. O navegador
é aberto de forma visível durante o processo de download.

## 4. Instalação e primeira execução

1.  Crie ou escolha uma pasta para a biblioteca, por exemplo
    `C:\Users\SeuUsuario\Documents\Manhwas`.
2.  Coloque `gerenciador_lycantoons.py` e
    `Iniciar_Gerenciador_Lycantoons.bat` nessa pasta.
3.  Abra o PowerShell nessa pasta.
4.  Instale as dependências com o comando da seção anterior.
5.  Execute `Iniciar_Gerenciador_Lycantoons.bat`.

Também é possível executar diretamente:

``` powershell
python .\gerenciador_lycantoons.py
```

O catálogo `catalogo.json` é criado automaticamente quando necessário.

## 5. Menu principal

O menu principal oferece as seguintes opções:

  Opção   Função
  ------- -------------------------------------------------------
  `1`     Adicionar nova obra pelo link
  `2`     Selecionar e continuar/gerenciar uma obra
  `3`     Verificar todas as obras cadastradas
  `4`     Abrir a pasta da biblioteca no Explorador de Arquivos
  `5`     Listar os nomes das obras cadastradas
  `0`     Sair

Na opção `5`, o programa exibe uma lista numerada com os nomes das obras
e o total cadastrado.

## 6. Adicionar uma obra

1.  No menu principal, escolha `1`.
2.  Cole o link da página da série no Lycantoons.
3.  O programa valida o endereço e tenta obter o HTML da página.
4.  A partir dos dados da série, extrai o identificador e a lista de
    capítulos.
5.  Cria uma pasta para a obra e salva os mapas locais.
6.  Registra a obra no `catalogo.json`.

O programa também pode solicitar um arquivo HTML salvo manualmente pelo
navegador quando não consegue obter o mapa automaticamente. Informe o
caminho completo do arquivo, se solicitado.

O endereço esperado é uma página de série do domínio `lycantoons.com`,
com caminho semelhante a `/series/slug-da-obra`.

## 7. Gerenciar uma obra

No menu principal, escolha `2` e selecione a obra. O menu da obra
permite:

  Opção   Função
  ------- ----------------------------------------
  `1`     Iniciar ou continuar o download
  `2`     Verificar capítulos e páginas baixadas
  `3`     Atualizar a lista de capítulos no site
  `4`     Abrir a pasta da obra
  `5`     Remover a obra do catálogo
  `0`     Voltar ao menu principal

**Atenção:** remover uma obra do catálogo não deve ser confundido com
apagar sua pasta. Os arquivos locais são preservados pelo fluxo de
remoção do cadastro.

## 8. Como o download funciona

Para cada capítulo, o programa:

1.  Obtém o ID do capítulo no mapa local.
2.  Consulta o endpoint de páginas ou utiliza a resposta previamente
    armazenada em cache.
3.  Abre as URLs das imagens no Microsoft Edge controlado pelo
    Playwright.
4.  Verifica se a resposta contém uma imagem válida.
5.  Salva cada página na pasta correspondente ao capítulo.
6.  Registra os dados da página no manifesto.
7.  Marca o capítulo como concluído quando todas as páginas esperadas
    estiverem presentes.

As imagens podem ser salvas em formatos como AVIF, WebP, JPG ou PNG,
conforme o conteúdo recebido.

## 9. Retomar downloads interrompidos

O programa foi projetado para continuar um download incompleto:

-   Capítulos completos são ignorados quando suas páginas continuam
    presentes.
-   Páginas já existentes são preservadas.
-   Páginas faltantes são baixadas novamente.
-   Arquivos temporários `.part` não são considerados páginas
    concluídas.
-   O arquivo `.ok` indica que o capítulo foi concluído.

Para interromper, use `Ctrl+C` no terminal. Depois, execute o
gerenciador novamente e selecione a mesma obra para continuar.

Não apague manualmente `.ok`, `manifesto.jsonl`, `api_cache` ou os mapas
sem entender o efeito. Em caso de dúvida, faça uma cópia de segurança da
pasta da obra antes de qualquer alteração.

## 10. Verificar downloads

A opção `3` do menu principal verifica todas as obras cadastradas. A
opção `2` do menu da obra verifica uma obra individualmente.

A verificação compara a quantidade esperada de páginas com os arquivos
encontrados nas pastas dos capítulos. Ela não inicia downloads.

A verificação é local: não garante que o conteúdo remoto ainda esteja
disponível e não substitui uma inspeção visual de todas as imagens.

## 11. Atualizar a lista de capítulos

No menu de uma obra, escolha `3`. O programa tenta obter novamente o
mapa de capítulos e atualizar `capitulos.json` e `ids.json`.

Faça backup da pasta da obra antes de atualizar o mapa se houver dados
importantes ou alterações locais. Uma atualização pode refletir mudanças
feitas no site, como inclusão ou remoção de capítulos.

## 12. Dados locais importantes

  -----------------------------------------------------------------------
  Arquivo/pasta                       Finalidade
  ----------------------------------- -----------------------------------
  `catalogo.json`                     Cadastro geral das obras

  `capitulos.json`                    Dados dos capítulos da obra

  `ids.json`                          Relação entre número do capítulo e
                                      ID utilizado pela API

  `api_cache/`                        Respostas da API armazenadas
                                      localmente

  `001/`, `002/` etc.                 Imagens de cada capítulo

  `.ok`                               Marcador de capítulo concluído

  `manifesto.jsonl`                   Registro das páginas salvas

  `falhas.txt`                        Registro de falhas ocorridas
  -----------------------------------------------------------------------

## 13. Solução de problemas

**O comando `python` não é reconhecido**

Instale o Python e habilite a opção de adicionar Python ao `PATH`. Feche
e abra novamente o PowerShell.

**Erro de módulo `requests` ou `playwright`**

Execute:

``` powershell
python -m pip install requests playwright
```

**O Edge não abre**

Confirme que o Microsoft Edge está instalado e atualizado. Verifique
também se o Playwright está instalado no mesmo ambiente Python usado
para iniciar o programa.

**A obra não aparece no catálogo**

Confirme que a pasta da obra está diretamente dentro da pasta que contém
o script e que ela possui `capitulos.json` e `ids.json`. O programa não
faz uma busca recursiva em todo o computador.

**O download foi interrompido**

Execute o programa novamente e selecione a obra. O fluxo de retomada
verifica os arquivos locais e tenta obter apenas as páginas faltantes.

**O site retorna 403, 429, 503 ou apresenta um desafio de acesso**

Interrompa a operação. O programa não tenta contornar Cloudflare,
CAPTCHA, autenticação ou controles de acesso. Solicite ao administrador
do site um método de acesso autorizado, uma liberação específica ou uma
exportação oficial.

## 14. Uso responsável

Utilize o programa somente para conteúdo que você tenha autorização para
preservar e de acordo com os termos e as regras aplicáveis. A
autorização para preservar conteúdo não significa autorização para
contornar mecanismos técnicos de controle de acesso.

O projeto não implementa bypass de Cloudflare, CAPTCHA, autenticação,
fingerprint do navegador ou rotação de proxies para contornar bloqueios.

------------------------------------------------------------------------

# PARTE II --- DOCUMENTAÇÃO TÉCNICA PARA MANUTENÇÃO POR IA

Esta seção é destinada a desenvolvedores e modelos de IA que precisem
compreender, corrigir ou ampliar o projeto. Ela documenta arquitetura,
dados, funções, fluxos, limitações, invariantes e procedimentos de
teste.

**Regra de precedência:** o código-fonte atual
(`gerenciador_lycantoons.py`) é a implementação efetiva. Esta
documentação deve ser comparada com o código antes de cada alteração. Se
houver divergência, identifique-a; não presuma que o texto descreve uma
funcionalidade ainda existente.

# LYCANTOONS --- Documento técnico de continuidade para manutenção por IA

**Esta seção:** documentação técnica incorporada ao README principal do
repositório.\
**Escopo:** descrever o comportamento do gerenciador Python, seu
inicializador `.bat`, a estrutura de dados e as regras que devem ser
preservadas em futuras alterações.\
**Base analisada:** `gerenciador_lycantoons.py` versão 5,
`Iniciar_Gerenciador_Lycantoons.bat` versão 3 e
`LEIA-ME_Gerenciador_Lycantoons.txt` versão 3, disponíveis em
11/12/2026.

> Este documento descreve o código analisado. Se o código for alterado,
> atualize esta documentação na mesma entrega. Em caso de divergência, o
> código-fonte efetivamente fornecido pelo usuário é a fonte de verdade;
> não presuma que esta documentação ainda representa a versão mais
> recente.

------------------------------------------------------------------------

## 1. Objetivo do projeto

O projeto é um gerenciador local, executado no Windows pelo terminal,
para organizar a preservação de capítulos e páginas de obras hospedadas
no site LYCANTOONS.

O programa permite:

1.  Cadastrar uma obra a partir de sua URL.
2.  Obter e armazenar o mapa de capítulos.
3.  Consultar a API de páginas de cada capítulo.
4.  Baixar páginas de capítulos usando uma janela visível do Microsoft
    Edge controlada pelo Playwright.
5.  Retomar downloads incompletos sem baixar novamente arquivos já
    presentes e válidos.
6.  Verificar localmente quais capítulos e páginas estão completos.
7.  Atualizar o mapa de capítulos.
8.  Manter um catálogo local de obras.
9.  Importar pastas existentes que já contenham mapas locais válidos.
10. Listar as obras cadastradas e abrir pastas da biblioteca.

O projeto não é um navegador genérico, não é um leitor online e não
possui interface gráfica própria. A interface é um menu textual no
terminal.

## 2. Arquivos do projeto

### `gerenciador_lycantoons.py`

É o programa principal. Contém a interface de menus, leitura e gravação
do catálogo, extração do mapa de capítulos, comunicação com a API,
download das páginas, verificação dos arquivos e tratamento de erros.

### `Iniciar_Gerenciador_Lycantoons.bat`

Inicializador do Windows. Seu comportamento atual é:

1.  Desativa a exibição de comandos (`@echo off`).
2.  Configura o terminal para UTF-8 (`chcp 65001`).
3.  Muda o diretório de trabalho para a pasta onde o próprio `.bat` está
    (`cd /d "%~dp0"`).
4.  Executa `python gerenciador_lycantoons.py`.
5.  Informa se o processo terminou com erro.
6.  Executa `pause` para manter a janela aberta.

O `.bat` não contém a lógica de download. Não duplique nele
funcionalidades que pertencem ao Python.

### `LEIA-ME_Gerenciador_Lycantoons.txt`

É um guia curto de instalação e uso. Não substitui este documento
técnico: não descreve em profundidade as funções, o formato dos dados,
as regras de retomada, as invariantes nem os procedimentos de
manutenção.

### `catalogo.json`

Arquivo criado automaticamente na raiz da biblioteca. Armazena uma lista
JSON com os metadados das obras cadastradas. Não deve ser editado
manualmente sem compreender o formato e fazer uma cópia de segurança.

### Arquivos por obra

Cada obra possui sua própria pasta, diretamente dentro da pasta da
biblioteca.

------------------------------------------------------------------------

## 3. Ambiente e dependências

**Sistema-alvo:** Windows, com Python 3 instalado e acessível pelo
comando `python`.

**Dependências Python:**

-   `requests`: requisições HTTP usadas para consultar a página da obra.
-   `playwright`: automação do navegador para consultar a API e abrir as
    URLs das imagens.

Módulos usados da biblioteca padrão:

-   `hashlib`, `json`, `re`, `sys`, `time`, `random`, `shutil`
-   `datetime`, `pathlib`, `urllib.parse`

Instalação documentada:

``` powershell
python -m pip install requests playwright
```

O código inicia o Playwright com `channel="msedge"` e `headless=False`.
Portanto, depende de uma instalação funcional do Microsoft Edge. Não
substitua silenciosamente o Edge por outro navegador: isso altera o
ambiente de execução e deve ser tratado como mudança explícita.

O código tenta importar `sync_playwright`. Se Playwright não estiver
instalado, o programa ainda pode abrir o menu e executar algumas funções
locais, mas o download é interrompido com uma mensagem de instalação.

------------------------------------------------------------------------

## 4. Caminhos e organização da biblioteca

O diretório-base é calculado dinamicamente:

``` python
BASE = Path(__file__).resolve().parent
ROOT = BASE
CATALOGO = ROOT / "catalogo.json"
```

Consequência: a biblioteca é a própria pasta que contém
`gerenciador_lycantoons.py`. O programa não depende de um caminho
absoluto fixo como `C:\Users\Admin\Documents\Manhwas`.

Estrutura esperada:

``` text
Manhwas/
├── gerenciador_lycantoons.py
├── Iniciar_Gerenciador_Lycantoons.bat
├── LEIA-ME_Gerenciador_Lycantoons.txt
├── DOCUMENTACAO_TECNICA_IA_LYCANTOONS.md
├── catalogo.json
├── Nome_da_Obra_slug/
│   ├── capitulos.json
│   ├── ids.json
│   ├── api_cache/
│   ├── 001/
│   │   ├── 0001.avif
│   │   ├── 0002.avif
│   │   ├── manifesto.jsonl
│   │   └── .ok
│   ├── 002/
│   └── falhas.txt
└── Outra_Obra_slug/
```

Os nomes e a quantidade de capítulos/páginas variam. A pasta `api_cache`
só aparece quando respostas da API são armazenadas. `falhas.txt` só
aparece quando ocorrem erros durante tentativas de download.

**Regra importante:** não mover a pasta do script isoladamente sem
considerar que `ROOT` acompanha a localização do script. Mover o script
muda a raiz usada para o catálogo e para as obras. Antes de alterar essa
regra, planeje uma migração compatível.

------------------------------------------------------------------------

## 5. Catálogo de obras (`catalogo.json`)

O catálogo é uma lista JSON. Cada item representa uma obra e pode conter
campos como:

``` json
{
  "id": "24",
  "slug": "necromante-catastrofico",
  "nome": "Necromante Catastrófico",
  "url": "https://lycantoons.com/series/necromante-catastrofico",
  "pasta": "necromante_catastrofico",
  "diretorio": "C:\\caminho\\para\\Manhwas\\necromante_catastrofico",
  "adicionada_em": "data/hora ISO 8601",
  "origem_importacao": "mapa local existente"
}
```

O exemplo é ilustrativo; não significa que todos os campos estarão
presentes em todas as obras antigas.

O campo `pasta` identifica a pasta da obra dentro da raiz. O campo
`diretorio` é normalizado durante o carregamento para apontar para
`ROOT / pasta`.

A gravação usa um arquivo temporário `catalogo.tmp` e depois substitui
`catalogo.json`, reduzindo o risco de deixar o catálogo parcialmente
gravado.

Se o JSON estiver inválido, o programa exibe um aviso e interrompe o
carregamento em vez de sobrescrever automaticamente o catálogo
corrompido. **Preservar o catálogo em caso de erro é comportamento
intencional.**

A deduplicação na importação considera `slug` e `id`. Tenha cuidado ao
mudar essa regra: IDs provisórios locais e IDs oficiais podem ser
diferentes.

------------------------------------------------------------------------

## 6. Importação de obras locais existentes

Na inicialização, `carregar_catalogo()`:

1.  Cria a raiz, se necessário.
2.  Lê `catalogo.json`, caso exista.
3.  Corrige o campo `diretorio` de cada obra para `ROOT / pasta`.
4.  Examina as subpastas diretas da raiz por meio de
    `descobrir_obras_locais()`.
5.  Considera uma pasta candidata quando contém `capitulos.json` e
    `ids.json`.
6.  Valida se `capitulos.json` é uma lista não vazia de objetos com `id`
    e `numero`, e se `ids.json` é um objeto JSON.
7.  Cadastra as obras ainda não reconhecidas, sem mover ou apagar os
    arquivos existentes.
8.  Salva o catálogo quando encontra novas obras.

Existe um dicionário de reconhecimento explícito para
`necromante_catastrofico`, que associa essa pasta a:

-   Nome: `Necromante Catastrófico`
-   Slug: `necromante-catastrofico`
-   ID: `24`

Para pastas não conhecidas, o programa gera nome e slug aproximados a
partir do nome da pasta e usa um ID provisório no formato
`local:<slug>`. A atualização do mapa pode substituir esse ID provisório
pelo ID oficial retornado pelo site, desde que a validação prevista no
código seja satisfeita.

**Limitação atual:** a descoberta examina apenas subpastas diretas de
`ROOT`, não procura recursivamente em toda a unidade ou em `Documents`.

Também existe uma rotina de migração legada que procura determinados
locais antigos em `Documents`. Ela pode mover arquivos se o usuário
confirmar. Não amplie operações de movimentação automática sem
confirmação explícita e sem verificar conflitos.

------------------------------------------------------------------------

## 7. Interface e menus

### Menu principal

  ---------------------------------------------------------------------
  Opção                              Comportamento
  ---------------------------------- ----------------------------------
  1\. Adicionar nova obra pelo link  Solicita URL, obtém o mapa e cria
                                     o cadastro/pasta da obra.

  2\. Continuar / gerenciar uma obra Abre a seleção de obra e o menu
                                     específico dela.

  3\. Verificar todas as obras       Executa verificação local resumida
                                     para cada obra cadastrada.

  4\. Abrir pasta da biblioteca      Abre `ROOT` no Explorador de
                                     Arquivos do Windows.

  5\. Listar obras cadastradas       Mostra os nomes das obras e o
                                     total cadastrado.

  0\. Sair                           Encerra o programa.
  ---------------------------------------------------------------------

### Menu de uma obra

  ---------------------------------------------------------------------
  Opção                              Comportamento
  ---------------------------------- ----------------------------------
  1\. Continuar / iniciar download   Executa o fluxo de download e
                                     retomada.

  2\. Verificar capítulos e páginas  Faz a auditoria local da obra.
  baixadas                           

  3\. Atualizar lista de capítulos   Obtém novamente o mapa e grava
  no site                            `capitulos.json` e `ids.json`.

  4\. Abrir pasta da obra            Abre a pasta da obra no
                                     Explorador.

  5\. Remover obra do catálogo       Remove apenas o cadastro; preserva
                                     os arquivos da obra.

  0\. Voltar                         Retorna ao menu anterior.
  ---------------------------------------------------------------------

A opção 5 do menu principal é diferente da opção 5 do menu da obra. A
primeira lista nomes; a segunda remove o cadastro sem apagar os dados.

------------------------------------------------------------------------

## 8. Cadastro de uma nova obra

O usuário fornece uma URL de série do LYCANTOONS. `normalizar_link()`:

-   Aceita `http` ou `https`.
-   Aceita os hosts `lycantoons.com` e `www.lycantoons.com`.
-   Exige caminho no formato `/series/SLUG` ou `/series/SLUG/...`.
-   Extrai o slug e normaliza a consulta para a página `/series/SLUG/1`.

`obter_mapa()` tenta obter o HTML com `requests`. Se o site responder
com HTTP 403, 429 ou 503, o código trata como acesso recusado/desafio e
não tenta contornar o bloqueio.

Se não conseguir extrair o mapa do HTML online, solicita opcionalmente o
caminho de um arquivo HTML que o usuário tenha salvo manualmente pelo
navegador.

`extrair_series()` procura os dados serializados pelo Next.js, localiza
`seriesData`, decodifica o objeto JSON e valida os campos essenciais
`id` e `capitulos`. Os capítulos são ordenados pelo campo `numero`.

Após o mapa ser obtido, o programa verifica se a obra já está cadastrada
por ID ou slug, cria uma pasta com nome seguro e grava:

-   `capitulos.json`: lista de capítulos retornada pelo site.
-   `ids.json`: relação entre número do capítulo e ID da API.

O catálogo recebe os metadados da obra, mas não armazena a lista inteira
de capítulos dentro dele.

**Fragilidade conhecida:** a extração depende da estrutura interna do
HTML/Next.js e do nome/caminho de `seriesData`. Se o site mudar sua
implementação, será necessário adaptar e testar `extrair_series()`.

------------------------------------------------------------------------

## 9. Mapa de capítulos e arquivos JSON

### `capitulos.json`

É a lista de objetos de capítulo obtida do `seriesData.capitulos`. O
código usa pelo menos os campos:

-   `id`: identificador do capítulo usado no endpoint da API.
-   `numero`: número do capítulo.
-   `pageCount`: quantidade esperada de páginas, quando fornecida.

Outros campos recebidos do site podem permanecer no JSON.

### `ids.json`

É um dicionário que relaciona o número do capítulo ao ID:

``` json
{
  "1": 479,
  "2": 480
}
```

O exemplo é ilustrativo. A numeração pode incluir capítulos decimais; a
função `chave()` normaliza números inteiros para inteiros e mantém
valores fracionários.

### Atualização do mapa

A opção de atualização consulta novamente a URL da obra, valida o ID da
série e grava os dois arquivos de mapa. Para obras com ID provisório
`local:...`, a atualização pode estabelecer o ID oficial. Para uma obra
já associada a ID oficial, o código exige correspondência com o ID
retornado; caso contrário, cancela a atualização.

**Risco que deve ser considerado em futuras mudanças:** atualizar o mapa
substitui os arquivos `capitulos.json` e `ids.json` existentes. Não
altere esse comportamento sem decidir como preservar capítulos
removidos, metadados locais ou histórico. Idealmente, faça backup antes
de uma atualização destrutiva.

------------------------------------------------------------------------

## 10. API e cache

Endpoint configurado:

``` text
https://lycantoons.com/api/chapters/{id}/view-pages
```

Para cada capítulo, o código consulta a API usando o ID do capítulo. A
resposta deve ser um objeto JSON com uma lista não vazia chamada
`pages`.

O retorno é salvo em:

``` text
<obra>/api_cache/<chapter_id>.json
```

Quando o cache existe, o programa o reutiliza e não consulta novamente a
API para aquele capítulo. Isso reduz requisições e permite retomar
operações com dados já obtidos.

A função `api_dados()` valida a estrutura mínima da resposta antes de
devolver a lista de URLs.

Não assuma que o cache é atualizado automaticamente. Se o conteúdo
remoto mudar, o cache existente pode continuar sendo usado. Uma eventual
função de limpar/renovar cache deve ser explícita, seletiva e
documentada.

------------------------------------------------------------------------

## 11. Download das páginas

`baixar_obra()` percorre os capítulos ordenados do mapa local.

Fluxo por capítulo:

1.  Cria a pasta do capítulo, usando `pasta_cap()`. Exemplos: `001`,
    `002`, `010`.
2.  Se existir `.ok`, verifica se as páginas esperadas ainda estão
    presentes. Se estiverem, pula o capítulo.
3.  Se `.ok` existir, mas houver página faltante, remove o marcador
    `.ok` e retoma o capítulo.
4.  Obtém as URLs pela API ou pelo cache.
5.  Para cada página, verifica se já existe um arquivo válido com o
    índice esperado.
6.  Se a página já existir, pula o download.
7.  Caso contrário, abre a URL no Microsoft Edge por Playwright.
8.  Exige resposta HTTP 200 e `Content-Type` iniciado por `image/`.
9.  Lê o corpo da resposta e valida assinatura/formato da imagem.
10. Grava primeiro em `.part` e depois renomeia para a extensão
    detectada.
11. Acrescenta um registro ao `manifesto.jsonl`.
12. Ao final, confere se todas as páginas esperadas existem; se sim,
    cria `.ok`.

Extensões reconhecidas pela assinatura binária: JPG, PNG, WebP, AVIF e
GIF.

A validação também exige corpo com pelo menos 500 bytes. Não remova
validações de conteúdo sem substituí-las por validações equivalentes:
uma resposta HTML de erro não deve ser salva como imagem.

O código usa pausas aleatórias entre páginas e capítulos. Essas pausas
são apenas espaçamento de requisições; **não garantem acesso nem evitam
bloqueios**.

### Arquivos de controle por capítulo

-   `.ok`: marcador de que o capítulo foi concluído e verificado pelo
    fluxo de download.
-   `manifesto.jsonl`: histórico de páginas gravadas, com índice, URL de
    origem, nome do arquivo, tamanho, SHA-256, data UTC e método de
    coleta.
-   `*.part`: arquivo temporário durante a gravação; não deve ser
    considerado página concluída.
-   `0001.avif`, `0002.jpg` etc.: páginas baixadas. A extensão depende
    do conteúdo real.

O manifesto é acrescentado linha a linha. Ele é um registro auxiliar; a
retomada verifica principalmente a presença dos arquivos de imagem e o
marcador `.ok`.

------------------------------------------------------------------------

## 12. Retomada e interrupção

A retomada é baseada nos arquivos já presentes:

-   Páginas existentes e com tamanho maior que zero são consideradas
    presentes.
-   Páginas faltantes são baixadas novamente.
-   Capítulos com `.ok` e todas as páginas esperadas são ignorados.
-   Capítulos incompletos são reprocessados.
-   `Ctrl+C` interrompe a execução; o bloco `finally` fecha o navegador
    e encerra o Playwright.
-   Na próxima execução, o programa verifica novamente os arquivos
    locais.

Não prometa retomada perfeita em qualquer ponto de falha. Por exemplo,
uma interrupção entre a gravação da imagem e a gravação do manifesto
pode deixar a imagem no disco sem a linha correspondente no manifesto. A
imagem pode ainda ser reconhecida pela rotina de retomada.

------------------------------------------------------------------------

## 13. Verificação local

`verificar_obra()` não inicia downloads. Ela compara o mapa local com as
imagens presentes em cada pasta.

A quantidade esperada vem primeiro de `pageCount` em `capitulos.json`;
se esse campo não estiver disponível, tenta inferir a quantidade pelo
cache da API.

Para cada página esperada, procura um arquivo com o índice
correspondente e extensão reconhecida. O relatório apresenta:

-   capítulos completos;
-   capítulos incompletos;
-   capítulos sem contagem de páginas;
-   páginas encontradas;
-   páginas faltantes;
-   detalhamento de capítulos incompletos, quando solicitado.

A verificação é local e depende da qualidade do mapa/cache. Ela não
confirma se o conteúdo remoto continua disponível nem se uma imagem
local é visualmente correta. A checagem de presença/tamanho não equivale
a validação criptográfica de todos os arquivos.

A opção 3 do menu principal chama a verificação resumida para todas as
obras. A opção 2 do menu da obra mostra o detalhamento.

------------------------------------------------------------------------

## 14. Tratamento de bloqueios e limites de acesso

O código atual **não implementa**:

-   bypass de Cloudflare;
-   resolução ou contorno de CAPTCHA;
-   falsificação de fingerprint do navegador;
-   extração ou reutilização de cookies/tokens de sessão;
-   rotação de proxies para contornar bloqueios;
-   técnicas stealth para disfarçar automação;
-   exploração de endpoints privados além do endpoint documentado no
    próprio código.

Se ocorrer HTTP 403, 429, 503, resposta inesperada ou desafio de acesso,
a operação deve parar. A orientação é solicitar ao administrador do site
um método de acesso autorizado, uma liberação específica ou uma
exportação oficial.

Não introduza mecanismos de evasão em futuras atualizações. A
autorização do proprietário para preservação não implica que qualquer
método técnico de acesso seja permitido ou estável.

------------------------------------------------------------------------

## 15. Tratamento de erros e arquivos de falha

Erros por capítulo são exibidos no terminal e acrescentados a:

``` text
<obra>/falhas.txt
```

O programa interrompe o restante do processo quando identifica certos
status de acesso recusado ou respostas inesperadas, para evitar
continuar fazendo requisições sem sucesso.

O tratamento de exceções no menu permite retornar à interface sem
encerrar imediatamente todo o gerenciador. `KeyboardInterrupt` é tratado
separadamente.

Não silencie exceções relevantes. Mensagens de erro precisam identificar
a etapa (mapa, API, imagem, JSON, caminho, navegador) e preservar
informações úteis para diagnóstico.

------------------------------------------------------------------------

## 16. Regras de integridade: o que futuras alterações NÃO devem quebrar

1.  **Preservar arquivos existentes.** Nunca apagar ou sobrescrever
    imagens baixadas durante uma atualização comum.
2.  **Não mover pastas automaticamente.** Operações de migração devem
    solicitar confirmação e verificar conflitos.
3.  **Não sobrescrever catálogo inválido.** Fazer backup e informar o
    erro.
4.  **Manter retomada idempotente.** Executar o download novamente não
    deve duplicar páginas nem baixar novamente arquivos válidos.
5.  **Manter o cache por capítulo.** Não consultar repetidamente a API
    se houver cache válido, salvo quando o usuário solicitar
    atualização.
6.  **Manter a validação binária das imagens.** Não salvar respostas
    HTML/JSON como páginas.
7.  **Manter o `.ok` coerente.** Só marcar capítulo como completo quando
    todas as páginas esperadas estiverem presentes.
8.  **Manter o Edge visível**, salvo decisão explícita de alterar o
    navegador e testar a mudança.
9.  **Não adicionar bypass de bloqueios.** Interromper em caso de recusa
    e orientar contato com o administrador.
10. **Manter compatibilidade com obras já cadastradas.** Mudanças no
    formato do catálogo ou nos nomes das pastas exigem migração
    compatível.
11. **Separar cadastro de remoção física.** Remover uma obra do catálogo
    não deve apagar seus arquivos.
12. **Atualizar esta documentação** sempre que menus, caminhos,
    dependências, JSONs ou fluxos forem alterados.

------------------------------------------------------------------------

## 17. Pontos técnicos conhecidos para revisão futura

Estes pontos são observações do código atual, não funcionalidades
garantidas:

-   A descoberta automática de obras locais verifica apenas diretórios
    diretamente dentro de `ROOT`.
-   A importação depende da presença e da estrutura de `capitulos.json`
    e `ids.json`.
-   A extração do mapa depende da estrutura interna do HTML serializado
    pelo Next.js.
-   O cache da API é reutilizado indefinidamente enquanto o arquivo
    existir; não há política de expiração.
-   A atualização do mapa grava novamente `capitulos.json` e `ids.json`;
    considere backup/versionamento antes de mudanças.
-   A verificação considera arquivos com tamanho maior que zero e
    extensão reconhecida; não recalcula SHA-256 nem valida todas as
    imagens.
-   O campo `diretorio` é reconstruído a partir de `ROOT` e `pasta` ao
    carregar o catálogo. Não dependa de caminhos externos persistentes
    sem revisar essa regra.
-   O inicializador usa o comando `python`; em sistemas com múltiplas
    instalações, pode apontar para um interpretador diferente daquele
    usado para instalar as dependências.
-   Não há atualmente uma suíte automatizada de testes integrada ao
    projeto. Futuras versões devem incluir testes locais com dados
    simulados, sem enviar requisições reais ao site.

------------------------------------------------------------------------

## 18. Procedimento obrigatório para uma IA fazer atualizações

Ao receber este documento, `gerenciador_lycantoons.py` e
`Iniciar_Gerenciador_Lycantoons.bat`, siga este procedimento:

### Etapa A --- Inspeção

1.  Leia integralmente os três arquivos fornecidos.
2.  Trate o código Python e o `.bat` como a implementação real.
3.  Compare a implementação com esta documentação e identifique
    divergências.
4.  Não presuma que uma funcionalidade descrita aqui já está
    implementada se não estiver no código.
5.  Antes de editar, explique brevemente quais arquivos serão alterados
    e por quê.

### Etapa B --- Preservação

1.  Não remova funcionalidades existentes sem solicitação explícita.
2.  Não altere caminhos, nomes de arquivos, estrutura do catálogo ou
    formato dos mapas sem necessidade.
3.  Preserve compatibilidade com dados existentes.
4.  Não faça limpeza destrutiva de cache, imagens, manifestos ou pastas.
5.  Se uma migração for inevitável, crie backup e solicite confirmação
    para qualquer movimentação/remoção.
6.  Não adicione técnicas de evasão de Cloudflare, CAPTCHA ou controles
    de acesso.

### Etapa C --- Implementação

1.  Faça a menor alteração que resolva o pedido.
2.  Mantenha o código legível, com funções pequenas e nomes
    consistentes.
3.  Trate erros de entrada, rede, JSON, navegador e sistema de arquivos.
4.  Não esconda falhas com `except: pass` ou mensagens genéricas.
5.  Se alterar comportamento de retomada, catálogo ou arquivos, explique
    o impacto e a estratégia de compatibilidade.
6.  Atualize esta documentação e o README quando o comportamento de uso
    mudar.

### Etapa D --- Testes mínimos

Antes de entregar:

-   Validar sintaxe com
    `python -m py_compile gerenciador_lycantoons.py`.
-   Testar carregamento de catálogo vazio.
-   Testar catálogo com uma obra.
-   Testar importação de pasta local com mapas válidos.
-   Testar prevenção de cadastro duplicado.
-   Testar nomes de obras com acentos e caracteres especiais.
-   Testar caminhos com espaços.
-   Testar retomada simulada com páginas existentes e faltantes.
-   Testar verificação sem iniciar navegador.
-   Testar que erros não apagam nem sobrescrevem arquivos existentes.
-   Testar o `.bat` ou, se não houver Windows disponível, revisar sua
    sintaxe e declarar que não foi executado no Windows.

Sempre que possível, usar diretório temporário e dados fictícios. Não
executar testes destrutivos na biblioteca real do usuário e não fazer
downloads reais durante testes automatizados.

### Etapa E --- Entrega

Entregue:

1.  `gerenciador_lycantoons.py` atualizado.
2.  `Iniciar_Gerenciador_Lycantoons.bat` atualizado somente se
    necessário.
3.  Este README atualizado, mantendo as duas partes.
4.  `LEIA-ME_Gerenciador_Lycantoons.txt` atualizado se instalação/uso
    tiver mudado.
5.  Um resumo objetivo das alterações.
6.  Lista dos testes executados e seus resultados.
7.  Instruções exatas para substituir os arquivos, sem apagar a
    biblioteca ou os dados existentes.

Não declare que testou no Windows, no site real ou com a biblioteca real
se isso não ocorreu.

------------------------------------------------------------------------

## 19. Prompt reutilizável para futuras sessões de manutenção

Use o texto abaixo ao enviar os arquivos para uma IA:

> Você está mantendo o projeto LYCANTOONS Gerenciador. Leia
> integralmente `DOCUMENTACAO_TECNICA_IA_LYCANTOONS.md`,
> `gerenciador_lycantoons.py` e `Iniciar_Gerenciador_Lycantoons.bat`
> antes de propor alterações.
>
> O Python é a implementação real; a documentação é o mapa arquitetural
> e deve ser atualizada se ficar desatualizada. Preserve a estrutura da
> biblioteca, o catálogo, os mapas, os caches, as imagens, os manifestos
> e a capacidade de retomar downloads. Não mova, apague ou sobrescreva
> dados existentes. Não remova funcionalidades sem autorização
> explícita.
>
> Faça somente a alteração solicitada, com compatibilidade retroativa
> sempre que possível. Não implemente bypass de Cloudflare, CAPTCHA,
> autenticação ou controles de acesso. Se houver bloqueio, interrompa o
> acesso automatizado e recomende uma via autorizada pelo administrador
> do site.
>
> Antes de editar, identifique as funções e arquivos afetados. Depois,
> valide a sintaxe, execute testes locais não destrutivos com dados
> simulados e atualize a documentação. Na entrega, forneça os arquivos
> completos, explique o que mudou, informe exatamente quais testes foram
> executados e dê instruções de substituição. Não afirme ter testado
> algo que não foi efetivamente executado.

------------------------------------------------------------------------

## 20. Histórico de versão

  -----------------------------------------------------------------------
  Data                    Versão de referência    Observação
  ----------------------- ----------------------- -----------------------
  11/12/2026              Python v5 / BAT v3 /    Base analisada para
                          README v3               esta documentação. Menu
                                                  principal inclui opção
                                                  5 para listar obras.
                                                  Importação local
                                                  reconhece mapas
                                                  existentes na raiz.

  -----------------------------------------------------------------------

**Manutenção:** acrescente uma linha a esta tabela a cada entrega
relevante, indicando a versão real do Python e do BAT e resumindo a
alteração.

------------------------------------------------------------------------

## Fim da documentação técnica
