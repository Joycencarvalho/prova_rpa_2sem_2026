"""Estado de execucao para idempotencia e retomada (aulas 05 e 13).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

logger = logging.getLogger(__name__)


class Estado:
    def __init__(self, caminho: Path) -> None:
        self.caminho = caminho
        self._lock = threading.Lock()
        self._dados: dict[str, dict[str, dict]] = self._carregar()

    def _carregar(self) -> dict[str, dict[str, dict]]:
        if not self.caminho.exists():
            logger.info("Sem estado anterior (%s): execucao do zero", self.caminho)
            return {}
        try:
            with open(self.caminho, encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            if not isinstance(dados, dict):
                raise ValueError("raiz do JSON nao e um objeto")
            logger.info("Estado anterior carregado de %s", self.caminho)
            return dados
        except (OSError, ValueError) as erro:
            copia = self.caminho.with_suffix(".corrompido.json")
            logger.error("estado.json ilegivel (%s); copia salva em %s e estado reiniciado", erro, copia)
            try:
                os.replace(self.caminho, copia)
            except OSError:
                pass
            return {}

    def obter(self, etapa: str, chave: str) -> dict | None:
        with self._lock:
            registro = self._dados.get(etapa, {}).get(chave)
            return dict(registro) if registro else None

    def marcar(self, etapa: str, chave: str, registro: dict) -> None:
        with self._lock:
            self._dados.setdefault(etapa, {})[chave] = registro
            self._gravar()

    def _gravar(self) -> None:
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.caminho.with_suffix(".tmp")
        with open(temporario, "w", encoding="utf-8") as arquivo:
            json.dump(self._dados, arquivo, ensure_ascii=False, indent=2)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(temporario, self.caminho)

        