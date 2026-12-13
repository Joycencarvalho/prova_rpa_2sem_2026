"""Raspagem do catalogo de precos (aula 10): requests + BeautifulSoup.
"""

from __future__ import annotations

import csv
import logging
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup, Tag

from modules.lote import normalizar_valor

logger = logging.getLogger(__name__)

COLUNAS_SAIDA = ["sku", "nome", "fornecedor", "preco", "em_promocao"]
LIMITE_PAGINAS = 100 


class CatalogoError(Exception):
    """Falha que impede a raspagem (robots.txt inacessivel, status != 200...)."""

def limpar_texto(texto: str) -> str:
    """Remove espacos e quebras de linha extras: '\\n  Cadeira   Pro \\n' -> 'Cadeira Pro'."""
    return " ".join(texto.split())


def extrair_produto(card: Tag) -> dict[str, str]:
    """Extrai SKU, nome, fornecedor e preco efetivo de um card de produto.

    O preco efetivo e o promocional, quando existir; senao, o regular.
    """
    tag_sku = card.select_one(".sku")
    sku = limpar_texto(tag_sku.get_text()) if tag_sku else (card.get("data-sku") or "")
    tag_nome = card.select_one(".produto-nome")
    tag_fornecedor = card.select_one(".fornecedor")
    tag_promo = card.select_one(".preco--promocional")
    tag_regular = card.select_one(".preco--regular")

    tag_preco = tag_promo or tag_regular
    preco = normalizar_valor(tag_preco.get_text()) if tag_preco else None

    if not sku or tag_nome is None or tag_fornecedor is None or preco is None:
        raise ValueError(f"card incompleto (sku={sku or '?'})")

    return {
        "sku": sku,
        "nome": limpar_texto(tag_nome.get_text()),
        "fornecedor": limpar_texto(tag_fornecedor.get_text()),
        "preco": f"{preco:.2f}",
        "em_promocao": "sim" if tag_promo is not None else "nao",
    }


def extrair_produtos(html: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    produtos: list[dict[str, str]] = []
    for card in soup.select("article.produto-card"):
        try:
            produtos.append(extrair_produto(card))
        except ValueError as erro:
            logger.warning("Produto ignorado: %s", erro)
    return produtos


def encontrar_proxima(html: str, url_atual: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    link = soup.select_one("nav.paginacao a.proxima")
    if link is None:  # alternativa: procura pelo texto do link
        link = next((a for a in soup.find_all("a", href=True)
                     if "proxima" in limpar_texto(a.get_text()).lower()
                     or "próxima" in limpar_texto(a.get_text()).lower()), None)
    if link is None or not link.get("href"):
        return None
    return urljoin(url_atual, link["href"])


def links_da_pagina(html: str, url_atual: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    return [urljoin(url_atual, a["href"]) for a in soup.find_all("a", href=True)]

def url_robots(url_catalogo: str) -> str:
    partes = urlparse(url_catalogo)
    return f"{partes.scheme}://{partes.netloc}/robots.txt"


def carregar_robots(sessao: requests.Session, url_catalogo: str, timeout: float) -> RobotFileParser:
    endereco = url_robots(url_catalogo)
    resposta = sessao.get(endereco, timeout=timeout)
    if resposta.status_code != 200:
        raise CatalogoError(f"robots.txt retornou status {resposta.status_code}")
    parser = RobotFileParser(endereco)
    parser.parse(resposta.text.splitlines())
    return parser


def baixar_pagina(sessao: requests.Session, url: str, timeout: float) -> str:
    resposta = sessao.get(url, timeout=timeout)
    if resposta.status_code != 200:
        raise CatalogoError(f"{url} retornou status {resposta.status_code}")
    resposta.encoding = resposta.encoding or "utf-8"
    return resposta.text


def raspar(url_catalogo: str, user_agent: str, timeout: float) -> list[dict[str, str]]:
    sessao = requests.Session()
    sessao.headers["User-Agent"] = user_agent

    robots = carregar_robots(sessao, url_catalogo, timeout)
    atraso = float(robots.crawl_delay(user_agent) or 0)
    logger.info("robots.txt lido: Crawl-delay=%ss", atraso)

    produtos: dict[str, dict[str, str]] = {}
    visitadas: set[str] = set()
    url: str | None = url_catalogo

    while url and url not in visitadas and len(visitadas) < LIMITE_PAGINAS:
        if not robots.can_fetch(user_agent, url):
            logger.warning("Pagina proibida pelo robots.txt, nao acessada: %s", url)
            break

        time.sleep(atraso)  # Crawl-delay entre requisicoes
        html = baixar_pagina(sessao, url, timeout)
        visitadas.add(url)

        encontrados = extrair_produtos(html)
        for produto in encontrados:
            produtos[produto["sku"]] = produto
        logger.info("Pagina %d (%s): %d produtos", len(visitadas), url, len(encontrados))

        for link in links_da_pagina(html, url):
            if not robots.can_fetch(user_agent, link):
                logger.info("Link ignorado (proibido pelo robots.txt): %s", link)

        url = encontrar_proxima(html, url)

    return [produtos[sku] for sku in sorted(produtos)]


def gravar_csv(produtos: list[dict[str, str]], caminho_saida: Path) -> None:
    caminho_saida.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho_saida, "w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS_SAIDA)
        escritor.writeheader()
        escritor.writerows(produtos)
    logger.info("Catalogo gravado em %s (%d produtos)", caminho_saida, len(produtos))


def executar(url_catalogo: str, user_agent: str, timeout: float, caminho_saida: Path) -> list[dict[str, str]]:
    try:
        produtos = raspar(url_catalogo, user_agent, timeout)
    except (requests.RequestException, CatalogoError) as erro:
        logger.error("Falha ao raspar o catalogo: %s", erro)
        return []
    gravar_csv(produtos, caminho_saida)
    return produtos