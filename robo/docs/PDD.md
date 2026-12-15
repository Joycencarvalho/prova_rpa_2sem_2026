# PDD – Robô de Contas a Pagar da ContaFacil BPO

**Process Design Document**
Autora: Joyce Nascimento de Carvalho – RA 6326057
Disciplina: Automação Robótica de Processos (RPA) – UNIFAAT – 2º semestre/2026


## 0. Visão geral do processo

A ContaFacil BPO cuida do Contas a Pagar de outras empresas. Hoje o time faz tudo à mão:

- digita os pagamentos dos lotes num ERP antigo (desktop, sem API);
- aprova as faturas dos fornecedores, uma a uma, num portal web;
- abre cada fatura em PDF e copia os dados para uma planilha;
- lança essas faturas no ERP;
- consulta preços de referência num catálogo;
- no fim, monta um e-mail para o gestor com o resumo.

O objetivo do robô é fazer essas tarefas repetitivas e devolver para as pessoas só o que precisa de julgamento: valores acima da alçada, cadastros com problema, PDFs que não puderam ser lidos e anomalias.


## 1. Matriz de viabilidade

Notas: **A** = alto/favorável, **M** = médio, **B** = baixo/desfavorável.

| Etapa | Regras claras | Dados estruturados | Volume | Repetição | Estabilidade do sistema | Decisão |
|---|:---:|:---:|:---:|:---:|:---:|---|
| Validar os lotes de pagamento (CSV) | A | M (CSV com dados sujos) | A | A | A (arquivo) | **Automatizar** |
| Digitar os pagamentos aprovados no ERP desktop | A | A | A | A | M (tela legada, sem API) | **Automatizar com ressalvas** |
| Raspar o catálogo de preços | A | M (HTML) | M | A | M (site pode mudar) | **Automatizar** |
| Ler as faturas em PDF e gerar o relatório | M (3 leiautes) | B/M (PDF) | A | A | A (arquivo) | **Automatizar com fila de exceções** |
| Converter moeda estrangeira | A | A (API JSON) | B | A | A | **Automatizar** |
| Lançar as faturas na API do ERP | A | A | A | A | M (API instável, 503) | **Automatizar com retry** |
| Aprovar faturas no portal até a alçada | A | A | A | A | M (portal web lento) | **Automatizar** |
| Aprovar faturas acima da alçada | B (exige análise) | A | B | M | — | **Não automatizar** |
| Analisar AUDITORIA, pendências e anomalias | B | — | B | B | — | **Não automatizar** |
| Enviar o resumo ao gestor | A | A | B (1 por execução) | A | A | **Automatizar** |

**Justificativas:**

- **Lotes:** a regra é objetiva (valor, CNPJ com dígito verificador, alçada, categoria) e o volume é alto. Os dados chegam sujos (`R$ 12.500,00`, `450,9`, datas em dois formatos), mas sempre nos mesmos padrões, então dá para normalizar com código.
- **ERP desktop:** é o caso clássico de RPA, porque o sistema é antigo e não tem API nem importação. A ressalva é que automação por tela é mais frágil (foco do teclado, resolução, layout do teclado). Por isso essa etapa ficou fora do comando `tudo`: ela precisa da janela aberta e de alguém sem usar o computador naquele momento.
- **Faturas em PDF:** não são dados estruturados, mas os campos aparecem com rótulos fixos nos três leiautes. Com Regex é possível extrair tudo. O que foge do padrão vai para a aba `pendencias` em vez de travar o robô.
- **API do ERP:** é estável no formato, mas responde 503 de vez em quando. Isso não impede a automação, só exige retry com backoff.
- **Portal acima da alçada e itens em AUDITORIA:** são decisões de negócio que dependem de análise. Automatizar seria tirar um controle importante do processo.

---

## 2. AS-IS e TO-BE

### 2.1 AS-IS (como o analista faz hoje)

1. Abre os três arquivos de lote (`lote_01.csv`, `lote_02.csv`, `lote_03.csv`).
2. Para cada linha, confere o valor, o CNPJ e o vencimento. Se algo estiver errado, separa a linha.
3. Procura o fornecedor na planilha `fornecedores.xlsx` para saber a categoria.
4. Decide se o pagamento vai para auditoria (valor alto ou Marketing acima do limite).
5. Digita os pagamentos aprovados no ERP desktop, campo por campo.
6. Abre o portal de fornecedores, faz login e percorre as páginas de pendências.
7. Para cada fatura dentro da alçada: escolhe o centro de custo, escreve a observação, aprova, abre o comprovante e anota o protocolo.
8. Abre cada PDF de fatura e copia número, documento, datas, valor e e-mail para uma planilha.
9. Consulta a cotação do dólar e do euro e converte as faturas estrangeiras.
10. Lança cada fatura no ERP. Quando o sistema cai, tenta de novo mais tarde.
11. Consulta o catálogo de preços de referência.
12. Monta um e-mail com o resumo e anexa a planilha.

Problemas: muito tempo de digitação, risco de erro de cópia, retrabalho quando o ERP cai, e nenhum registro padronizado do que foi feito.

### 2.2 TO-BE (como o robô faz)

| # | Comando | O que o robô faz |
|---|---|---|
| 1 | `lote` | Lê os CSVs, normaliza valor, CNPJ e data, valida os dígitos do CNPJ, aplica as regras na ordem e grava `lote_resultado.csv`. |
| 2 | `desktop` | Ativa a janela do ERP pelo título, digita os pagamentos `APROVADO` com TAB e ENTER (PyAutoGUI) e salva duas capturas de tela como evidência. |
| 3 | `catalogo` | Lê o `robots.txt`, respeita o `Crawl-delay`, percorre as páginas pelo link "Próxima" e grava `catalogo.csv`. |
| 4 | `faturas` | Lê os PDFs, extrai os campos com Regex, cruza com o cadastro, busca as cotações em paralelo, separa pendências e anomalias e grava `relatorio_faturas.xlsx`. |
| 5 | `erp` | Coloca as faturas numa fila, 2 workers enviam para a API, repete só em 503 ou erro de conexão e grava `lancamentos_erp.csv`. |
| 6 | `portal` | Faz login com Selenium, extrai as pendências de todas as páginas, aprova as que estão dentro da alçada e grava os dois CSVs do portal. |
| 7 | `email` | Lê os resultados de `robo/saida/` e envia o resumo ao gestor com o relatório em anexo. |

O comando `tudo` executa 1, 3, 4, 5, 6 e 7, nessa ordem. O `desktop` é executado separadamente.

---

## 3. Regras de negócio e exceções

### 3.1 O que o robô decide sozinho

**Lotes de pagamento** (aplicadas linha a linha, nesta ordem):

| Ordem | Condição | Status | O que acontece |
|:---:|---|---|---|
| 1 | Valor vazio, não numérico ou `<= 0` | `ERRO_CRITICO` | Interrompe **o lote** (`break`). As linhas seguintes do mesmo lote ficam `NAO_PROCESSADO`. O próximo lote segue normal. |
| 2 | CNPJ sem 14 dígitos ou com dígito verificador errado | `REJEITADO_CADASTRO` | Segue para a próxima linha (`continue`). |
| 3 | Valor `> LIMITE_ALCADA` | `AUDITORIA` | Vai para análise humana. |
| 4 | Fornecedor de Marketing e valor `> LIMITE_MARKETING` | `AUDITORIA` | Vai para análise humana. |
| 5 | Demais casos | `APROVADO` | Será lançado no ERP desktop. |

Observações: a comparação é `>`, então um valor igual ao limite é aprovado (ex.: `PG-0106`, 10000,00, só foi para auditoria por ser de Marketing). Um CNPJ válido que não está no cadastro não passa pela regra de Marketing.

**Faturas:** `valor_brl = round(valor_original × cotação, 2)`, usando o `bid` da API para USD e EUR. BRL usa cotação 1.

**ERP (API):** `201` = `LANCADO`; `409` = `JA_LANCADO` (conta como sucesso); `401` e `400` = `FALHA` sem nova tentativa; `503` = tenta de novo, até `MAX_RETRIES` vezes, com espera exponencial.

**Portal:** fatura com `valor <= LIMITE_ALCADA` é aprovada no centro de custo da categoria (Tecnologia CC-100, Limpeza CC-200, Logística CC-300, Escritório CC-400, Marketing CC-500), com a observação `Aprovado pelo robo - RA <RA>`.

### 3.2 O que o robô devolve para um humano

| Situação | Onde aparece | Quem trata |
|---|---|---|
| Pagamento acima da alçada ou Marketing acima do limite | `lote_resultado.csv` → `AUDITORIA` | Analista / aprovador financeiro |
| CNPJ inválido | `lote_resultado.csv` → `REJEITADO_CADASTRO` | Time de cadastro de fornecedores |
| Valor inválido que interrompeu o lote | `ERRO_CRITICO` + `NAO_PROCESSADO` | Quem enviou o lote (corrigir e reenviar) |
| Fatura do portal acima da alçada | `portal_aprovacoes.csv` → `AGUARDANDO_HUMANO` | Aprovador com alçada maior |
| PDF que não abre | aba `pendencias` → `ARQUIVO_ILEGIVEL` | Analista (pedir nova via ao fornecedor) |
| Campo obrigatório ausente no PDF | aba `pendencias` → `CAMPO_AUSENTE:<campo>` | Analista |
| Fornecedor fora do cadastro | aba `pendencias` → `FORNECEDOR_NAO_CADASTRADO` | Time de cadastro |
| Número de fatura repetido, vencimento antes da emissão, valor em BRL acima da alçada | aba `anomalias` (a fatura continua no relatório) | Analista revisa antes do pagamento |
| Fatura que falhou no ERP após todas as tentativas | `lancamentos_erp.csv` → `FALHA` | Rodar de novo; se persistir, suporte do ERP |

Com os dados fornecidos, isso aparece, por exemplo, em: `fatura_digitalizada_corrompida.pdf` (ilegível), `nf-2026-0113.pdf` (fornecedor Omega não cadastrado), `nf-2026-0114.pdf` (sem valor total) e `nf-2026-0103.pdf` (R$ 18.450,00, acima da alçada).

---

## 4. Sistemas, credenciais e entradas/saídas

Todas as credenciais vêm do arquivo `.env` (não versionado) ou de variáveis de ambiente. Nada fica escrito no código. O comando `python main.py config` mostra senhas e tokens como `****`.

| Etapa | Sistema | Acesso / credencial | Entrada | Saída |
|---|---|---|---|---|
| `lote` | Arquivos locais | — | `dados/lotes/lote_*.csv`, `dados/fornecedores.xlsx` | `saida/lote_resultado.csv` |
| `desktop` | ERP Legado (Tkinter) | Sem login; janela "ERP Legado - Contas a Pagar" | `saida/lote_resultado.csv` (só `APROVADO`) | Registros digitados no ERP, `saida/evidencias/*.png` |
| `catalogo` | Catálogo web | Sem login; `User-Agent` com o RA (`BOT_NAME`, `RA`) | `CATALOGO_URL`, `robots.txt` | `saida/catalogo.csv` |
| `faturas` | Arquivos PDF + API de cotação | API pública, sem login (`API_BASE_URL`) | `dados/faturas/*.pdf`, `dados/fornecedores.xlsx` | `saida/relatorio_faturas.xlsx` |
| `erp` | API REST do ERP | `Authorization: Bearer` com `ERP_TOKEN` | Aba `faturas` do relatório | `saida/lancamentos_erp.csv` |
| `portal` | Portal de Fornecedores | `PORTAL_USUARIO` e `PORTAL_SENHA` | `PORTAL_URL`, `LIMITE_ALCADA`, `RA` | `saida/portal_pendencias.csv`, `saida/portal_aprovacoes.csv` |
| `email` | Servidor SMTP | `SMTP_HOST`, `SMTP_PORTA`, `SMTP_USAR_TLS`, `SMTP_USUARIO`, `SMTP_SENHA` | Arquivos de `saida/` | E-mail de `EMAIL_REMETENTE` para `EMAIL_DESTINATARIO` com o `.xlsx` anexo |

Arquivos de controle: `robo/estado/estado.json` (progresso para retomada) e `robo/saida/logs/robo.log` (log rotativo, 1 MB × 3 backups). Os dois ficam fora do Git.

---

## 5. Controles e riscos

### 5.1 Limite de alçada

- O valor fica na configuração (`LIMITE_ALCADA`, padrão 10000,00; `LIMITE_MARKETING`, padrão 5000,00) e é usado pelo lote, pelo relatório de faturas (anomalia) e pelo portal. Não existe valor fixo no código.
- **Quem define:** a alçada é uma decisão da área financeira do cliente (gestor de Contas a Pagar ou diretoria financeira), e não do desenvolvedor do robô. A mudança deveria passar por uma solicitação formal e ser feita por quem administra o ambiente de produção, com registro de quem alterou e quando.
- **Risco:** quem tem acesso ao `.env` pode aumentar o limite e fazer o robô aprovar valores maiores. **Recomendação:** guardar a configuração de produção num cofre de segredos com controle de acesso e trilha de auditoria, separado do acesso ao código.
- Ponto positivo: o próprio portal tem uma trava no servidor (recusa aprovações acima de 10.000). Mesmo que o limite do robô seja aumentado por engano, o portal não aceita. Nesse caso o robô registra `AGUARDANDO_HUMANO`.

### 5.2 Segregação de funções

**O robô que lança também aprova?** Sim. Hoje a mesma automação lança faturas no ERP (comando `erp`) e aprova faturas no portal (comando `portal`), usando credenciais da mesma conta técnica (`robo.contas`).

**Risco:** isso quebra a segregação de funções, um controle básico de Contas a Pagar. Se a conta do robô for comprometida, ou se houver um erro na regra, a mesma identidade consegue registrar e aprovar um pagamento sem ninguém revisar. Também fica difícil, numa auditoria, separar quem fez cada coisa.

**O que eu recomendaria à empresa:**
1. Usar **duas contas técnicas diferentes**: uma só para lançar e outra só para aprovar, cada uma com o mínimo de permissão.
2. Manter a **aprovação humana** para tudo acima da alçada (o robô já faz isso) e, de preferência, uma revisão por amostragem das aprovações automáticas.
3. Fazer uma **conciliação periódica** entre o que foi lançado no ERP e o que foi aprovado no portal, feita por uma pessoa que não opera o robô.
4. Guardar os logs (`robo.log`) e os registros dos sistemas como trilha de auditoria.

### 5.3 Duplicidade entre execuções

| Etapa | Proteção contra duplicidade |
|---|---|
| `erp` | O `estado.json` guarda as faturas lançadas. Na execução seguinte elas saem `JA_LANCADO`, com `tentativas = 0` e **sem POST**. Se mesmo assim o POST acontecer, a API responde `409` e o robô conta como `JA_LANCADO`. |
| `portal` | O `estado.json` guarda número, centro de custo e protocolo. Uma fatura já aprovada não é aprovada de novo e mantém os mesmos dados no `portal_aprovacoes.csv`. |
| `desktop` | O `estado.json` guarda os IDs digitados. Além disso, o próprio ERP recusa um ID repetido ("Pagamento já lançado"). |
| `lote`, `catalogo`, `faturas`, `email` | Só leem dados e geram arquivos em `robo/saida/`. Rodar de novo apenas regrava os arquivos. O e-mail é enviado de novo a cada execução. |

### 5.4 Interrupção no meio da execução

- O `estado.json` é gravado **a cada item concluído**, e não só no fim. Se o robô for interrompido (Ctrl+C, queda de rede, falta de energia), ele continua do ponto onde parou na próxima execução.
- A gravação é atômica: o robô escreve num arquivo temporário e depois troca pelo definitivo. Assim, uma interrupção durante a gravação não deixa o `estado.json` corrompido. Se mesmo assim ele estiver ilegível, o robô guarda uma cópia (`estado.corrompido.json`) e começa do zero.
- Faturas com `FALHA` **não** entram no estado, então são tentadas de novo na próxima execução.
- No portal, o estado é gravado **logo depois da aprovação**, com o protocolo lido do link, antes de abrir o comprovante. Se o robô parar entre a aprovação e a leitura do comprovante, ele não aprova a mesma fatura duas vezes.
- No `erp`, com Ctrl+C os workers terminam o envio em andamento e param de pegar novos itens.
- `python main.py tudo --limpar-estado` apaga o estado para recomeçar do zero.

### 5.5 Quando o estado e o sistema divergem

**Caso 1 – O estado diz "lançado" e o ERP não tem o registro.**
Pode acontecer se o ERP for restaurado de um backup, se o registro for apagado, ou se o servidor de testes for reiniciado com `--reset` sem limpar o estado.
O robô confia no estado e **não reenvia** a fatura (sai `JA_LANCADO`, `tentativas = 0`). O resultado é um falso positivo: o relatório diz que está lançado, mas não está.

- Como perceber: conciliação entre `lancamentos_erp.csv` e o relatório do ERP.
- Como corrigir: rodar o `erp` com `--limpar-estado`. Isso é seguro na API do ERP, porque as faturas que já existem voltam `409` (`JA_LANCADO`) e só as que faltam são lançadas (`201`).
- No **portal** o cuidado é maior: limpar o estado faz o robô aprovar de novo faturas que já estavam aprovadas (o servidor registra como `duplicada`). Antes de limpar, o certo é conferir no portal o que já foi aprovado.

**Caso 2 – O sistema tem o registro e o estado não sabe.**
Por exemplo, o robô parou logo depois do POST, antes de gravar o estado.

- `erp`: a próxima tentativa recebe `409` e o robô registra `JA_LANCADO`. Não há duplicidade.
- `desktop`: o ERP mostra "Pagamento já lançado". O robô fecha a janela, conta como falha no log e segue para o próximo.
- `portal`: o risco é uma segunda aprovação. Por isso o estado é gravado imediatamente após a resposta de sucesso, o que deixa essa janela de tempo bem pequena.

**Recomendação:** em produção, o ideal seria o ERP ter uma consulta (`GET`) para o robô conferir antes de enviar, e o portal mostrar o status "aprovada" na lista. Assim o robô poderia reconciliar com o sistema em vez de depender só do arquivo local.