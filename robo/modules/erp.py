"""Lancamento das faturas na API do ERP (aulas 12 e 13).
"""

from __future__ import annotations

import csv
import logging
import queue
import threading
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import requests
from tenacity import (
    RetryError,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from modules.estado import Estado

logger = logging.getLogger(__name__)

ETAPA = "erp"
LANCADO = "LANCADO"
JA_LANCADO = "JA_LANCADO"
FALHA = "FALHA"

COLUNAS_SAIDA = ["numero", "status", "id_erp", "tentativas"]
QTD_WORKERS = 2
FIM = None  


class ErroTransitorio(Exception):
    """ERP instavel (HTTP 503): vale tentar de novo."""


@dataclass
class ConfigErp:
    url: str
    token: str
    timeout: float
    max_retries: int
    espera_inicial: float = 0.5   # segundos; dobra a cada tentativa
    espera_maxima: float = 8.0

def montar_payload(fatura: dict) -> dict:
    return {
        "numero": str(fatura["numero"]),
        "documento": str(fatura["documento"]),
        "vencimento": str(fatura["vencimento"]),
        "valor_brl": round(float(fatura["valor_brl"]), 2),
    }


def interpretar_resposta(status_http: int, corpo: dict) -> tuple[str, str]:
    if status_http == 201:
        return LANCADO, str(corpo.get("id_erp", ""))
    if status_http == 409:
        return JA_LANCADO, ""
    if status_http == 503:
        raise ErroTransitorio("HTTP 503")
    return FALHA, ""  # 400, 401 e qualquer outro codigo: erro definitivo


def enviar_lancamento(sessao: requests.Session, cfg: ConfigErp, fatura: dict) -> dict[str, object]:
    numero = str(fatura["numero"])
    payload = montar_payload(fatura)
    tentativas = 0

    retentativas = Retrying(
        stop=stop_after_attempt(cfg.max_retries),
        wait=wait_exponential(multiplier=cfg.espera_inicial, min=cfg.espera_inicial, max=cfg.espera_maxima),
        retry=retry_if_exception_type((ErroTransitorio, requests.ConnectionError, requests.Timeout)),
        reraise=False,
    )

    try:
        for tentativa in retentativas:
            with tentativa:
                tentativas = tentativa.retry_state.attempt_number
                if tentativas > 1:
                    logger.warning("%s: nova tentativa (%d de %d)", numero, tentativas, cfg.max_retries)
                resposta = sessao.post(cfg.url, json=payload, timeout=cfg.timeout,
                                       headers={"Authorization": f"Bearer {cfg.token}"})
                try:
                    corpo = resposta.json()
                except ValueError:
                    corpo = {}
                status, id_erp = interpretar_resposta(resposta.status_code, corpo)
                if status == FALHA:
                    logger.error("%s: erro definitivo HTTP %d (%s), sem nova tentativa",
                                 numero, resposta.status_code, corpo.get("erro", ""))
    except RetryError as erro:
        causa = erro.last_attempt.exception()
        logger.error("%s: FALHA apos %d tentativas (%s)", numero, tentativas, causa)
        return {"numero": numero, "status": FALHA, "id_erp": "", "tentativas": tentativas}

    return {"numero": numero, "status": status, "id_erp": id_erp, "tentativas": tentativas}


def processar_fatura(sessao: requests.Session, cfg: ConfigErp, estado: Estado, fatura: dict) -> dict[str, object]:
    numero = str(fatura["numero"])

    anterior = estado.obter(ETAPA, numero)
    if anterior:  # ja concluido numa execucao anterior: nao reenvia
        logger.info("%s: ja lancado em execucao anterior, sem POST", numero)
        return {"numero": numero, "status": JA_LANCADO, "id_erp": anterior.get("id_erp", ""), "tentativas": 0}

    resultado = enviar_lancamento(sessao, cfg, fatura)
    if resultado["status"] in (LANCADO, JA_LANCADO):
        estado.marcar(ETAPA, numero, {"status": resultado["status"], "id_erp": resultado["id_erp"]})
        logger.info("%s: %s %s (tentativas: %s)", numero, resultado["status"],
                    resultado["id_erp"], resultado["tentativas"])
    return resultado


def worker(fila: queue.Queue, resultados: dict[int, dict], trava: threading.Lock,
           parar: threading.Event, cfg: ConfigErp, estado: Estado) -> None:
    sessao = requests.Session()  
    while True:
        item = fila.get()
        try:
            if item is FIM:
                return
            indice, fatura = item
            if parar.is_set():  
                continue
            try:
                resultado = processar_fatura(sessao, cfg, estado, fatura)
            except Exception as erro:  # uma fatura nunca derruba o worker
                logger.error("%s: erro inesperado (%s: %s)", fatura.get("numero"), type(erro).__name__, erro)
                resultado = {"numero": str(fatura.get("numero")), "status": FALHA, "id_erp": "", "tentativas": 0}
            with trava:
                resultados[indice] = resultado
        finally:
            fila.task_done()


def lancar_em_paralelo(faturas: list[dict], cfg: ConfigErp, estado: Estado,
                       qtd_workers: int = QTD_WORKERS) -> list[dict]:
    fila: queue.Queue = queue.Queue()
    resultados: dict[int, dict] = {}
    trava = threading.Lock()
    parar = threading.Event()

    threads = [
        threading.Thread(target=worker, name=f"erp-worker-{n}", daemon=True,
                         args=(fila, resultados, trava, parar, cfg, estado))
        for n in range(1, max(2, qtd_workers) + 1)
    ]
    for thread in threads:
        thread.start()

    # Produtor
    for indice, fatura in enumerate(faturas):
        fila.put((indice, fatura))
    for _ in threads:
        fila.put(FIM)  # uma sentinela por worker -> encerramento limpo

    try:
        # Espera com timeout para o Ctrl+C funcionar tambem no Windows
        while any(thread.is_alive() for thread in threads):
            for thread in threads:
                thread.join(timeout=0.5)
        fila.join()  # todos os itens tiveram task_done()
    except KeyboardInterrupt:
        parar.set()
        logger.warning("Interrompido: workers terminam o envio atual e param. "
                       "As faturas ja concluidas estao no estado.json.")
        raise

    return [resultados[i] for i in sorted(resultados)]

def ler_faturas_relatorio(caminho: Path) -> list[dict]:
    """Linhas da aba 'faturas' do relatorio_faturas.xlsx."""
    df = pd.read_excel(caminho, sheet_name="faturas", dtype={"numero": str, "documento": str, "vencimento": str})
    return df.to_dict(orient="records")


def gravar_csv(resultados: list[dict], caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS_SAIDA)
        escritor.writeheader()
        escritor.writerows(resultados)
    logger.info("Lancamentos gravados em %s (%d linhas)", caminho, len(resultados))


def executar(caminho_relatorio: Path, api_base_url: str, token: str, timeout: float,
             max_retries: int, caminho_estado: Path, caminho_saida: Path) -> dict[str, int]:
    if not token:
        logger.error("ERP_TOKEN nao configurado; nenhum lancamento enviado")
        return {}
    try:
        faturas = ler_faturas_relatorio(caminho_relatorio)
    except (OSError, ValueError) as erro:
        logger.error("Nao foi possivel ler %s (rode o comando 'faturas' antes): %s", caminho_relatorio, erro)
        return {}

    cfg = ConfigErp(url=f"{api_base_url}/api/erp/lancamentos", token=token,
                    timeout=timeout, max_retries=max(1, max_retries))
    estado = Estado(caminho_estado)
    logger.info("Enviando %d faturas ao ERP com %d workers", len(faturas), QTD_WORKERS)

    resultados = lancar_em_paralelo(faturas, cfg, estado)
    gravar_csv(resultados, caminho_saida)

    contagem: dict[str, int] = {}
    for resultado in resultados:
        contagem[resultado["status"]] = contagem.get(resultado["status"], 0) + 1
    logger.info("ERP: %s", contagem)
    return contagem

