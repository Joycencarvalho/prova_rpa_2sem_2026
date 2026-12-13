"""Processamento dos lotes de pagamento (aulas 02 e 04)."""


from __future__ import annotations

import csv
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

APROVADO = "APROVADO"
AUDITORIA = "AUDITORIA"
REJEITADO_CADASTRO = "REJEITADO_CADASTRO"
ERRO_CRITICO = "ERRO_CRITICO"
NAO_PROCESSADO = "NAO_PROCESSADO"

CATEGORIA_MARKETING = "Marketing"

COLUNAS_SAIDA = ["lote", "id_pagamento", "cnpj", "valor", "vencimento", "status"]

PESOS_DV1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
PESOS_DV2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]


def normalizar_valor(texto: str | None) -> float | None:
    if texto is None:
        return None
    limpo = texto.replace("R$", "").replace(" ", "").strip()
    if not limpo:
        return None
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return None


def somente_digitos_cnpj(texto: str | None) -> str | None:
    if texto is None:
        return None
    sem_mascara = texto.strip().replace(".", "").replace("/", "").replace("-", "")
    if not sem_mascara.isdigit():
        return None
    return sem_mascara


def _calcular_dv(digitos: str, pesos: list[int]) -> int:
    soma = sum(int(d) * p for d, p in zip(digitos, pesos))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def validar_cnpj(texto: str | None) -> bool:
    digitos = somente_digitos_cnpj(texto)
    if digitos is None or len(digitos) != 14:
        return False
    if digitos == digitos[0] * 14: 
        return False
    dv1 = _calcular_dv(digitos[:12], PESOS_DV1)
    dv2 = _calcular_dv(digitos[:12] + str(dv1), PESOS_DV2)
    return digitos[12:] == f"{dv1}{dv2}"


def formatar_cnpj(digitos: str) -> str:
        return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


def normalizar_data(texto: str | None) -> str | None:
    
    if texto is None:
        return None
    limpo = texto.strip()
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(limpo, formato).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return None


def decidir_status(
    valor: float | None,
    cnpj_valido: bool,
    categoria: str | None,
    limite_alcada: float,
    limite_marketing: float,
) -> str:
    """Aplica as regras do lote, nesta ordem:

    1. valor invalido ou <= 0 -> ERRO_CRITICO (quem chama interrompe o lote)
    2. CNPJ invalido -> REJEITADO_CADASTRO
    3. valor > limite_alcada -> AUDITORIA
    4. categoria Marketing e valor > limite_marketing -> AUDITORIA
    5. demais casos -> APROVADO
    """
    if valor is None or valor <= 0:
        return ERRO_CRITICO
    if not cnpj_valido:
        return REJEITADO_CADASTRO
    if valor > limite_alcada:
        return AUDITORIA
    if categoria == CATEGORIA_MARKETING and valor > limite_marketing:
        return AUDITORIA
    return APROVADO


def carregar_categorias(caminho_fornecedores: Path) -> dict[str, str]:
    
    categorias: dict[str, str] = {}
    logger.info("Lendo cadastro de fornecedores: %s", caminho_fornecedores)
    try:
        df = pd.read_excel(caminho_fornecedores, dtype=str)
        for _, linha in df.iterrows():
            documento = str(linha.get("documento", "")).strip()
            digitos = somente_digitos_cnpj(documento)
            if digitos:
                categorias[digitos] = str(linha.get("categoria", "")).strip()
    except FileNotFoundError:
        logger.error("Cadastro de fornecedores nao encontrado: %s", caminho_fornecedores)
    except Exception as erro:  # arquivo corrompido, aba/coluna ausente etc.
        logger.error("Falha ao ler cadastro de fornecedores %s: %s", caminho_fornecedores, erro)
    finally:
        logger.info("Fim da leitura do cadastro (%d fornecedores)", len(categorias))
    return categorias


def ler_lote(caminho: Path) -> list[dict[str, str]] | None:
    """Le um CSV de lote (';'). Devolve a lista de linhas ou None se falhar."""
    logger.info("Lendo lote: %s", caminho.name)
    linhas: list[dict[str, str]] | None = None
    try:
        with open(caminho, encoding="utf-8-sig", newline="") as arquivo:
            leitor = csv.DictReader(arquivo, delimiter=";")
            linhas = [
                {(chave or "").strip(): (valor or "") for chave, valor in linha.items()}
                for linha in leitor
                if any((valor or "").strip() for valor in linha.values())
            ]
    except FileNotFoundError:
        logger.error("Arquivo de lote nao encontrado: %s", caminho)
    except (OSError, UnicodeDecodeError, csv.Error) as erro:
        logger.error("Arquivo de lote ilegivel %s: %s", caminho, erro)
    finally:
        logger.info("Fim da tentativa de leitura de %s", caminho.name)
    return linhas


def processar_linha(
    nome_lote: str,
    linha: dict[str, str],
    categorias: dict[str, str],
    limite_alcada: float,
    limite_marketing: float,
) -> dict[str, str]:
    id_pagamento = linha.get("id_pagamento", "").strip()
    cnpj_original = linha.get("cnpj_fornecedor", "").strip()
    valor = normalizar_valor(linha.get("valor"))
    vencimento = normalizar_data(linha.get("vencimento"))

    cnpj_valido = validar_cnpj(cnpj_original)
    digitos = somente_digitos_cnpj(cnpj_original) if cnpj_valido else None
    categoria = categorias.get(digitos) if digitos else None

    status = decidir_status(valor, cnpj_valido, categoria, limite_alcada, limite_marketing)

    registro = {"lote": nome_lote, "id_pagamento": id_pagamento,
                "cnpj": "", "valor": "", "vencimento": "", "status": status}
    if status == ERRO_CRITICO:
        return registro

    registro["cnpj"] = formatar_cnpj(digitos) if digitos else cnpj_original
    registro["valor"] = f"{valor:.2f}"
    if vencimento is None:
        logger.warning("%s/%s: vencimento em formato invalido", nome_lote, id_pagamento)
        registro["vencimento"] = linha.get("vencimento", "").strip()
    else:
        registro["vencimento"] = vencimento
    return registro


def registrar_log(registro: dict[str, str]) -> None:
    mensagem = "%s/%s -> %s"
    args = (registro["lote"], registro["id_pagamento"], registro["status"])
    if registro["status"] in (AUDITORIA, REJEITADO_CADASTRO):
        logger.warning(mensagem, *args)
    elif registro["status"] == ERRO_CRITICO:
        logger.error(mensagem + " (lote interrompido)", *args)
    else:
        logger.info(mensagem, *args)


def processar_lote(
    nome_lote: str,
    linhas: list[dict[str, str]],
    categorias: dict[str, str],
    limite_alcada: float,
    limite_marketing: float,
) -> list[dict[str, str]]:
   
    resultado: list[dict[str, str]] = []
    indice_parada: int | None = None

    for indice, linha in enumerate(linhas):
        registro = processar_linha(nome_lote, linha, categorias, limite_alcada, limite_marketing)
        resultado.append(registro)
        registrar_log(registro)
        if registro["status"] == ERRO_CRITICO:
            indice_parada = indice
            break

    if indice_parada is not None:
        for linha in linhas[indice_parada + 1:]:
            registro = {"lote": nome_lote, "id_pagamento": linha.get("id_pagamento", "").strip(),
                        "cnpj": "", "valor": "", "vencimento": "", "status": NAO_PROCESSADO}
            resultado.append(registro)
            registrar_log(registro)

    return resultado


def gravar_resultado(registros: list[dict[str, str]], caminho_saida: Path) -> None:
    caminho_saida.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho_saida, "w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS_SAIDA)
        escritor.writeheader()
        escritor.writerows(registros)
    logger.info("Resultado gravado em %s (%d registros)", caminho_saida, len(registros))


def executar(
    pasta_lotes: Path,
    caminho_fornecedores: Path,
    caminho_saida: Path,
    limite_alcada: float,
    limite_marketing: float,
) -> list[dict[str, str]]:
    categorias = carregar_categorias(caminho_fornecedores)
    arquivos = sorted(Path(pasta_lotes).glob("lote_*.csv"))
    if not arquivos:
        logger.error("Nenhum arquivo lote_*.csv encontrado em %s", pasta_lotes)

    todos: list[dict[str, str]] = []
    for caminho in arquivos:
        linhas = ler_lote(caminho)
        if linhas is None:
            continue  
        todos.extend(processar_lote(caminho.stem, linhas, categorias,
                                    limite_alcada, limite_marketing))

    gravar_resultado(todos, caminho_saida)
    return todos


def contar_por_status(registros: list[dict[str, str]]) -> dict[str, int]:
    contagem: dict[str, int] = {}
    for registro in registros:
        contagem[registro["status"]] = contagem.get(registro["status"], 0) + 1
    return contagem


if __name__ == "__main__":
    # Execucao provisoria para teste, enquanto config/ e main.py nao existem.
    # Rode de dentro de robo/:  python -m modules.lote
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(levelname)s | %(threadName)s | %(message)s")
    raiz_robo = Path(__file__).resolve().parents[1]
    raiz_repo = raiz_robo.parent
    regs = executar(
        pasta_lotes=raiz_repo / "dados" / "lotes",
        caminho_fornecedores=raiz_repo / "dados" / "fornecedores.xlsx",
        caminho_saida=raiz_robo / "saida" / "lote_resultado.csv",
        limite_alcada=10000.00,
        limite_marketing=5000.00,
    )
    print(contar_por_status(regs))