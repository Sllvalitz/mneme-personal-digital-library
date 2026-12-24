# Coordenação das IAs

Os IDs citados estão em `docs/MELHORIAS.md`.

## Donas dos arquivos

| IA | Setor | Arquivos |
|---|---|---|
| Principal | Servidor, fila e automação | `mneme/web/server.py` e os módulos que saírem dele, `mneme/core/task_queue.py`, `tests/test_task_queue.py`, testes novos da API |
| Avliss | Núcleo de download e fontes | `mneme/core/` (menos `task_queue.py`), `mneme/sources/`, os demais testes em `tests/` |
| Acadêmico | Interface, documentação e infraestrutura | `mneme/web/static/`, `mneme/tools/`, `docs/`, `.github/`, arquivos da raiz |

Arquivo novo pertence a quem o criou.

## Tarefas por fase

| Fase | Principal | Avliss | Acadêmico |
|---|---|---|---|
| 1. Limpeza | C1, C4, C7 | C2, C7 | C5, C6, P2, depois C3 e C7 |
| 2. Correções | R3, R5, H1 (servidor), H2 (abrir pasta) | R1, R2, R4, H1 (núcleo), H2 (navegador) | H2 (`.bat` e documentação) |
| 3. Autonomia | D1, H3, H4, H5 | F1, F2 | H6 (tela), D4 (tela) |
| 4. Funcionalidades | D2, D3, D6 | D5 (núcleo), F3, F4 | L1, L2, B1 (tela) |

P3 (licença) é decisão do Anderson. A fase 5 (H7, H8) será distribuída na conversão.

## Regras

1. Cada IA trabalha na própria branch: `principal/...`, `avliss/...` ou `academico/...`. Nunca direto na `main`.
2. Uma tarefa por branch, criada a partir da `main` atualizada.
3. Commits em português, no presente: `(tipo): o que foi feito`.
4. Antes de entregar: `python -m unittest discover -s tests` sem falhas e `pyflakes mneme` sem nomes indefinidos.
5. Na divisão de arquivos (C1, C2, C3) o comportamento não muda. Nomes usados por outros módulos ou testes continuam acessíveis no arquivo original. Não enfraquecer testes.
6. Testes não acessam os sites. Não aumentar ritmo ou cotas, não contornar bloqueios, CAPTCHA, login ou paywall.
7. Fase nova só começa quando a anterior estiver toda na `main`.

## Quando precisar do arquivo de outra IA

1. Prefira pedir: descreva a mudança necessária para o Anderson repassar à dona.
2. Se não der para esperar, faça a menor alteração possível e crie `docs/avisos/AAAA-MM-DD-de-para-assunto.md` com arquivos, o que mudou, por que e o que a dona precisa conferir.
3. Ao entregar, escreva um prompt pronto para o Anderson enviar à dona.
4. Mudar o que uma função, rota ou formato de arquivo entrega também exige aviso, mesmo sem tocar no arquivo da outra.

## Entrega

Informe a branch, os commits, os testes rodados e os avisos criados. O merge na `main` é feito um de cada vez, pelo Anderson; depois dele, as outras atualizam suas branches.
