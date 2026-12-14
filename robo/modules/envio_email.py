"""Envio por e-mail (aula 12)
"""

from __future__ import annotations

import csv
import logging
import smtplib
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

import pandas as pd

from modules.log import mascarar_email

logger = logging.getLogger(__name__)

ASSUNTO_BASE = "[RPA ContaFacil] Resumo da execucao"
NOME_ANEXO = "relatorio_faturas.xlsx"
TIPO_XLSX = ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet")
NAO_EXECUTADO = "nao executado"


@dataclass
class ConfigSmtp:
    host: str
    porta: int
    usar_tls: bool
    usuario: str
    senha: str
    remetente: str
    destinatario: str
    timeout: float = 10.0

def contar_coluna_csv(caminho: Path, coluna: str) -> dict[str, int] | None:
    if not caminho.exists():
        return None
    contagem: dict[str, int] = {}
    with open(caminho, encoding="utf-8", newline="") as arquivo:
        for linha in csv.DictReader(arquivo):
            valor = (linha.get(coluna) or "").strip()
            contagem[valor] = contagem.get(valor, 0) + 1
    return contagem


def contar_linhas_csv(caminho: Path) -> int | None:
    if not caminho.exists():
        return None
    with open(caminho, encoding="utf-8", newline="") as arquivo:
        return sum(1 for _ in csv.DictReader(arquivo))


def contar_relatorio_faturas(caminho: Path) -> dict[str, int] | None:
    if not caminho.exists():
        return None
    abas = pd.read_excel(caminho, sheet_name=["faturas", "pendencias", "anomalias"])
    return {
        "lidas": len(abas["faturas"]),
        "pendentes": len(abas["pendencias"]),
        "com_anomalias": abas["anomalias"]["arquivo"].nunique() if len(abas["anomalias"]) else 0,
    }


def coletar_resumo(pasta_saida: Path) -> dict[str, object]:
    resumo: dict[str, object] = {
        "pagamentos": contar_coluna_csv(pasta_saida / "lote_resultado.csv", "status"),
        "erp": contar_coluna_csv(pasta_saida / "lancamentos_erp.csv", "status"),
        "portal": contar_coluna_csv(pasta_saida / "portal_aprovacoes.csv", "status"),
        "catalogo": contar_linhas_csv(pasta_saida / "catalogo.csv"),
    }
    try:
        resumo["faturas"] = contar_relatorio_faturas(pasta_saida / NOME_ANEXO)
    except (OSError, ValueError, KeyError) as erro:
        logger.warning("Nao foi possivel ler %s: %s", NOME_ANEXO, erro)
        resumo["faturas"] = None
    return resumo

def _linhas_contagem(contagem: dict[str, int] | None) -> list[str]:
    if contagem is None:
        return [f"  ({NAO_EXECUTADO})"]
    if not contagem:
        return ["  (nenhum registro)"]
    return [f"  {status:<20} {qtd}" for status, qtd in sorted(contagem.items())]


def montar_corpo(resumo: dict[str, object], quando: datetime) -> str:
    erp = resumo["erp"]
    portal = resumo["portal"]
    faturas = resumo["faturas"]
    catalogo = resumo["catalogo"]

    linhas = [
        "Ola,",
        "",
        f"Segue em anexo o resumo da execucao do robo de Contas a Pagar em {quando:%d/%m/%Y %H:%M}.",
        "",
        "PAGAMENTOS DOS LOTES (por status)",
        *_linhas_contagem(resumo["pagamentos"]),
        "",
        "FATURAS (PDF)",
    ]
    if faturas is None:
        linhas.append(f"  ({NAO_EXECUTADO})")
    else:
        linhas += [
            f"  Lidas                {faturas['lidas']}",
            f"  Pendentes            {faturas['pendentes']}",
            f"  Com anomalias        {faturas['com_anomalias']}",
        ]

    linhas += ["", "LANCAMENTOS NO ERP"]
    if erp is None:
        linhas.append(f"  ({NAO_EXECUTADO})")
    else:
        lancadas = erp.get("LANCADO", 0) + erp.get("JA_LANCADO", 0)
        linhas.append(f"  Faturas lancadas     {lancadas}")
        linhas += _linhas_contagem(erp)

    linhas += ["", "PORTAL DE FORNECEDORES"]
    if portal is None:
        linhas.append(f"  ({NAO_EXECUTADO})")
    else:
        linhas.append(f"  Aprovacoes           {portal.get('APROVADA', 0)}")
        linhas += _linhas_contagem(portal)

    linhas += [
        "",
        "CATALOGO DE PRECOS",
        f"  Produtos             {catalogo if catalogo is not None else NAO_EXECUTADO}",
        "",
        f"O relatorio de faturas segue em anexo ({NOME_ANEXO}).",
        "Itens em AUDITORIA, AGUARDANDO_HUMANO, pendencias e anomalias precisam de analise humana.",
        "",
        "Mensagem automatica do robo de Contas a Pagar - ContaFacil BPO.",
    ]
    return "\n".join(linhas)


def montar_mensagem(cfg: ConfigSmtp, corpo: str, anexo: Path | None, quando: datetime) -> EmailMessage:
    mensagem = EmailMessage()
    mensagem["From"] = cfg.remetente
    mensagem["To"] = cfg.destinatario
    mensagem["Subject"] = f"{ASSUNTO_BASE} - {quando:%d/%m/%Y %H:%M}"
    mensagem.set_content(corpo)
    if anexo is not None:
        mensagem.add_attachment(anexo.read_bytes(), maintype=TIPO_XLSX[0],
                                subtype=TIPO_XLSX[1], filename=anexo.name)
    return mensagem


def enviar(cfg: ConfigSmtp, mensagem: EmailMessage) -> None:
    """Envia pelo SMTP configurado. Levanta smtplib.SMTPException/OSError em falha."""
    with smtplib.SMTP(cfg.host, cfg.porta, timeout=cfg.timeout) as servidor:
        servidor.ehlo()
        if cfg.usar_tls:
            servidor.starttls()
            servidor.ehlo()
        if cfg.usuario and cfg.senha:
            servidor.login(cfg.usuario, cfg.senha)
        servidor.send_message(mensagem)


def executar(cfg: ConfigSmtp, pasta_saida: Path) -> bool:
    """Ponto de entrada do comando 'email'. True se o e-mail foi enviado com o anexo."""
    if not cfg.remetente or not cfg.destinatario:
        logger.error("EMAIL_REMETENTE e EMAIL_DESTINATARIO precisam estar configurados")
        return False

    quando = datetime.now()
    resumo = coletar_resumo(pasta_saida)
    corpo = montar_corpo(resumo, quando)

    anexo = pasta_saida / NOME_ANEXO
    if not anexo.exists():
        logger.error("Anexo %s nao encontrado (rode o comando 'faturas'); e-mail enviado sem anexo", anexo.name)
        anexo = None

    try:
        enviar(cfg, montar_mensagem(cfg, corpo, anexo, quando))
    except (smtplib.SMTPException, OSError) as erro:
        logger.error("Falha ao enviar e-mail via %s:%s: %s", cfg.host, cfg.porta, erro)
        return False

    logger.info("E-mail de resumo enviado para %s (anexo: %s)",
                mascarar_email(cfg.destinatario), anexo.name if anexo else "nenhum")
    return anexo is not None

