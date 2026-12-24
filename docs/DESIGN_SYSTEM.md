# Design System do Μνήμη

Referência: Apple Human Interface Guidelines, adaptadas a uma aplicação web local
para computador e celular. Somente modo escuro na interface; superfícies sólidas,
sem Liquid Glass. O único blur é o do fundo derivado da capa na página da obra.

## Arquivos (`mneme/web/static/`)

| Arquivo | Conteúdo |
|---|---|
| `css/tokens.css` | cores, tipografia, espaçamento, raios, elevação, blur, movimento e dimensões |
| `css/base.css` | reset, tipografia base, foco visível e movimento reduzido |
| `css/components.css` | botões, campos, controle segmentado, badges, cards, progresso, menus, diálogos, toast, tooltip, estados vazios e carregamento |
| `css/layout.css` | sidebar, barra superior, cabeçalho de página e barra de abas |
| `css/pages.css` | telas |
| `css/readers.css` | leitores e temas de leitura |
| `js/core.js`, `js/router.js`, `js/shell.js` | base, rotas e estado |
| `js/library.js`, `js/detail.js`, `js/downloads.js`, `js/integrity.js`, `js/explore.js`, `js/sources.js`, `js/settings.js` | uma tela por arquivo |
| `js/reader*.js`, `js/comments.js`, `js/metadata.js` | leitor, comentários e metadados |
| `js/actions.js`, `js/bindings.js` | diálogos, ações e botões gerais |
| `js/app.js` | resultados das fontes e inicialização; carregado por último |

Para mudar a identidade visual, comece por `tokens.css`.

## Regras

- Destaque "latão" (`--c-accent`) só em ação principal, item ativo, foco e progresso de leitura.
- Verde, amarelo e vermelho indicam estado e sempre vêm com texto ou ícone.
- Ação destrutiva sempre passa por confirmação (`askConfirm`). "Remover do catálogo" (amarelo)
  mantém arquivos; "Apagar obra" (vermelho) exclui tudo.
- Alvos de toque de 44 px em ponteiro grosso.
- Ícones: sprite SVG em `index.html`; no JS use `ic("nome")`.

## Componentes

Botões (`button`, `.primary`, `.quiet`, `.danger`, `.destructive`, `.iconbtn`, `.btn-lg`),
`.search`, `.segmented`, `.badge`/`.pill`/`.tag`, `.card`, `.stat`, `.meter`/`.seg`,
`.popmenu`, `.modal`, `.toast`, `[data-tip]`, `emptyState()` e `.skeleton`.

## Navegação

Acima de 900 px: sidebar. Até 900 px: barra de abas; "Mais" abre o menu completo em folha.

## Leitores

Mesmo contêiner (`#leitor`) e mesmos componentes, com `data-kind`:

- `novel`: tamanho, tema, fonte, largura, altura da linha, parágrafos e alinhamento.
- `manga`: leitura contínua entre capítulos, marcação automática de lido, largura (padrão estreita) e espaço entre páginas (padrão nenhum).

As preferências ficam no navegador (`localStorage`, chave `mneme-reader-prefs`).
