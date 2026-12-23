# Estrutura do projeto Μνήμη

Guia rápido para quem está começando.

## O que há em cada lugar

| Caminho | O que é |
|---|---|
| `Iniciar_Mneme.bat` | atalho que organiza os dados e abre o programa |
| `config.json`, `config_fontes.json` | ajustes gerais e por fonte |
| `requirements.txt` | bibliotecas Python necessárias |
| `mneme/core/` | base compartilhada: download, limites, catálogo, pastas de dados e fila |
| `mneme/sources/` | tudo sobre os sites (fontes): registro, busca, diagnóstico |
| `mneme/sources/builtin/` | adaptadores nativos (LycanToons e Illusia) |
| `mneme/sources/adapters/` | plugins que você adiciona |
| `mneme/web/` | servidor local (`server.py`) e interface (`static/`: `index.html`, `css/`, `js/`; ver `docs/DESIGN_SYSTEM.md`) |
| `mneme/tools/` | utilitários, como o `organize_data.py` |
| `tests/` | testes automáticos |
| `data/` | sua biblioteca (fora do Git) |

## Como iniciar

No Windows, dê dois cliques em `Iniciar_Mneme.bat`. Pelo terminal, na pasta do projeto:

```
pip install -r requirements.txt
python -m mneme.tools.organize_data
python -m mneme.web.server
```

O uso do navegador automático depende do Microsoft Edge instalado.

## Como rodar os testes

```
pip install pytest
python -m pytest tests -q
```

## Onde ficam os dados

Tudo fica em `data/`: `catalogo.json` (obras), `obras/` (capítulos), `covers/` (capas),
`logs/`, `cache/` e `backups/`, além da fila, do histórico de leitura e dos metadados.
O Git ignora essa pasta. Faça backup dela por conta própria.

## Adaptadores

Um adaptador ensina o Mneme a lidar com um site. Ele entrega um `SourceAdapter`
(definido em `mneme/sources/registry.py`).

- **Nativos** (`builtin/`): vêm com o projeto, exportam `create_adapter(core)` e são
  registrados em `mneme/sources/__init__.py`.
- **Plugins** (`adapters/`): carregados sozinhos ao iniciar. Exportam
  `create_adapter(context)`; `context["core"]` é o núcleo e `context["illusia"]` o
  módulo do Illusia. Arquivos começando com `_` são ignorados.

Um plugin é código que roda com as suas permissões: instale só o que você revisou.

## Como adicionar um site novo

1. Gere o relatório do site:

   ```
   python -m mneme.sources.diagnostics https://endereco-do-site
   ```

2. Com o relatório, crie `mneme/sources/adapters/<id>.py` com a função
   `create_adapter(context)`. Use os arquivos de `builtin/` como exemplo.
3. Rode os testes e reinicie o programa. Erros de carregamento aparecem em
   `plugin_report`, na resposta de `/api/fontes`.
4. Na interface, cadastre a fonte com o **mesmo ID** do adaptador e vincule os dois.
5. Teste a busca, o mapa da obra e o download de um capítulo.

Respeite os termos de uso e os bloqueios do site. Não contorne CAPTCHA, paywall ou login.
