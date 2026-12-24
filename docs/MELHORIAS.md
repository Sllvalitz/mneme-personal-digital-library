# Mapa de melhorias do Μνήμη

Impacto e esforço: A = alto, M = médio, B = baixo.
🔍 = problema observado no código. As demais linhas são propostas de funcionalidade ou de organização.

Arquivos: **S** `web/server.py` · **E** `core/engine.py` · **Q** `core/task_queue.py` · **UI** `web/static/` · **F** `sources/` · **AD** `sources/adapters/` · **T** `tests/` · **D** documentação e raiz

## 1. Correções e robustez

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| R1 🔍 | Proteger o catálogo contra gravações simultâneas (sem trava e com `.tmp` de nome fixo) | A | B | E, S |
| R2 🔍 | Tornar o controlador de requisições seguro entre threads (busca e download podem usá-lo juntos) | A | B | E |
| R3 🔍 | Impedir tarefas repetidas na fila | M | B | Q, S |
| R4 🔍 | Acelerar a busca quando os cards vêm sem capa: guardar detalhes em cache | M | M | AD, F |
| R5 | Backup automático do catálogo, do histórico e da fila | A | B | S, E |

## 2. Downloads e fila

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| D1 | Retomar a fila sozinha quando o limite liberar (bloqueios continuam manuais) | A | M | S, Q |
| D2 | Manter N capítulos não lidos à frente por obra | A | M | S, Q, UI |
| D3 | Revezar a cota entre obras da mesma fonte | M | M | S, Q |
| D4 | Mostrar cota restante e previsão de liberação na tela | M | B | S, UI |
| D5 | Botão para rebaixar só as páginas ausentes | M | B | E, S, UI |
| D6 | Verificar obras em busca de capítulos novos, respeitando o ritmo | A | M | S, UI |

## 3. Leitor

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| L1 | Tema claro e sépia | M | M | UI |
| L2 | Atalhos de teclado e zoom | M | B | UI |
| L3 | Marcadores e anotações | M | M | UI, S |
| L4 | Fonte, largura e espaçamento por obra (conferir o que já existe) | B | B | UI |
| L5 | Estatísticas de leitura | B | M | UI, S |

## 4. Biblioteca

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| B1 | Status da obra (lendo, concluída, pausada) e favoritos | A | M | UI, S |
| B2 | Etiquetas e coleções | M | M | UI, S |
| B3 | Uso de disco por obra | M | B | S, UI |
| B4 | Exportar CBZ (imagens) e EPUB (novels) | M | M | novo módulo, S, UI |
| B5 | Importar CBZ, EPUB ou pasta local | M | A | novo módulo, S, UI |
| B6 | Exportar e restaurar a biblioteca pela interface | M | M | S, UI |

## 5. Fontes e adaptadores

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| F1 | Teste de saúde por fonte, para avisar quando o site mudar | A | M | F, AD, UI |
| F2 | Contrato único de adaptador, com testes comuns | A | M | F, AD, T |
| F3 🔍 | Dividir `illusia.py` (mais de 1.000 linhas) | M | M | AD |
| F4 | Salvar todos os comentários das novels, não só o primeiro lote | B | M | AD |

## 6. Código e testes

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| C1 🔍 | Dividir `server.py` (cerca de 1.370 linhas) em rotas, fila e leitura | A | A | S |
| C2 🔍 | Dividir `engine.py` (cerca de 1.140 linhas) em requisições, cotas, download e progresso | A | A | E |
| C3 🔍 | Dividir `app.js` (mais de 950 linhas longas) em módulos por tela | A | A | UI |
| C4 | Testes das rotas da API e da fila (teriam pego o `WAITING_STATUSES`) | A | M | T |
| C5 🔍 | Rodar testes e pyflakes a cada push (GitHub Actions) | A | B | D |
| C7 | Remover código morto e simplificar o que sobrar, cada dona na sua área | A | M | todos |
| C6 🔍 | Fixar versões em `requirements.txt` | M | B | D |

## 7. Documentação e repositório

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| P1 | `docs/COORDENACAO.md` com donas, regras e entregas das IAs | A | B | D |
| P2 🔍 | Unificar o comando de testes (README usa `unittest`, ESTRUTURA usa `pytest`) | B | B | D |
| P3 🔍 | Decidir a licença do repositório | B | B | D |

## 8. Homelab (Debian 13, CasaOS, Docker)

A conversão fica para depois. Bloqueios dos sites (403, 429, 503) nunca são liberados automaticamente.

| ID | Melhoria | Imp. | Esf. | Arquivos |
|---|---|---|---|---|
| H1 | Caminho dos dados, endereço e porta configuráveis | A | B | E, S |
| H2 | Isolar o que depende do Windows (`.bat`, Edge, abrir pasta) | A | M | E, S, F, D |
| H3 | Recuperação automática de falhas de rede e tarefas interrompidas | A | M | S, Q, E |
| H4 | Limpeza de cache desnecessário a cada X dias | M | B | S |
| H5 | Agendamento noturno, em rodadas que respeitem a cota | A | M | S, Q |
| H6 | Aviso quando algo precisar de você | A | M | S, UI |
| H7 | Senha para acesso pela rede | A | M | S, UI |
| H8 | Imagem Docker, reinício automático e verificação de saúde (só na conversão) | A | M | D, S |

## Ordem por fases

1. **Limpeza:** C1 a C7 e P1 a P3.
2. **Correções e preparação:** R1 a R5, H1 e H2.
3. **Autonomia:** D1, H3, H4, H5, H6 e D6.
4. **Funcionalidades:** D2, F1, B1 e o restante que você escolher.
5. **Conversão para o homelab:** H7 e H8.
