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

<hr>

<p align="justify">
<sub>Projeto de uso pessoal. Respeite os termos de uso das fontes, os direitos autorais e a legislação aplicável.</sub>
</p>

## Backup

Feche o Mnḗmē e rode, na pasta do projeto:

```bash
python -m mneme.tools.backup criar D:\backup-mneme
python -m mneme.tools.backup restaurar D:\backup-mneme C:\mneme-restaurado
```

A restauração exige uma pasta vazia. A cada início, os registros (sem imagens) também são copiados para `data/backups/estado`.

## Lixeira

Capítulos e obras apagados ficam 30 dias em `data/lixeira`. Com o Mnḗmē fechado:

```bash
python -m mneme.tools.lixeira listar
python -m mneme.tools.lixeira restaurar <id>
python -m mneme.tools.lixeira esvaziar
```

## Variáveis de ambiente

Sem nenhuma delas, o comportamento no Windows não muda.

| Variável | Uso |
| --- | --- |
| `MNEME_DATA_DIR` | Pasta do acervo |
| `MNEME_CONFIG_DIR` | Pasta de `config.json` e `config_fontes.json` |
| `MNEME_HOST`, `MNEME_PORT` | Endereço e porta fixos |
| `MNEME_ALLOWED_HOSTS` | Nomes extras aceitos, separados por vírgula |
| `MNEME_ALLOW_NO_AUTH=1` | Obrigatória para escutar fora de `127.0.0.1` enquanto não há login |
| `MNEME_NO_BROWSER=1` | Não abrir o navegador ao iniciar |
| `MNEME_BROWSER`, `MNEME_HEADLESS` | Navegador da automação (`msedge`, `chromium`, `chrome`) |
| `MNEME_USER_AGENT` | Identificação enviada às fontes |

## Avisos e atividades

O sino no topo mostra o que precisa de atenção. Downloads, falhas, bloqueios, capítulos novos (ao atualizar o mapa) e pouco espaço ficam em `data/mneme.db`. Com menos de 2 GB livres (`MNEME_MIN_FREE_GB`), a fila pausa.
