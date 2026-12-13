"""Faturas em PDF -> relatorio Excel (aulas 11, 12 e 13).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

import pandas as pd
import pdfplumber

from modules.cotacao import MOEDAS_PADRAO, buscar_cotacoes
from modules.lote import formatar_cnpj

logger = logging.getLogger(__name__)

CAMPOS_OBRIGATORIOS = ["numero", "documento", "emissao", "vencimento", "valor_original", "email_contato"]

COLUNAS_FATURAS = ["arquivo", "numero", "documento", "razao_social", "categoria", "emissao",
                   "vencimento", "moeda", "valor_original", "cotacao", "valor_brl", "email_contato"]
COLUNAS_PENDENCIAS = ["arquivo", "motivo"]
COLUNAS_RESUMO = ["razao_social", "qtd_faturas", "total_brl"]
COLUNAS_ANOMALIAS = ["arquivo", "tipo", "detalhe"]

ARQUIVO_ILEGIVEL = "ARQUIVO_ILEGIVEL"
FORNECEDOR_NAO_CADASTRADO = "FORNECEDOR_NAO_CADASTRADO"
NUMERO_DUPLICADO = "NUMERO_DUPLICADO"
VENCIMENTO_ANTES_EMISSAO = "VENCIMENTO_ANTES_EMISSAO"
VALOR_ACIMA_ALCADA = "VALOR_ACIMA_ALCADA"


DATA = r"(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})"

RE_NUMERO = re.compile(r"\bNF-\d{4}-\d{4}\b")
RE_DOC_ROTULO = re.compile(r"(?:CNPJ|Supplier\s+ID|Tax\s+ID|NIF)\s*:?\s*([\d./-]{9,18})", re.IGNORECASE)
RE_CNPJ_SOLTO = re.compile(r"(?<![\d.])\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?![\d])")
RE_EMISSAO = re.compile(r"(?:Emiss[aã]o|Issue\s+date|(?<!Due )\bDate)\s*:?\s*" + DATA, re.IGNORECASE)
RE_VENCIMENTO = re.compile(r"\b(?:Vencimento|Due\s+date|Due)\s*:?\s*" + DATA, re.IGNORECASE)
RE_VALOR = re.compile(r"(?:VALOR\s+TOTAL|Total)\s*:?\s*(?:R\$|USD|EUR|BRL)?\s*(\d[\d.,]*)", re.IGNORECASE)
RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

def converter_valor(texto: str) -> float | None:
    texto = texto.strip().rstrip(".,")
    if not texto:
        return None
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):   # 1.500,00
            texto = texto.replace(".", "").replace(",", ".")
        else:                                      # 1,200.00
            texto = texto.replace(",", "")
    elif "," in texto:                             # 980,00
        texto = texto.replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return None


def normalizar_data_fatura(texto: str) -> str | None:
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto.strip(), formato).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return None


def normalizar_documento(texto: str) -> str | None:
    digitos = re.sub(r"\D", "", texto or "")
    if len(digitos) == 14:
        return formatar_cnpj(digitos)
    if len(digitos) == 9:
        return digitos
    return None


def extrair_campos(texto: str) -> dict[str, object]:
    campos: dict[str, object] = {campo: None for campo in CAMPOS_OBRIGATORIOS}

    if m := RE_NUMERO.search(texto):
        campos["numero"] = m.group(0)

    m = RE_DOC_ROTULO.search(texto) or RE_CNPJ_SOLTO.search(texto)
    if m:
        campos["documento"] = normalizar_documento(m.group(m.lastindex or 0))

    if m := RE_EMISSAO.search(texto):
        campos["emissao"] = normalizar_data_fatura(m.group(1))
    if m := RE_VENCIMENTO.search(texto):
        campos["vencimento"] = normalizar_data_fatura(m.group(1))
    if m := RE_VALOR.search(texto):
        campos["valor_original"] = converter_valor(m.group(1))
    if m := RE_EMAIL.search(texto):
        campos["email_contato"] = m.group(0)
    return campos


def primeiro_campo_ausente(campos: dict[str, object]) -> str | None:
    for campo in CAMPOS_OBRIGATORIOS:
        if campos.get(campo) in (None, ""):
            return campo
    return None


def para_data(texto: str) -> datetime:
    return datetime.strptime(texto, "%d/%m/%Y")


def detectar_anomalias(faturas: list[dict], limite_alcada: float) -> list[dict[str, str]]:
    
    anomalias: list[dict[str, str]] = []

    arquivos_por_numero: dict[str, list[str]] = {}
    for fatura in faturas:
        arquivos_por_numero.setdefault(fatura["numero"], []).append(fatura["arquivo"])

    for fatura in faturas:
        arquivos = arquivos_por_numero[fatura["numero"]]
        if len(arquivos) > 1:
            outros = ", ".join(a for a in arquivos if a != fatura["arquivo"])
            anomalias.append({"arquivo": fatura["arquivo"], "tipo": NUMERO_DUPLICADO,
                              "detalhe": f"{fatura['numero']} tambem aparece em {outros}"})
        if para_data(fatura["vencimento"]) < para_data(fatura["emissao"]):
            anomalias.append({"arquivo": fatura["arquivo"], "tipo": VENCIMENTO_ANTES_EMISSAO,
                              "detalhe": f"vencimento {fatura['vencimento']} antes da emissao {fatura['emissao']}"})
        if fatura["valor_brl"] > limite_alcada:
            anomalias.append({"arquivo": fatura["arquivo"], "tipo": VALOR_ACIMA_ALCADA,
                              "detalhe": f"valor_brl {fatura['valor_brl']:.2f} acima do limite {limite_alcada:.2f}"})

    return sorted(anomalias, key=lambda a: (a["arquivo"], a["tipo"]))


def resumir_por_fornecedor(faturas: list[dict]) -> list[dict]:
    totais: dict[str, dict] = {}
    for fatura in faturas:
        item = totais.setdefault(fatura["razao_social"],
                                 {"razao_social": fatura["razao_social"], "qtd_faturas": 0, "total_brl": 0.0})
        item["qtd_faturas"] += 1
        item["total_brl"] = round(item["total_brl"] + fatura["valor_brl"], 2)
    return sorted(totais.values(), key=lambda i: (-i["total_brl"], i["razao_social"]))

def ler_texto_pdf(caminho: Path) -> str | None:
    try:
        with pdfplumber.open(caminho) as pdf:
            texto = "\n".join(pagina.extract_text() or "" for pagina in pdf.pages)
    except Exception as erro:  # pdfplumber levanta varios tipos para PDF corrompido
        logger.warning("%s: PDF nao abre (%s: %s)", caminho.name, type(erro).__name__, erro)
        return None
    if not texto.strip():
        logger.warning("%s: PDF sem texto extraivel", caminho.name)
        return None
    return texto


def carregar_cadastro(caminho: Path) -> dict[str, dict[str, str]]:
    df = pd.read_excel(caminho, dtype=str).fillna("")
    cadastro: dict[str, dict[str, str]] = {}
    for _, linha in df.iterrows():
        digitos = re.sub(r"\D", "", linha["documento"])
        if digitos:
            cadastro[digitos] = {
                "razao_social": linha["razao_social"].strip(),
                "categoria": linha["categoria"].strip(),
                "moeda": (linha["moeda"].strip() or "BRL").upper(),
            }
    logger.info("Cadastro de fornecedores carregado (%d documentos)", len(cadastro))
    return cadastro


def ler_faturas(pasta: Path, cadastro: dict[str, dict[str, str]]) -> tuple[list[dict], list[dict]]:
    faturas: list[dict] = []
    pendencias: list[dict] = []

    for caminho in sorted(pasta.glob("*.pdf")):
        try:
            texto = ler_texto_pdf(caminho)
            if texto is None:
                pendencias.append({"arquivo": caminho.name, "motivo": ARQUIVO_ILEGIVEL})
                continue

            campos = extrair_campos(texto)
            ausente = primeiro_campo_ausente(campos)
            if ausente:
                logger.warning("%s: campo ausente '%s'", caminho.name, ausente)
                pendencias.append({"arquivo": caminho.name, "motivo": f"CAMPO_AUSENTE:{ausente}"})
                continue

            fornecedor = cadastro.get(re.sub(r"\D", "", str(campos["documento"])))
            if fornecedor is None:
                logger.warning("%s: documento %s nao cadastrado", caminho.name, campos["documento"])
                pendencias.append({"arquivo": caminho.name, "motivo": FORNECEDOR_NAO_CADASTRADO})
                continue

            faturas.append({"arquivo": caminho.name, **campos, **fornecedor})
            logger.info("%s: %s lida (%s %.2f)", caminho.name, campos["numero"],
                        fornecedor["moeda"], campos["valor_original"])
        except Exception as erro:  # nenhum arquivo derruba o robo
            logger.error("%s: erro inesperado (%s: %s)", caminho.name, type(erro).__name__, erro)
            pendencias.append({"arquivo": caminho.name, "motivo": ARQUIVO_ILEGIVEL})

    return faturas, pendencias


def aplicar_cotacoes(faturas: list[dict], cotacoes: dict[str, float]) -> tuple[list[dict], list[dict]]:
    convertidas: list[dict] = []
    pendencias: list[dict] = []
    for fatura in faturas:
        cotacao = cotacoes.get(fatura["moeda"])
        if cotacao is None:
            pendencias.append({"arquivo": fatura["arquivo"], "motivo": f"COTACAO_INDISPONIVEL:{fatura['moeda']}"})
            continue
        fatura = {**fatura, "cotacao": cotacao,
                  "valor_brl": round(float(fatura["valor_original"]) * cotacao, 2)}
        convertidas.append(fatura)
    return convertidas, pendencias


FORMATO_NUMERICO = {"valor_original": "0.00", "valor_brl": "0.00", "total_brl": "0.00", "cotacao": "0.0000"}


def formatar_aba(planilha, df: pd.DataFrame) -> None:
    for indice, coluna in enumerate(df.columns, start=1):
        letra = planilha.cell(row=1, column=indice).column_letter
        largura = max([len(str(coluna))] + [len(str(v)) for v in df[coluna]]) + 2
        planilha.column_dimensions[letra].width = min(largura, 60)
        if coluna in FORMATO_NUMERICO:
            for linha in range(2, len(df) + 2):
                planilha.cell(row=linha, column=indice).number_format = FORMATO_NUMERICO[coluna]


def gravar_relatorio(caminho: Path, faturas: list[dict], pendencias: list[dict],
                     resumo: list[dict], anomalias: list[dict]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    abas = {
        "faturas": pd.DataFrame(sorted(faturas, key=lambda f: (f["numero"], f["arquivo"])),
                                columns=COLUNAS_FATURAS),
        "pendencias": pd.DataFrame(sorted(pendencias, key=lambda p: p["arquivo"]), columns=COLUNAS_PENDENCIAS),
        "resumo_fornecedor": pd.DataFrame(resumo, columns=COLUNAS_RESUMO),
        "anomalias": pd.DataFrame(anomalias, columns=COLUNAS_ANOMALIAS),
    }
    with pd.ExcelWriter(caminho, engine="openpyxl") as escritor:
        for nome, df in abas.items():
            df.to_excel(escritor, sheet_name=nome, index=False)
            formatar_aba(escritor.sheets[nome], df)
    logger.info("Relatorio gravado em %s", caminho)


def executar(pasta_faturas: Path, caminho_fornecedores: Path, api_base_url: str,
             timeout: float, limite_alcada: float, caminho_saida: Path) -> dict[str, int]:
    cadastro = carregar_cadastro(caminho_fornecedores)
    lidas, pendencias = ler_faturas(pasta_faturas, cadastro)

    moedas = set(MOEDAS_PADRAO) | {f["moeda"] for f in lidas}
    cotacoes = buscar_cotacoes(moedas, api_base_url, timeout)
    faturas, sem_cotacao = aplicar_cotacoes(lidas, cotacoes)
    pendencias += sem_cotacao

    anomalias = detectar_anomalias(faturas, limite_alcada)
    resumo = resumir_por_fornecedor(faturas)
    gravar_relatorio(caminho_saida, faturas, pendencias, resumo, anomalias)

    contagem = {"faturas": len(faturas), "pendencias": len(pendencias),
                "anomalias": len({a["arquivo"] for a in anomalias})}
    logger.info("Faturas: %d lidas, %d pendencias, %d com anomalias",
                contagem["faturas"], contagem["pendencias"], contagem["anomalias"])
    return contagem
