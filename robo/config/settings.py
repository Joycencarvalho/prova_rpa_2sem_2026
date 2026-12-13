"""Configuracao do robo (aula 01).
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
import os

from dotenv import load_dotenv

RAIZ_ROBO = Path(__file__).resolve().parents[1]   # .../robo
RAIZ_REPO = RAIZ_ROBO.parent                      # raiz do fork

CAMPOS_SECRETOS = {"portal_senha", "erp_token", "smtp_senha"}

VALORES_VERDADEIROS = {"true", "1", "sim", "s", "yes", "y", "on"}
VALORES_FALSOS = {"false", "0", "nao", "não", "n", "no", "off", ""}


class ConfigError(Exception):
    """Erro de configuracao (valor com tipo invalido ou variavel obrigatoria ausente)."""



def para_bool(nome: str, texto: str) -> bool:
    normalizado = texto.strip().lower()
    if normalizado in VALORES_VERDADEIROS:
        return True
    if normalizado in VALORES_FALSOS:
        return False
    raise ConfigError(f"{nome}: '{texto}' nao e um booleano valido (use true/false)")


def para_int(nome: str, texto: str) -> int:
    try:
        return int(texto.strip())
    except ValueError as erro:
        raise ConfigError(f"{nome}: '{texto}' nao e um inteiro valido") from erro


def para_float(nome: str, texto: str) -> float:
    try:
        return float(texto.strip().replace(",", "."))
    except ValueError as erro:
        raise ConfigError(f"{nome}: '{texto}' nao e um numero valido") from erro


def ler_str(nome: str, padrao: str = "") -> str:
    return os.getenv(nome, padrao).strip()


def ler_bool(nome: str, padrao: bool) -> bool:
    valor = os.getenv(nome)
    return padrao if valor is None or not valor.strip() else para_bool(nome, valor)


def ler_int(nome: str, padrao: int) -> int:
    valor = os.getenv(nome)
    return padrao if valor is None or not valor.strip() else para_int(nome, valor)


def ler_float(nome: str, padrao: float) -> float:
    valor = os.getenv(nome)
    return padrao if valor is None or not valor.strip() else para_float(nome, valor)


def ler_caminho(nome: str, padrao: Path) -> Path:
    """Caminhos relativos no .env sao resolvidos a partir da pasta robo/."""
    valor = os.getenv(nome)
    if valor is None or not valor.strip():
        return padrao
    caminho = Path(valor.strip())
    return caminho if caminho.is_absolute() else (RAIZ_ROBO / caminho).resolve()


@dataclass(frozen=True)
class Config:
    # Geral
    bot_name: str
    max_retries: int
    timeout_segundos: float
    modo_producao: bool
    ra: str

    # Regras de negocio
    limite_alcada: float
    limite_marketing: float

    # Portal de Fornecedores
    portal_url: str
    portal_usuario: str
    portal_senha: str
    navegador: str
    headless: bool

    # Catalogo e APIs
    catalogo_url: str
    api_base_url: str
    erp_token: str

    # E-mail
    smtp_host: str
    smtp_porta: int
    smtp_usar_tls: bool
    smtp_usuario: str
    smtp_senha: str
    email_remetente: str
    email_destinatario: str

    # Caminhos
    dados_dir: Path
    saida_dir: Path
    estado_dir: Path

    @property
    def user_agent(self) -> str:
        return f"{self.bot_name}/1.0 (RA {self.ra})"

    @property
    def lotes_dir(self) -> Path:
        return self.dados_dir / "lotes"

    @property
    def faturas_dir(self) -> Path:
        return self.dados_dir / "faturas"

    @property
    def fornecedores_xlsx(self) -> Path:
        return self.dados_dir / "fornecedores.xlsx"

    @property
    def logs_dir(self) -> Path:
        return self.saida_dir / "logs"


def carregar_config(arquivo_env: Path | None = None) -> Config:
    load_dotenv(arquivo_env or RAIZ_ROBO / ".env", override=False)

    return Config(
        bot_name=ler_str("BOT_NAME", "ContaFacilBot"),
        max_retries=ler_int("MAX_RETRIES", 3),
        timeout_segundos=ler_float("TIMEOUT_SEGUNDOS", 10.0),
        modo_producao=ler_bool("MODO_PRODUCAO", False),
        ra=ler_str("RA"),

        limite_alcada=ler_float("LIMITE_ALCADA", 10000.00),
        limite_marketing=ler_float("LIMITE_MARKETING", 5000.00),

        portal_url=ler_str("PORTAL_URL", "http://localhost:8000/portal/login.html"),
        portal_usuario=ler_str("PORTAL_USUARIO"),
        portal_senha=ler_str("PORTAL_SENHA"),
        navegador=ler_str("NAVEGADOR", "chrome").lower(),
        headless=ler_bool("HEADLESS", False),

        catalogo_url=ler_str("CATALOGO_URL", "http://localhost:8000/catalogo/"),
        api_base_url=ler_str("API_BASE_URL", "http://localhost:8000").rstrip("/"),
        erp_token=ler_str("ERP_TOKEN"),

        smtp_host=ler_str("SMTP_HOST", "localhost"),
        smtp_porta=ler_int("SMTP_PORTA", 1025),
        smtp_usar_tls=ler_bool("SMTP_USAR_TLS", False),
        smtp_usuario=ler_str("SMTP_USUARIO"),
        smtp_senha=ler_str("SMTP_SENHA"),
        email_remetente=ler_str("EMAIL_REMETENTE"),
        email_destinatario=ler_str("EMAIL_DESTINATARIO"),

        dados_dir=ler_caminho("DADOS_DIR", RAIZ_REPO / "dados"),
        saida_dir=ler_caminho("SAIDA_DIR", RAIZ_ROBO / "saida"),
        estado_dir=ler_caminho("ESTADO_DIR", RAIZ_ROBO / "estado"),
    )


def faltando(config: Config, *campos: str) -> list[str]:
    return [campo.upper() for campo in campos if not getattr(config, campo)]


def mascarar(nome_campo: str, valor: object) -> object:
    if nome_campo in CAMPOS_SECRETOS and valor:
        return "****"
    return valor


def descrever_config(config: Config) -> list[str]:
    """Linhas 'NOME = valor (tipo)' com segredos mascarados (comando 'config')."""
    linhas = []
    for campo in fields(config):
        valor = getattr(config, campo.name)
        exibido = mascarar(campo.name, valor)
        texto = "(nao definido)" if valor == "" else exibido
        linhas.append(f"{campo.name.upper():<20} = {texto}  {type(valor)}")
    return linhas