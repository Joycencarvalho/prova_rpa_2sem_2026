# Relatório de Uso de IA

- **Ferramenta:** Claude (claude.ai)
- **Modelo:** Claude Opus 5.5
- **Aluna:** Joyce Nascimento de Carvalho – RA 6326057

## Como a IA foi usada

Pedi para ser guiada (explicações, dicas, estruturação dos códigos) ao longo dos módulos. Além disso, utilizei a IA para formatação da documentação deste projeto, fazer testes, prever falhas e correções. 

## Pontos de uso de IA no projeto

**1. Planejamento das etapas de execução do projeto**

- Perguntei sobre a sequência das etapas do projeto e como executá-las módulo por módulo sem se perder.

**2. Ambiente e Git**

- Como criar e ativar a .venv no Windows (PowerShell, CMD e Git Bash).
- Resolver Venv sem as bibliotecas instaladas e servidor de testes parado.
- ModuleNotFoundError: No module named 'dotenv': a .venv certa estava ativa, mas as bibliotecas não estavam instaladas nela. Resolvemos com python -m pip install .... O aviso "Error refreshing packages" vinha da extensão do VS Code e não afetava nada.
- Atraso de cerca de 2 s por requisição ao usar `localhost` no Windows (IPv6), que eu corrigi no meu `.env` usando `127.0.0.1`.
-Como refazer o requirements.txt: sempre que uma biblioteca nova é instalada (o selenium e o pyautogui).

**3. Fila com workers, retry e estado**

- Fila produtor-consumidor com `queue.Queue` e 2 threads, com encerramento limpo dos workers.
- Retry com backoff exponencial (`tenacity`) **só** em 503 e erro de conexão. 400 e 401 param na hora.
- `estado.json` gravado a cada item, com lock (duas threads gravando juntas) e gravação atômica, para não corromper o arquivo numa interrupção.
- Idempotência: na segunda execução, as faturas saem `JA_LANCADO`, com `tentativas = 0` e sem POST.

**4. Portal com Selenium**

- Paginação de uma tabela carregada por JavaScript, esperando a tabela antiga sair da página (`staleness_of`), sem `sleep`.
- `Select` do centro de custo, observação dentro de um iframe, `confirm` do navegador e comprovante em nova aba.
- Estado gravado **antes** de abrir o comprovante, com o protocolo lido do link, para não aprovar a mesma fatura duas vezes se o robô parar no meio.

**5. Leitura dos PDFs**

- Regex que funcionam nos 3 leiautes de fatura, sem um código separado para cada um.
- Conversão de valores em formatos diferentes (`1.500,00`, `2380.75`, `USD 1,200.00`).
- Pendências (PDF ilegível, campo ausente, fornecedor sem cadastro) e anomalias (número duplicado, vencimento antes da emissão, valor acima da alçada).
- Cotações de USD e EUR em paralelo com `asyncio`, em cerca de 1 s.

**6. ERP desktop com PyAutoGUI**

- Como colocar o foco no campo certo sem clicar em coordenadas: o robô limpa o formulário e usa o próprio erro de validação do ERP para voltar ao campo ID.
- Detecção da janela de erro do ERP e evidências (capturas de tela) antes e depois dos lançamentos.

**7. Regras do lote e testes**

- Ordem das regras, com `break` no `ERRO_CRITICO` e `continue` nos demais casos.
- 56 testes com pytest, incluindo outro `LIMITE_ALCADA` e a regra de Marketing.

**8. Estruturação da documentação do projeto**

- Diagramas da arquitetura e do fluxo do tudo em Mermaid, tabela de módulos com as aulas de cada um, instalação, variáveis do .env e comandos.
- Auxilio na organização do documento 'PDD', revisando com base nas 5 partes pedidas no enunciado (matriz de viabilidade, AS-IS/TO-BE, regras e exceções, sistemas e credenciais, controles e riscos).
