"""Robo de Contas a Pagar da ContaFacil BPO - ponto de entrada.

Uso:
    python main.py                      # menu interativo
    python main.py <comando>            # execucao nao supervisionada
    python main.py tudo --limpar-estado # apaga o estado antes de executar
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from typing import Callable

from config import Config, ConfigError, carregar_config, descrever_config, faltando
from modules import catalogo, envio_email, erp, faturas, lote, portal
from modules.log import configurar_logs

logger = logging.getLogger("main")

Acao = Callable[[Config], bool]

SAIDA_OK = 0
SAIDA_FALHA = 1
SAIDA_INTERROMPIDO = 130

def cmd_config(cfg: Config) -> bool:
    print("\nConfiguracao carregada:")
    for linha in descrever_config(cfg):
        print("  " + linha)
    return True


def cmd_lote(cfg: Config) -> bool:
    registros = lote.executar(
        pasta_lotes=cfg.lotes_dir,
        caminho_fornecedores=cfg.fornecedores_xlsx,
        caminho_saida=cfg.saida_dir / "lote_resultado.csv",
        limite_alcada=cfg.limite_alcada,
        limite_marketing=cfg.limite_marketing,
    )
    contagem = lote.contar_por_status(registros)
    logger.info("Lote concluido: %d registros %s", len(registros), contagem)
    return len(registros) > 0


def cmd_catalogo(cfg: Config) -> bool:
    produtos = catalogo.executar(
        url_catalogo=cfg.catalogo_url,
        user_agent=cfg.user_agent,
        timeout=cfg.timeout_segundos,
        caminho_saida=cfg.saida_dir / "catalogo.csv",
    )
    promocoes = sum(1 for p in produtos if p["em_promocao"] == "sim")
    logger.info("Catalogo concluido: %d produtos (%d em promocao)", len(produtos), promocoes)
    return len(produtos) > 0


def cmd_faturas(cfg: Config) -> bool:
    contagem = faturas.executar(
        pasta_faturas=cfg.faturas_dir,
        caminho_fornecedores=cfg.fornecedores_xlsx,
        api_base_url=cfg.api_base_url,
        timeout=cfg.timeout_segundos,
        limite_alcada=cfg.limite_alcada,
        caminho_saida=cfg.saida_dir / "relatorio_faturas.xlsx",
    )
    return contagem["faturas"] > 0


def cmd_erp(cfg: Config) -> bool:
    contagem = erp.executar(
        caminho_relatorio=cfg.saida_dir / "relatorio_faturas.xlsx",
        api_base_url=cfg.api_base_url,
        token=cfg.erp_token,
        timeout=cfg.timeout_segundos,
        max_retries=cfg.max_retries,
        caminho_estado=cfg.estado_dir / "estado.json",
        caminho_saida=cfg.saida_dir / "lancamentos_erp.csv",
    )
    return bool(contagem) and contagem.get(erp.FALHA, 0) == 0


def cmd_portal(cfg: Config) -> bool:
    ausentes = faltando(cfg, "portal_usuario", "portal_senha", "ra")
    if ausentes:
        logger.error("Configuracao incompleta para o portal: %s", ", ".join(ausentes))
        return False
    contagem = portal.executar(
        cfg=portal.ConfigPortal(
            url_login=cfg.portal_url,
            usuario=cfg.portal_usuario,
            senha=cfg.portal_senha,
            ra=cfg.ra,
            limite_alcada=cfg.limite_alcada,
            navegador=cfg.navegador,
            headless=cfg.headless,
            timeout=max(cfg.timeout_segundos, 15.0),
        ),
        caminho_estado=cfg.estado_dir / "estado.json",
        pasta_saida=cfg.saida_dir,
    )
    return bool(contagem) and contagem.get(portal.FALHA, 0) == 0


def cmd_email(cfg: Config) -> bool:
    return envio_email.executar(
        cfg=envio_email.ConfigSmtp(
            host=cfg.smtp_host,
            porta=cfg.smtp_porta,
            usar_tls=cfg.smtp_usar_tls,
            usuario=cfg.smtp_usuario,
            senha=cfg.smtp_senha,
            remetente=cfg.email_remetente,
            destinatario=cfg.email_destinatario,
            timeout=cfg.timeout_segundos,
        ),
        pasta_saida=cfg.saida_dir,
    )


def cmd_desktop(cfg: Config) -> bool:
    
    from modules import desktop

    resultado = desktop.executar(
        caminho_lote=cfg.saida_dir / "lote_resultado.csv",
        pasta_evidencias=cfg.saida_dir / "evidencias",
        caminho_estado=cfg.estado_dir / "estado.json",
    )
    return bool(resultado) and resultado["falhas"] == 0


def nao_implementado(nome: str) -> Acao:
    """Comando provisorio, substituido quando o modulo for criado."""
    def acao(cfg: Config) -> bool:
        logger.warning("Comando '%s' ainda nao implementado", nome)
        return False
    return acao

COMANDOS: dict[str, tuple[str, Acao]] = {
    "config":   ("Mostrar configuracao", cmd_config),
    "lote":     ("Processar lotes de pagamento", cmd_lote),
    "desktop":  ("Lancar pagamentos aprovados no ERP desktop", cmd_desktop),
    "catalogo": ("Raspar catalogo de precos", cmd_catalogo),
    "faturas":  ("Ler PDFs e gerar relatorio Excel", cmd_faturas),
    "erp":      ("Lancar faturas na API do ERP", cmd_erp),
    "portal":   ("Extrair pendencias e aprovar faturas no portal", cmd_portal),
    "email":    ("Enviar resumo por e-mail", cmd_email),
    "tudo":     ("Executar tudo (lote, catalogo, faturas, erp, portal, email)",
                 lambda cfg: executar_tudo(cfg)),
}

SEQUENCIA_TUDO = ["lote", "catalogo", "faturas", "erp", "portal", "email"]

def executar_comando(nome: str, cfg: Config) -> bool:
    _, acao = COMANDOS[nome]
    logger.info("=== Inicio do comando '%s' ===", nome)
    try:
        sucesso = acao(cfg)
    except Exception as erro:
        logger.error("Comando '%s' falhou: %s: %s", nome, type(erro).__name__, erro)
        logger.debug("Detalhes da falha em '%s'", nome, exc_info=True)  # so no arquivo
        sucesso = False
    logger.info("=== Fim do comando '%s': %s ===", nome, "SUCESSO" if sucesso else "FALHA")
    return sucesso


def executar_tudo(cfg: Config) -> bool:
    resultados = {nome: executar_comando(nome, cfg) for nome in SEQUENCIA_TUDO}
    for nome, ok in resultados.items():
        logger.info("Resumo 'tudo': %-9s %s", nome, "OK" if ok else "FALHA")
    return all(resultados.values())


def limpar_estado(cfg: Config) -> None:
    if cfg.estado_dir.exists():
        shutil.rmtree(cfg.estado_dir)
        logger.info("Estado apagado: %s", cfg.estado_dir)
    else:
        logger.info("Nenhum estado para apagar em %s", cfg.estado_dir)


def menu(cfg: Config) -> int:
    nomes = list(COMANDOS)
    while True:
        print(f"\n===== {cfg.bot_name} - Contas a Pagar =====")
        for numero, nome in enumerate(nomes, start=1):
            print(f"  {numero} - {COMANDOS[nome][0]} [{nome}]")
        print("  0 - Sair")

        escolha = input("Escolha uma opcao: ").strip().lower()
        if escolha == "0":
            print("Encerrando.")
            return SAIDA_OK
        if escolha.isdigit() and 1 <= int(escolha) <= len(nomes):
            nome = nomes[int(escolha) - 1]
        elif escolha in COMANDOS:
            nome = escolha
        else:
            print("Opcao invalida, tente novamente.")
            continue

        ok = executar_comando(nome, cfg)
        print(f"\n>> '{nome}' terminou com {'SUCESSO' if ok else 'FALHA'}.")


def ler_argumentos(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Robo de Contas a Pagar - ContaFacil BPO")
    parser.add_argument("comando", nargs="?", choices=list(COMANDOS),
                        help="comando a executar (sem comando: menu interativo)")
    parser.add_argument("--limpar-estado", action="store_true",
                        help="apaga robo/estado/ antes de executar")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = ler_argumentos(sys.argv[1:] if argv is None else argv)

    try:
        cfg = carregar_config()
    except ConfigError as erro:
        print(f"Erro de configuracao: {erro}", file=sys.stderr)
        return SAIDA_FALHA

    configurar_logs(cfg.logs_dir)
    logger.info("%s iniciado (modo producao: %s)", cfg.bot_name, cfg.modo_producao)

    try:
        if args.limpar_estado:
            limpar_estado(cfg)
        if args.comando is None:
            return menu(cfg)
        return SAIDA_OK if executar_comando(args.comando, cfg) else SAIDA_FALHA
    except KeyboardInterrupt:
        logger.warning("Execucao interrompida pelo usuario (Ctrl+C)")
        return SAIDA_INTERROMPIDO
    except EOFError:  # entrada fechada durante o menu
        return SAIDA_OK
    except Exception as erro:  # ultima barreira: nunca mostrar traceback
        logger.critical("Erro inesperado: %s: %s", type(erro).__name__, erro)
        logger.debug("Detalhes do erro inesperado", exc_info=True)
        return SAIDA_FALHA


if __name__ == "__main__":
    sys.exit(main())
    