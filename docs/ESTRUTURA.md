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
| `mneme/sources/adapters/` | todas as fontes, um arquivo por site |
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

Todos os adaptadores ficam em `mneme/sources/adapters/`, fazem parte do projeto e são carregados
do mesmo jeito ao iniciar: cada arquivo exporta `create_adapter(context)`, com o núcleo em
`context["core"]`. Arquivos começando com `_` são ignorados. A fonte é cadastrada sozinha.

Um plugin é código que roda com as suas permissões: instale só o que você revisou.

## Como adicionar um site novo

1. Em **Fontes**, cole o endereço de uma obra do site e clique em **Gerar relatório para IA**.
2. Envie o relatório a uma IA. Ela cria `mneme/sources/adapters/<id>.py`.
3. Salve o arquivo, rode os testes e reinicie o programa. Erros de carregamento aparecem em Fontes.
4. Teste a busca, o mapa da obra e o download de um capítulo.
5. Faça o commit do arquivo para que ele venha junto em quem baixar o projeto.

Respeite os termos de uso e os bloqueios do site. Não contorne CAPTCHA, paywall ou login.
