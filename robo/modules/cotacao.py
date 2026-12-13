"""API de cotacao (aulas 12 e 13).
"""

from __future__ import annotations

import asyncio
import logging
import time

import requests

logger = logging.getLogger(__name__)

MOEDAS_PADRAO = ("USD", "EUR")


class CotacaoError(Exception):
    """Cotacao indisponivel (status != 200, JSON inesperado, erro de rede)."""


def extrair_bid(dados: dict, moeda: str) -> float:
    """Le o 'bid' do JSON no formato AwesomeAPI. Funcao pura (testavel)."""
    chave = f"{moeda}BRL"
    try:
        return float(dados[chave]["bid"])
    except (KeyError, TypeError, ValueError) as erro:
        raise CotacaoError(f"JSON sem '{chave}.bid' valido") from erro


def buscar_cotacao(moeda: str, api_base_url: str, timeout: float) -> float:
    moeda = moeda.upper()
    if moeda == "BRL":
        return 1.0
    url = f"{api_base_url}/api/cotacao/{moeda}-BRL"
    try:
        resposta = requests.get(url, timeout=timeout)
    except requests.RequestException as erro:
        raise CotacaoError(f"{moeda}: erro de conexao ({erro})") from erro
    if resposta.status_code != 200:
        raise CotacaoError(f"{moeda}: status HTTP {resposta.status_code}")
    try:
        dados = resposta.json()
    except ValueError as erro:
        raise CotacaoError(f"{moeda}: resposta nao e JSON") from erro
    return extrair_bid(dados, moeda)


async def _buscar_todas(moedas: list[str], api_base_url: str, timeout: float) -> list[float | BaseException]:
    tarefas = [asyncio.to_thread(buscar_cotacao, moeda, api_base_url, timeout) for moeda in moedas]
    return await asyncio.gather(*tarefas, return_exceptions=True)


def buscar_cotacoes(moedas: list[str] | set[str], api_base_url: str, timeout: float) -> dict[str, float]:    
    estrangeiras = sorted({m.upper() for m in moedas if m and m.upper() != "BRL"})
    cotacoes: dict[str, float] = {"BRL": 1.0}
    if not estrangeiras:
        return cotacoes

    inicio = time.perf_counter()
    resultados = asyncio.run(_buscar_todas(estrangeiras, api_base_url, timeout))
    duracao = time.perf_counter() - inicio

    for moeda, resultado in zip(estrangeiras, resultados):
        if isinstance(resultado, BaseException):
            logger.error("Cotacao %s indisponivel: %s", moeda, resultado)
        else:
            cotacoes[moeda] = resultado
            logger.info("Cotacao %s-BRL: bid=%.4f", moeda, resultado)
    logger.info("Cotacoes %s buscadas em paralelo em %.2f s", ", ".join(estrangeiras), duracao)
    return cotacoes

