# Robô de Contas a Pagar – ContaFacil BPO

Prova Final de RPA – UNIFAAT – 2º semestre/2026
Autora: Joyce Nascimento de Carvalho – RA 6326057

Robô em Python que automatiza o Contas a Pagar da ContaFacil BPO: valida os lotes de pagamento, digita os pagamentos aprovados num ERP desktop legado, raspa um catálogo de preços, lê faturas em PDF e gera um relatório Excel, lança as faturas na API do ERP, aprova faturas num portal web e envia um resumo por e-mail ao gestor.

O desenho do processo (viabilidade, AS-IS/TO-BE, regras, riscos) está em [`docs/PDD.md`](docs/PDD.md).


## Arquitetura

O `main.py` lê a configuração, configura os logs e chama uma função de cada módulo. Cada etapa tem o seu módulo em `modules/`.

```mermaid
flowchart LR
    ENV[".env / variáveis de ambiente"] --> CFG["config/settings.py"]
    CFG --> MAIN["main.py<br/>menu + comandos"]

    MAIN --> LOTE["lote.py"]
    MAIN --> DESK["desktop.py"]
    MAIN --> CAT["catalogo.py"]
    MAIN --> FAT["faturas.py"]
    MAIN --> ERP["erp.py"]
    MAIN --> POR["portal.py"]
    MAIN --> MAIL["envio_email.py"]

    FAT --> COT["cotacao.py<br/>(asyncio)"]
    ERP --> EST["estado.py<br/>estado.json"]
    POR --> EST
    DESK --> EST
    MAIN --> LOG["log.py<br/>robo.log rotativo"]
```

### Fluxo do comando `tudo`

```mermaid
flowchart LR
    A["lote<br/>CSV → lote_resultado.csv"] --> B["catalogo<br/>HTML → catalogo.csv"]
    B --> C["faturas<br/>PDF → relatorio_faturas.xlsx"]
    C --> D["erp<br/>xlsx → API → lancamentos_erp.csv"]
    D --> E["portal<br/>Selenium → portal_*.csv"]
    E --> F["email<br/>resumo + anexo"]
    A -.-> G["desktop<br/>(comando separado)<br/>PyAutoGUI → ERP legado"]
```

### Módulos

| Arquivo | Responsabilidade | Aulas |
|---|---|---|
| `main.py` | Menu interativo (`while True`), comandos por argumento, `tudo`, `--limpar-estado`, códigos de saída | 03 |
| `config/settings.py` | Lê o `.env`, converte cada variável para o tipo certo, mascara segredos | 01 |
| `modules/log.py` | `RotatingFileHandler` (1 MB × 3) + console; máscara de e-mail (LGPD) | 04, 13 |
| `modules/lote.py` | Normalização (valor, CNPJ, data), dígito verificador do CNPJ, regras de status com `break`/`continue` | 02, 04 |
| `modules/desktop.py` | Digitação no ERP legado com PyAutoGUI, evidências em PNG | 06, 07 |
| `modules/catalogo.py` | requests + BeautifulSoup, `robots.txt`, `Crawl-delay`, paginação | 10 |
| `modules/faturas.py` | pdfplumber + Regex nos 3 leiautes, cruzamento com o cadastro, relatório de 4 abas | 11 |
| `modules/cotacao.py` | API de cotação com timeout; USD e EUR em paralelo com `asyncio.gather` | 12, 13 |
| `modules/erp.py` | `queue.Queue` + 2 workers, retry com `tenacity`, códigos HTTP | 12, 13 |
| `modules/portal.py` | Selenium: login, paginação, `Select`, iframe, `confirm`, nova aba | 08, 09 |
| `modules/envio_email.py` | `EmailMessage` + `smtplib`, anexo `.xlsx` | 12 |
| `modules/estado.py` | `estado.json` com lock e gravação atômica (idempotência e retomada) | 05, 13 |
| `tests/test_lote.py` | 56 testes pytest das regras do lote | 04 |

---

## Instalação

Requisitos: Python 3.10 ou mais novo, Windows (o comando `desktop` usa a localização de janelas do Windows) e Chrome ou Edge instalado.

```powershell
cd robo
python -m venv .venv
.venv\Scripts\Activate.ps1         
pip install -r requirements.txt
```

O driver do navegador não precisa ser instalado à parte: o Selenium Manager baixa a versão certa na primeira execução.

## Configuração (`.env`)

Copie o modelo e preencha os valores:

```powershell
Copy-Item .env.example .env
```

| Variável | Tipo | Padrão | Uso |
|---|---|---|---|
| `BOT_NAME` | str | `ContaFacilBot` | Nome do robô (vai no User-Agent) |
| `MAX_RETRIES` | int | `3` | Tentativas máximas na API do ERP |
| `TIMEOUT_SEGUNDOS` | float | `10.0` | Timeout das requisições |
| `MODO_PRODUCAO` | bool | `false` | Indica o ambiente |
| `RA` | str | — | Vai na observação do portal e no User-Agent |
| `LIMITE_ALCADA` | float | `10000.00` | Alçada do lote, das anomalias e do portal |
| `LIMITE_MARKETING` | float | `5000.00` | Limite de Marketing no lote |
| `PORTAL_URL`, `PORTAL_USUARIO`, `PORTAL_SENHA` | str | — | Portal de Fornecedores |
| `NAVEGADOR` | str | `chrome` | `chrome` ou `edge` |
| `HEADLESS` | bool | `false` | Abre o navegador sem janela |
| `CATALOGO_URL`, `API_BASE_URL` | str | `http://localhost:8000/...` | Catálogo e APIs |
| `ERP_TOKEN` | str | — | Token Bearer da API do ERP |
| `SMTP_HOST`, `SMTP_PORTA`, `SMTP_USAR_TLS` | str/int/bool | `localhost`, `1025`, `false` | Servidor de e-mail |
| `SMTP_USUARIO`, `SMTP_SENHA` | str | — | Login no SMTP |
| `EMAIL_REMETENTE`, `EMAIL_DESTINATARIO` | str | — | Remetente e destinatário do resumo |
| `DADOS_DIR`, `SAIDA_DIR`, `ESTADO_DIR` | Path | `../dados`, `saida`, `estado` | Pastas (caminho relativo a `robo/`) |

> **No Windows, use `127.0.0.1` no lugar de `localhost`** nas URLs e no `SMTP_HOST`. Veja o motivo em "Decisões e limitações".

O `.env` está no `.gitignore` e nunca deve ser versionado. Para conferir o que foi carregado:

```powershell
python main.py config
```

## Execução

Antes, suba os sistemas-alvo em outro terminal, na raiz do repositório:

```powershell
python sistema/servidor.py --reset
```

Depois, dentro de `robo/`:

```powershell
python main.py                       # menu interativo
python main.py config                # configuração com tipos e segredos mascarados
python main.py lote                  # lotes de pagamento
python main.py catalogo              # catálogo de preços
python main.py faturas               # PDFs → relatorio_faturas.xlsx
python main.py erp                   # lançamentos na API do ERP
python main.py portal                # pendências e aprovações no portal
python main.py email                 # resumo por e-mail
python main.py tudo                  # lote, catalogo, faturas, erp, portal, email
python main.py tudo --limpar-estado  # apaga o estado.json antes de executar
```

**Comando `desktop`**: precisa do ERP aberto num terceiro terminal (`python sistema/erp_desktop.py`). Depois de rodar `python main.py desktop`, não use o mouse nem o teclado até terminar. Para interromper, leve o mouse ao canto superior esquerdo da tela (FAILSAFE).

**Códigos de saída:** `0` = sucesso, `1` = falha (alguma etapa ou item falhou), `130` = interrompido com Ctrl+C. A falha de um item (uma linha, uma fatura) é registrada no log e o robô segue para o próximo. O robô não termina com traceback: os detalhes técnicos dos erros ficam só no `saida/logs/robo.log`.

**Testes** (não dependem do servidor nem da rede):

```powershell
python -m pytest -v
```

## Saídas

Tudo fica em `robo/saida/`:

| Arquivo | Comando |
|---|---|
| `lote_resultado.csv` | `lote` |
| `evidencias/*.png` | `desktop` |
| `catalogo.csv` | `catalogo` |
| `relatorio_faturas.xlsx` (abas `faturas`, `pendencias`, `resumo_fornecedor`, `anomalias`) | `faturas` |
| `lancamentos_erp.csv` | `erp` |
| `portal_pendencias.csv`, `portal_aprovacoes.csv` | `portal` |
| `logs/robo.log` | todos (fora do Git) |

---

## Decisões e limitações

### Decisões técnicas

**1. Estado em `estado.json` com lock e gravação atômica**
Os dois workers do `erp` gravam no mesmo arquivo ao mesmo tempo, e o enunciado pede gravação a cada item. Por isso o módulo `estado.py` usa um `threading.Lock` e grava num arquivo `.tmp` que depois substitui o original com `os.replace`. Assim, um Ctrl+C no meio da gravação não deixa o JSON pela metade.
*Descartei:* gravar o estado só no fim da execução (perderia tudo numa interrupção) e usar SQLite (resolveria a concorrência, mas é mais uma tecnologia para um arquivo pequeno, que não faz parte das aulas).

**2. No portal, o estado é gravado antes de abrir o comprovante**
Depois de aceitar o `confirm`, a aprovação já existe no servidor. Se o robô parasse ao abrir o comprovante, numa nova execução ele aprovaria de novo. Por isso, assim que aparece o link "Abrir comprovante", o robô lê o protocolo do próprio link (`?protocolo=PRT-...`) e grava no estado. Só depois abre a nova aba e confere o protocolo na página.
*Descartei:* gravar só depois de ler o comprovante, que deixava uma janela de tempo em que uma interrupção causava aprovação duplicada.

**3. No ERP desktop, o formulário é "preparado" pelo próprio erro de validação**
O PyAutoGUI não sabe em que campo está o foco. Em vez de clicar em coordenadas fixas, o robô limpa os 5 itens do TAB, aperta ENTER com tudo vazio e o ERP mostra o erro de ID, colocando o foco no campo ID. O robô fecha o erro com ENTER e começa a digitar sempre do mesmo ponto. A mesma técnica é usada depois de qualquer erro.
*Descartei:* clicar em coordenadas calculadas a partir da janela (quebra se a janela mudar de tamanho ou de DPI) e `locateOnScreen` com imagens dos campos (depende do tema e da escala do Windows).

**4. Cotações em paralelo com `asyncio.to_thread` + `requests`**
O enunciado aceita `aiohttp`, `httpx` ou `asyncio.to_thread`. Escolhi o `to_thread` porque o robô já usa `requests` no catálogo e no ERP, então a chamada da cotação é a mesma função síncrona, testável e com timeout, só que executada em paralelo com `asyncio.gather`. As duas cotações levam cerca de 1 s no total (registrado no log).
*Descartei:* `aiohttp`, que acrescentaria mais uma dependência e um segundo jeito de fazer requisições no mesmo projeto.

**5. Regex por rótulos, não um parser por leiaute**
As faturas têm 3 leiautes (nacional, bilíngue e estrangeiro). Em vez de detectar o leiaute e ter um código para cada um, cada campo tem uma Regex que aceita os rótulos dos três (`Emissao`/`Issue date`/`Date`, `CNPJ`/`Supplier ID`/`Tax ID`, `VALOR TOTAL`/`Total`). Para o valor, o separador que aparece por último é o decimal, o que resolve `1.500,00`, `2380.75` e `USD 1,200.00` com a mesma função.
*Descartei:* um `if` por leiaute, que exigiria mudar o código a cada leiaute novo, mesmo quando os rótulos são os mesmos.

### Limitações conhecidas

**1. `localhost` no Windows deixa cada requisição ~2 s mais lenta**
Os sistemas-alvo escutam só em `127.0.0.1` (IPv4). No Windows, `localhost` é resolvido primeiro para o IPv6 (`::1`), a conexão falha e só depois cai no IPv4. Como o servidor fecha a conexão a cada requisição, o atraso se repete sempre: as cotações em paralelo levavam ~3,1 s em vez de ~1 s. No meu `.env` usei `127.0.0.1`, mas quem usar `localhost` vai ter o atraso.
*Como corrigir:* converter `localhost` para `127.0.0.1` na própria configuração, ou usar uma sessão HTTP com conexão persistente.

**2. O desktop considera sucesso quando a janela de erro não aparece**
O robô não consegue ler o texto da barra de status ("Registro N salvo"). Ele confirma o lançamento pela ausência da janela "ERP Legado - Erro" em até 1 s. Se o ERP demorar mais que isso para mostrar o erro, o pagamento seria contado como lançado. Além disso, a localização da janela pelo título só funciona no Windows, e a digitação depende do layout do teclado (caracteres como `/` e `,` são enviados como teclas).
*Como corrigir:* ler a barra de status com `pywinauto` (UI Automation) ou OCR, e conferir o número do registro.

**3. Divergência entre o estado e os sistemas**
O robô confia no `estado.json`. Se o ERP perder um registro que o estado diz estar lançado, o robô não reenvia (falso `JA_LANCADO`). A API do ERP não tem consulta (`GET`) para conferir. O procedimento seguro está no PDD (seção 5.5).
*Como corrigir:* com uma rota de consulta no ERP, o robô poderia reconciliar o estado com o sistema antes de pular cada fatura.

**4. O e-mail lê os números dos arquivos de saída**
O resumo é montado a partir dos arquivos de `robo/saida/`. Se uma etapa falhar no meio do `tudo` sem regravar o arquivo dela, o e-mail mostra os números da execução anterior daquela etapa.
*Como corrigir:* o `tudo` passaria os resultados de cada etapa direto para o `email`, junto com um identificador da execução, e o corpo marcaria as etapas que falharam.

**5. Status `FALHA` no portal**
O enunciado prevê só `APROVADA` e `AGUARDANDO_HUMANO` no `portal_aprovacoes.csv`. Quando acontece um erro técnico (timeout, página fora do ar), registrei `FALHA`, porque marcar como aprovada seria falso e como "aguardando humano" esconderia que foi um problema técnico, e não uma regra de negócio. Uma recusa do próprio portal (ex.: valor acima da trava do servidor) sai como `AGUARDANDO_HUMANO`.

---

## Uso de IA

Partes deste projeto foram geradas com auxílio de IA. O registro completo está em [`docs/USO_DE_IA.md`](docs/USO_DE_IA.md).