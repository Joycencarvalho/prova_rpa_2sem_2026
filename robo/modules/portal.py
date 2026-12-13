"""Portal de Fornecedores com Selenium (aulas 08 e 09).
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, quote, urljoin, urlparse

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from modules.estado import Estado
from modules.lote import normalizar_data, normalizar_valor

logger = logging.getLogger(__name__)

ETAPA = "portal"
APROVADA = "APROVADA"
AGUARDANDO_HUMANO = "AGUARDANDO_HUMANO"
FALHA = "FALHA"

COLUNAS_PENDENCIAS = ["numero", "fornecedor", "cnpj", "categoria", "valor", "vencimento"]
COLUNAS_APROVACOES = ["numero", "centro_custo", "status", "protocolo"]

CENTROS_CUSTO = {
    "Tecnologia": "CC-100",
    "Limpeza": "CC-200",
    "Logistica": "CC-300",
    "Escritorio": "CC-400",
    "Marketing": "CC-500",
}

CSS_USUARIO = "#form-login input#usuario"
CSS_SENHA = "#form-login input#senha"
XPATH_ENTRAR = "//form[@id='form-login']//button[@type='submit']"
CSS_MENSAGEM_LOGIN = "p#mensagem"
CSS_CONTEUDO = "div#conteudo"
CSS_CARREGANDO = "div#carregando"
XPATH_TBODY = "//table[@id='tabela-faturas']/tbody"
XPATH_LINHAS = "//table[@id='tabela-faturas']/tbody/tr"
XPATH_PROXIMA = "//button[@id='proxima']"
CSS_SELECT_CC = "select#centro-custo"
CSS_IFRAME_OBS = "iframe#frame-observacao"
CSS_TEXTAREA_OBS = "textarea#observacao"
XPATH_BOTAO_APROVAR = "//button[@id='aprovar' and normalize-space()='Aprovar fatura']"
CSS_LINK_COMPROVANTE = "#resultado a#link-comprovante"
CSS_ERRO_APROVACAO = "#resultado #erro-aprovacao"
XPATH_PROTOCOLO = "//div[@id='comprovante']//strong[@id='protocolo']"


class PortalError(Exception):
    """Falha que impede o comando (login recusado, portal fora do ar...)."""


@dataclass
class ConfigPortal:
    url_login: str
    usuario: str
    senha: str
    ra: str
    limite_alcada: float
    navegador: str = "chrome"
    headless: bool = False
    timeout: float = 15.0

def centro_de_custo(categoria: str) -> str | None:
    return CENTROS_CUSTO.get((categoria or "").strip())


def protocolo_do_link(href: str) -> str:
    """'comprovante.html?protocolo=PRT-1A2B' -> 'PRT-1A2B'."""
    return parse_qs(urlparse(href).query).get("protocolo", [""])[0]


def texto_observacao(ra: str) -> str:
    return f"Aprovado pelo robo - RA {ra}"

def criar_driver(navegador: str, headless: bool) -> WebDriver:
    """Chrome ou Edge. O Selenium Manager baixa o driver compativel sozinho."""
    if navegador == "edge":
        opcoes = webdriver.EdgeOptions()
    else:
        opcoes = webdriver.ChromeOptions()
    if headless:
        opcoes.add_argument("--headless=new")
    opcoes.add_argument("--window-size=1280,900")
    driver = webdriver.Edge(options=opcoes) if navegador == "edge" else webdriver.Chrome(options=opcoes)
    driver.implicitly_wait(0)  # toda espera e explicita (WebDriverWait)
    return driver


def login(driver: WebDriver, espera: WebDriverWait, cfg: ConfigPortal) -> None:
    driver.get(cfg.url_login)
    campo_usuario = espera.until(EC.element_to_be_clickable((By.CSS_SELECTOR, CSS_USUARIO)))
    campo_usuario.clear()
    campo_usuario.send_keys(cfg.usuario)
    campo_senha = driver.find_element(By.CSS_SELECTOR, CSS_SENHA)
    campo_senha.clear()
    campo_senha.send_keys(cfg.senha)
    driver.find_element(By.XPATH, XPATH_ENTRAR).click()

    espera.until(EC.any_of(
        EC.url_contains("faturas.html"),
        EC.text_to_be_present_in_element((By.CSS_SELECTOR, CSS_MENSAGEM_LOGIN), "invalidos"),
    ))
    if "faturas.html" not in driver.current_url:
        raise PortalError("login recusado (usuario ou senha invalidos)")
    logger.info("Login no portal realizado")


def esperar_tabela(espera: WebDriverWait) -> None:
    espera.until(EC.visibility_of_element_located((By.CSS_SELECTOR, CSS_CONTEUDO)))
    espera.until(EC.invisibility_of_element_located((By.CSS_SELECTOR, CSS_CARREGANDO)))


def ler_linhas(driver: WebDriver) -> list[dict[str, str]]:
    pendencias = []
    for linha in driver.find_elements(By.XPATH, XPATH_LINHAS):
        texto = {campo: linha.find_element(By.CSS_SELECTOR, f"td.{campo}").text.strip()
                 for campo in COLUNAS_PENDENCIAS}
        valor = normalizar_valor(texto["valor"])
        pendencias.append({
            **texto,
            "valor": f"{valor:.2f}" if valor is not None else texto["valor"],
            "vencimento": normalizar_data(texto["vencimento"]) or texto["vencimento"],
        })
    return pendencias


def extrair_pendencias(driver: WebDriver, espera: WebDriverWait) -> list[dict[str, str]]:
    """Le todas as paginas clicando em 'Proxima' ate o botao ficar desabilitado."""
    todas: list[dict[str, str]] = []
    pagina = 1
    esperar_tabela(espera)
    while True:
        encontradas = ler_linhas(driver)
        todas.extend(encontradas)
        logger.info("Portal pagina %d: %d faturas pendentes", pagina, len(encontradas))

        botao = driver.find_element(By.XPATH, XPATH_PROXIMA)
        if not botao.is_enabled():
            break
        tbody_antigo = driver.find_element(By.XPATH, XPATH_TBODY)
        botao.click()
        espera.until(EC.staleness_of(tbody_antigo))  # a tabela foi substituida
        esperar_tabela(espera)
        pagina += 1
    return todas

def selecionar_centro_custo(driver: WebDriver, espera: WebDriverWait, categoria: str) -> str:
    """Escolhe o centro de custo com a classe Select. Devolve o codigo escolhido."""
    elemento = espera.until(EC.element_to_be_clickable((By.CSS_SELECTOR, CSS_SELECT_CC)))
    select = Select(elemento)

    codigo = None
    for opcao in select.options:
        valor = opcao.get_attribute("value")
        if valor and opcao.text.strip().lower().endswith(categoria.strip().lower()):
            codigo = valor
            break
    codigo = codigo or centro_de_custo(categoria)
    if not codigo:
        raise PortalError(f"categoria sem centro de custo: {categoria}")

    select.select_by_value(codigo)
    return codigo


def preencher_observacao(driver: WebDriver, espera: WebDriverWait, texto: str) -> None:
    espera.until(EC.frame_to_be_available_and_switch_to_it((By.CSS_SELECTOR, CSS_IFRAME_OBS)))
    try:
        campo = espera.until(EC.element_to_be_clickable((By.CSS_SELECTOR, CSS_TEXTAREA_OBS)))
        campo.clear()
        campo.send_keys(texto)
    finally:
        driver.switch_to.default_content()


def confirmar(driver: WebDriver, espera: WebDriverWait) -> None:
    alerta = espera.until(EC.alert_is_present())
    mensagem = alerta.text
    alerta.accept()
    if not mensagem.lower().startswith("confirma"):
        raise PortalError(f"portal recusou o formulario: {mensagem}")


def ler_comprovante(driver: WebDriver, espera: WebDriverWait, link) -> str:
    aba_original = driver.current_window_handle
    abas_antes = set(driver.window_handles)
    link.click()
    espera.until(EC.number_of_windows_to_be(len(abas_antes) + 1))
    nova_aba = (set(driver.window_handles) - abas_antes).pop()
    driver.switch_to.window(nova_aba)
    try:
        protocolo = espera.until(EC.visibility_of_element_located((By.XPATH, XPATH_PROTOCOLO))).text.strip()
    finally:
        driver.close()
        driver.switch_to.window(aba_original)
    return protocolo


def aprovar_fatura(driver: WebDriver, espera: WebDriverWait, cfg: ConfigPortal,
                   estado: Estado, pendencia: dict[str, str]) -> dict[str, str]:
    numero = pendencia["numero"]
    url = urljoin(cfg.url_login, f"aprovar.html?numero={quote(numero)}")
    driver.get(url)

    codigo = selecionar_centro_custo(driver, espera, pendencia["categoria"])
    preencher_observacao(driver, espera, texto_observacao(cfg.ra))
    driver.find_element(By.XPATH, XPATH_BOTAO_APROVAR).click()
    confirmar(driver, espera)

    resultado = espera.until(EC.any_of(
        EC.visibility_of_element_located((By.CSS_SELECTOR, CSS_LINK_COMPROVANTE)),
        EC.visibility_of_element_located((By.CSS_SELECTOR, CSS_ERRO_APROVACAO)),
    ))
    if resultado.get_attribute("id") == "erro-aprovacao":
        logger.warning("%s: portal recusou a aprovacao (%s) -> AGUARDANDO_HUMANO", numero, resultado.text)
        return {"numero": numero, "centro_custo": "", "status": AGUARDANDO_HUMANO, "protocolo": ""}

    protocolo_link = protocolo_do_link(resultado.get_attribute("href") or "")
    estado.marcar(ETAPA, numero, {"status": APROVADA, "centro_custo": codigo, "protocolo": protocolo_link})

    protocolo = ler_comprovante(driver, espera, resultado)
    if protocolo != protocolo_link:
        estado.marcar(ETAPA, numero, {"status": APROVADA, "centro_custo": codigo, "protocolo": protocolo})
    logger.info("%s: APROVADA em %s, protocolo %s", numero, codigo, protocolo)
    return {"numero": numero, "centro_custo": codigo, "status": APROVADA, "protocolo": protocolo}


def processar_aprovacoes(driver: WebDriver, espera: WebDriverWait, cfg: ConfigPortal,
                         estado: Estado, pendencias: list[dict[str, str]]) -> list[dict[str, str]]:
    resultados = []
    for pendencia in pendencias:
        numero = pendencia["numero"]
        anterior = estado.obter(ETAPA, numero)
        if anterior and anterior.get("status") == APROVADA:
            logger.info("%s: ja aprovada em execucao anterior, nao aprova de novo", numero)
            resultados.append({"numero": numero, "centro_custo": anterior.get("centro_custo", ""),
                               "status": APROVADA, "protocolo": anterior.get("protocolo", "")})
            continue

        valor = normalizar_valor(pendencia["valor"])
        if valor is None or valor > cfg.limite_alcada:
            logger.warning("%s: valor %s acima da alcada %.2f -> AGUARDANDO_HUMANO",
                           numero, pendencia["valor"], cfg.limite_alcada)
            resultados.append({"numero": numero, "centro_custo": "", "status": AGUARDANDO_HUMANO, "protocolo": ""})
            continue

        try:
            resultados.append(aprovar_fatura(driver, espera, cfg, estado, pendencia))
        except (TimeoutException, WebDriverException, PortalError) as erro:
            logger.error("%s: falha na aprovacao (%s: %s)", numero, type(erro).__name__,
                         str(erro).splitlines()[0] if str(erro) else "")
            resultados.append({"numero": numero, "centro_custo": "", "status": FALHA, "protocolo": ""})
            voltar_ao_estado_limpo(driver)
    return resultados


def voltar_ao_estado_limpo(driver: WebDriver) -> None:
    try:
        driver.switch_to.alert.dismiss()
    except WebDriverException:
        pass
    try:
        abas = driver.window_handles
        for aba in abas[1:]:
            driver.switch_to.window(aba)
            driver.close()
        driver.switch_to.window(abas[0])
        driver.switch_to.default_content()
    except WebDriverException:
        pass

def gravar_csv(linhas: list[dict], colunas: list[str], caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=colunas)
        escritor.writeheader()
        escritor.writerows(linhas)
    logger.info("Gravado %s (%d linhas)", caminho, len(linhas))


def executar(cfg: ConfigPortal, caminho_estado: Path, pasta_saida: Path) -> dict[str, int]:
    """Ponto de entrada do comando 'portal'. Devolve a contagem por status."""
    estado = Estado(caminho_estado)
    driver = None
    try:
        driver = criar_driver(cfg.navegador, cfg.headless)
        espera = WebDriverWait(driver, cfg.timeout)

        login(driver, espera, cfg)
        pendencias = extrair_pendencias(driver, espera)
        gravar_csv(pendencias, COLUNAS_PENDENCIAS, pasta_saida / "portal_pendencias.csv")

        aprovacoes = processar_aprovacoes(driver, espera, cfg, estado, pendencias)
        gravar_csv(aprovacoes, COLUNAS_APROVACOES, pasta_saida / "portal_aprovacoes.csv")
    except (TimeoutException, WebDriverException, PortalError) as erro:
        mensagem = str(erro).splitlines()[0] if str(erro) else type(erro).__name__
        logger.error("Falha no portal: %s: %s", type(erro).__name__, mensagem)
        return {}
    finally:
        if driver is not None:
            driver.quit()
            logger.info("Navegador encerrado")

    contagem: dict[str, int] = {}
    for item in aprovacoes:
        contagem[item["status"]] = contagem.get(item["status"], 0) + 1
    logger.info("Portal: %d pendencias, aprovacoes %s", len(pendencias), contagem)
    return contagem