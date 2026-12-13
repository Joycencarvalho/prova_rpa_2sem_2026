"""Configuracao de logs corporativos (aula 13) e utilitarios de LGPD (aula 04)."""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

FORMATO = "%(asctime)s | %(levelname)-8s | %(threadName)s | %(name)s | %(message)s"
FORMATO_DATA = "%Y-%m-%d %H:%M:%S"
TAMANHO_MAXIMO = 1 * 1024 * 1024  
QTD_BACKUPS = 3


def configurar_logs(pasta_logs: Path, nivel_console: int = logging.INFO) -> None:
    
    pasta_logs.mkdir(parents=True, exist_ok=True)
    formatador = logging.Formatter(FORMATO, datefmt=FORMATO_DATA)

    arquivo = RotatingFileHandler(
        pasta_logs / "robo.log",
        maxBytes=TAMANHO_MAXIMO,
        backupCount=QTD_BACKUPS,
        encoding="utf-8",
    )
    arquivo.setLevel(logging.DEBUG)
    arquivo.setFormatter(formatador)

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(nivel_console)
    console.setFormatter(formatador)

    raiz = logging.getLogger()
    raiz.setLevel(logging.DEBUG)
    for handler in list(raiz.handlers):  
        raiz.removeHandler(handler)
    raiz.addHandler(arquivo)
    raiz.addHandler(console)

    for nome in ("urllib3", "selenium", "PIL", "asyncio"):
        logging.getLogger(nome).setLevel(logging.WARNING)


def mascarar_email(email: str) -> str:
    email = (email or "").strip()
    if "@" not in email:
        return "****" if email else ""
    usuario, dominio = email.split("@", 1)
    return f"{usuario[:1]}{'*' * max(len(usuario) - 1, 1)}@{dominio}"


def mascarar_emails_no_texto(texto: str) -> str:
    """Mascara todos os e-mails encontrados em um texto livre."""
    return re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
                  lambda m: mascarar_email(m.group(0)), texto)