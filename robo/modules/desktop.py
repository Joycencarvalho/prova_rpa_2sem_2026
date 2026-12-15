"""Lancamento dos pagamentos APROVADOS no ERP desktop (aulas 06 e 07).
"""

from __future__ import annotations

import csv
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pyautogui

from modules.estado import Estado

logger = logging.getLogger(__name__)

TITULO_ERP = "ERP Legado - Contas a Pagar"
TITULO_ERRO = "ERP Legado - Erro"
ETAPA = "desktop"
QTD_PARADAS_TAB = 5  

FORMATOS = {
    "id_pagamento": re.compile(r"PG-\d{4}"),
    "cnpj": re.compile(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}"),
    "valor": re.compile(r"\d+,\d{2}"),
    "vencimento": re.compile(r"\d{2}/\d{2}/\d{4}"),
}


class DesktopError(Exception):
    """Falha que impede o comando (janela ausente, ambiente sem suporte...)."""


@dataclass
class ConfigDesktop:
    pausa: float = 0.15            
    intervalo_teclas: float = 0.02  
    espera_erro: float = 1.0       
    espera_janela: float = 5.0     

def formatar_valor_erp(valor: str) -> str:
    """'1250.00' -> '1250,00' (virgula decimal, sem milhar, sem R$)."""
    return f"{float(valor):.2f}".replace(".", ",")


def montar_campos(registro: dict[str, str]) -> dict[str, str]:
    campos = {
        "id_pagamento": registro["id_pagamento"].strip(),
        "cnpj": registro["cnpj"].strip(),
        "valor": formatar_valor_erp(registro["valor"]),
        "vencimento": registro["vencimento"].strip(),
    }
    for nome, padrao in FORMATOS.items():
        if not padrao.fullmatch(campos[nome]):
            raise ValueError(f"{nome} fora do formato do ERP: {campos[nome]!r}")
    datetime.strptime(campos["vencimento"], "%d/%m/%Y")  # data valida
    return campos


def ler_aprovados(caminho: Path) -> list[dict[str, str]]:
    with open(caminho, encoding="utf-8", newline="") as arquivo:
        return [linha for linha in csv.DictReader(arquivo) if linha.get("status") == "APROVADO"]


def janelas_com_titulo(titulo: str) -> list:
    if not hasattr(pyautogui, "getWindowsWithTitle"):
        raise DesktopError("localizar janela pelo titulo so e suportado no Windows")
    return [j for j in pyautogui.getWindowsWithTitle(titulo) if titulo in j.title]


def ativar_janela_erp(cfg: ConfigDesktop):
    janelas = janelas_com_titulo(TITULO_ERP)
    if not janelas:
        raise DesktopError(f"janela '{TITULO_ERP}' nao esta aberta (rode: python sistema/erp_desktop.py)")
    janela = janelas[0]

    if janela.isMinimized:
        janela.restore()
    try:
        janela.activate()
    except Exception:  
        janela.minimize()
        janela.restore()

    limite = time.monotonic() + cfg.espera_janela
    while not janela.isActive:
        if time.monotonic() > limite:
            raise DesktopError("nao foi possivel ativar a janela do ERP")
        time.sleep(0.1)

    pyautogui.click(janela.left + janela.width // 2, janela.top + 12)
    logger.info("Janela do ERP ativada em (%d, %d) %dx%d",
                janela.left, janela.top, janela.width, janela.height)
    return janela


def esperar_janela_erro(segundos: float) -> bool:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if janelas_com_titulo(TITULO_ERRO):
            return True
        time.sleep(0.1)
    return False


def fechar_janela_erro(cfg: ConfigDesktop) -> None:
    pyautogui.press("enter")
    limite = time.monotonic() + 3
    while janelas_com_titulo(TITULO_ERRO) and time.monotonic() < limite:
        time.sleep(0.1)

def limpar_campo_atual() -> None:
    pyautogui.press("end")
    pyautogui.hotkey("shift", "home")
    pyautogui.press("backspace")


def preparar_formulario(cfg: ConfigDesktop) -> None:
    for _ in range(QTD_PARADAS_TAB):
        limpar_campo_atual()
        pyautogui.press("tab")
    pyautogui.press("enter")
    if esperar_janela_erro(cfg.espera_erro):
        fechar_janela_erro(cfg)
    else:
        logger.warning("ERP nao mostrou o aviso esperado ao preparar o formulario")


def digitar_pagamento(campos: dict[str, str], cfg: ConfigDesktop) -> None:
    ordem = ["id_pagamento", "cnpj", "valor", "vencimento"]
    for indice, nome in enumerate(ordem):
        pyautogui.write(campos[nome], interval=cfg.intervalo_teclas)
        if indice < len(ordem) - 1:
            pyautogui.press("tab")
    pyautogui.press("enter")


def capturar_tela(pasta: Path, nome: str, janela=None) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"{datetime.now():%Y%m%d_%H%M%S}_{nome}.png"
    regiao = None
    if janela is not None:
        regiao = (max(janela.left, 0), max(janela.top, 0), janela.width, janela.height)
    pyautogui.screenshot(str(caminho), region=regiao)
    logger.info("Evidencia salva: %s", caminho.name)
    return caminho

def executar(caminho_lote: Path, pasta_evidencias: Path, caminho_estado: Path,
             cfg: ConfigDesktop | None = None) -> dict[str, int]:
    cfg = cfg or ConfigDesktop()
    pyautogui.FAILSAFE = True  
    pyautogui.PAUSE = cfg.pausa

    try:
        aprovados = ler_aprovados(caminho_lote)
    except OSError as erro:
        logger.error("Nao foi possivel ler %s (rode o comando 'lote' antes): %s", caminho_lote, erro)
        return {}
    if not aprovados:
        logger.warning("Nenhum pagamento APROVADO em %s", caminho_lote.name)
        return {"lancados": 0, "ja_lancados": 0, "falhas": 0}

    estado = Estado(caminho_estado)
    pendentes = []
    ja_lancados = 0
    for registro in aprovados:
        if estado.obter(ETAPA, registro["id_pagamento"]):
            logger.info("%s: ja lancado no ERP desktop em execucao anterior", registro["id_pagamento"])
            ja_lancados += 1
        else:
            pendentes.append(registro)

    if not pendentes:
        logger.info("Todos os %d pagamentos aprovados ja foram lancados", len(aprovados))
        return {"lancados": 0, "ja_lancados": ja_lancados, "falhas": 0}

    lancados = falhas = 0
    try:
        janela = ativar_janela_erp(cfg) 
        preparar_formulario(cfg)
        capturar_tela(pasta_evidencias, "antes_primeiro_lancamento", janela)

        for registro in pendentes:
            id_pagamento = registro["id_pagamento"]
            try:
                campos = montar_campos(registro)
            except (KeyError, ValueError) as erro:
                logger.error("%s: dados fora do formato, nao digitado (%s)", id_pagamento, erro)
                falhas += 1
                continue

            digitar_pagamento(campos, cfg)
            if esperar_janela_erro(cfg.espera_erro):
                fechar_janela_erro(cfg)
                logger.error("%s: o ERP recusou o lancamento (janela de erro)", id_pagamento)
                falhas += 1
                preparar_formulario(cfg)  # limpa o que sobrou e volta ao ID
                continue

            estado.marcar(ETAPA, id_pagamento, {"status": "LANCADO"})
            lancados += 1
            logger.info("%s: lancado no ERP desktop (%s | %s | %s)", id_pagamento,
                        campos["cnpj"], campos["valor"], campos["vencimento"])

        capturar_tela(pasta_evidencias, "depois_ultimo_lancamento", janela)

    except pyautogui.FailSafeException:
        logger.error("Interrompido pelo FAILSAFE (mouse no canto da tela). "
                     "Os pagamentos ja lancados estao no estado.json.")
    except DesktopError as erro:
        if lancados == 0:
            logger.error("ERP desktop: %s. Nada foi digitado.", erro)
            return {}
        logger.error("ERP desktop: %s", erro)

    total = {"lancados": lancados, "ja_lancados": ja_lancados, "falhas": falhas}
    mensagem = f"Pagamentos lancados no ERP desktop: {lancados} (ja lancados antes: {ja_lancados}, falhas: {falhas})"
    logger.info(mensagem)
    print(f"\n>> {mensagem}")
    return total
