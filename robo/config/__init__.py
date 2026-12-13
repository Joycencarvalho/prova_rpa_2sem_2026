"""Pacote de configuracao do robo."""

from config.settings import (
    Config,
    ConfigError,
    carregar_config,
    descrever_config,
    faltando,
)

__all__ = ["Config", "ConfigError", "carregar_config", "descrever_config", "faltando"]