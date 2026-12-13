"""Testes das regras de negocio do lote (aula 04).
Rodar de dentro de robo/:  python -m pytest -v
"""

import pytest

from modules.lote import (
    APROVADO,
    AUDITORIA,
    ERRO_CRITICO,
    NAO_PROCESSADO,
    REJEITADO_CADASTRO,
    decidir_status,
    formatar_cnpj,
    normalizar_data,
    normalizar_valor,
    processar_lote,
    validar_cnpj,
)

LIMITE = 10000.00
LIMITE_MKT = 5000.00


@pytest.mark.parametrize("entrada, esperado", [
    ("1.250,00", 1250.00),          
    ("  830.40 ", 830.40),          
    ("R$ 12.500,00", 12500.00),    
    ("450,9", 450.90),            
    ("10000.00", 10000.00),
    ("R$ 10.000,01", 10000.01),
    ("-50,00", -50.00),             
    ("0,00", 0.0),
])
def test_normalizar_valor_validos(entrada, esperado):
    assert normalizar_valor(entrada) == pytest.approx(esperado)


@pytest.mark.parametrize("entrada", ["", "   ", "abc", "R$", "12,34,56", None])
def test_normalizar_valor_invalidos(entrada):
    assert normalizar_valor(entrada) is None


@pytest.mark.parametrize("cnpj", [
    "11.222.333/0001-81",           
    "22333444000181",               
    " 44.555.666/0001-81 ",         
    "88.999.000/0001-98",
])
def test_validar_cnpj_validos(cnpj):
    assert validar_cnpj(cnpj) is True


@pytest.mark.parametrize("cnpj", [
    "11.222.333/0001-00",           
    "11.222.333/0001-82",          
    "11.222.333/0001-91",           
    "12.345.678/0001",            
    "112223330001811",             
    "11111111111111",              
    "11.222.333/0001-8A",           
    "",
    None,
])
def test_validar_cnpj_invalidos(cnpj):
    assert validar_cnpj(cnpj) is False


def test_formatar_cnpj():
    assert formatar_cnpj("11222333000181") == "11.222.333/0001-81"


@pytest.mark.parametrize("entrada, esperado", [
    ("05/12/2026", "05/12/2026"),
    ("2026-12-06", "06/12/2026"),
    (" 2026-12-11 ", "11/12/2026"),
])
def test_normalizar_data_validas(entrada, esperado):
    assert normalizar_data(entrada) == esperado


@pytest.mark.parametrize("entrada", ["31/02/2026", "2026/12/06", "12-06-2026", "abc", "", None])
def test_normalizar_data_invalidas(entrada):
    assert normalizar_data(entrada) is None

def test_status_valor_invalido_e_erro_critico():
    assert decidir_status(None, True, "Tecnologia", LIMITE, LIMITE_MKT) == ERRO_CRITICO


@pytest.mark.parametrize("valor", [0.0, -50.0])
def test_status_valor_zero_ou_negativo_e_erro_critico(valor):
    assert decidir_status(valor, True, "Tecnologia", LIMITE, LIMITE_MKT) == ERRO_CRITICO


def test_status_valor_vem_antes_do_cnpj():
    assert decidir_status(-1.0, False, None, LIMITE, LIMITE_MKT) == ERRO_CRITICO


def test_status_cnpj_invalido_e_rejeitado():
    assert decidir_status(980.0, False, None, LIMITE, LIMITE_MKT) == REJEITADO_CADASTRO


def test_status_cnpj_vem_antes_da_alcada():
    assert decidir_status(50000.0, False, None, LIMITE, LIMITE_MKT) == REJEITADO_CADASTRO


def test_status_acima_da_alcada_e_auditoria():
    assert decidir_status(10000.01, True, "Tecnologia", LIMITE, LIMITE_MKT) == AUDITORIA


def test_status_igual_a_alcada_e_aprovado():
    assert decidir_status(10000.00, True, "Tecnologia", LIMITE, LIMITE_MKT) == APROVADO


def test_status_muda_com_outro_limite_de_alcada():
    assert decidir_status(9000.0, True, "Tecnologia", 10000.0, LIMITE_MKT) == APROVADO
    assert decidir_status(9000.0, True, "Tecnologia", 8000.0, LIMITE_MKT) == AUDITORIA


def test_status_marketing_acima_do_limite_e_auditoria():
    assert decidir_status(5000.01, True, "Marketing", LIMITE, LIMITE_MKT) == AUDITORIA


def test_status_marketing_no_limite_e_aprovado():
    assert decidir_status(5000.00, True, "Marketing", LIMITE, LIMITE_MKT) == APROVADO


def test_status_marketing_respeita_limite_configurado():
    assert decidir_status(3000.0, True, "Marketing", LIMITE, 2000.0) == AUDITORIA


def test_status_outra_categoria_nao_usa_limite_marketing():
    assert decidir_status(7000.0, True, "Logistica", LIMITE, LIMITE_MKT) == APROVADO


def test_status_fornecedor_fora_do_cadastro_nao_usa_regra_marketing():
    assert decidir_status(7000.0, True, None, LIMITE, LIMITE_MKT) == APROVADO


def test_status_aprovado():
    assert decidir_status(1250.0, True, "Tecnologia", LIMITE, LIMITE_MKT) == APROVADO


CATEGORIAS = {"11222333000181": "Tecnologia", "55666777000181": "Marketing"}


def linha(id_pag, cnpj, valor, venc="05/12/2026"):
    return {"id_pagamento": id_pag, "cnpj_fornecedor": cnpj, "valor": valor, "vencimento": venc}


def status_de(registros):
    return [r["status"] for r in registros]


def test_lote_erro_critico_interrompe_com_break():
    linhas = [
        linha("PG-1", "11.222.333/0001-81", "100,00"),
        linha("PG-2", "11.222.333/0001-81", "-50,00"),   # ERRO_CRITICO
        linha("PG-3", "11.222.333/0001-81", "200,00"),
        linha("PG-4", "11.222.333/0001-81", "300,00"),
    ]
    resultado = processar_lote("lote_x", linhas, CATEGORIAS, LIMITE, LIMITE_MKT)
    assert status_de(resultado) == [APROVADO, ERRO_CRITICO, NAO_PROCESSADO, NAO_PROCESSADO]
    assert [r["id_pagamento"] for r in resultado] == ["PG-1", "PG-2", "PG-3", "PG-4"]


def test_lote_valor_vazio_tambem_interrompe():
    linhas = [linha("PG-1", "11.222.333/0001-81", ""), linha("PG-2", "11.222.333/0001-81", "10,00")]
    resultado = processar_lote("lote_x", linhas, CATEGORIAS, LIMITE, LIMITE_MKT)
    assert status_de(resultado) == [ERRO_CRITICO, NAO_PROCESSADO]
    assert resultado[0]["cnpj"] == resultado[0]["valor"] == resultado[0]["vencimento"] == ""


def test_lote_continue_nao_interrompe():
    linhas = [
        linha("PG-1", "11.222.333/0001-00", "100,00"),   # REJEITADO -> continue
        linha("PG-2", "11.222.333/0001-81", "20000,00"), # AUDITORIA -> continue
        linha("PG-3", "55666777000181", "6.000,00"),     # Marketing > 5000
        linha("PG-4", "11.222.333/0001-81", "100,00"),
    ]
    resultado = processar_lote("lote_x", linhas, CATEGORIAS, LIMITE, LIMITE_MKT)
    assert status_de(resultado) == [REJEITADO_CADASTRO, AUDITORIA, AUDITORIA, APROVADO]


def test_lote_formata_saida():
    linhas = [
        linha("PG-1", " 22333444000181 ", "  830.40 ", "2026-12-06"),
        linha("PG-2", " 11.222.333/0001-00 ", "300,00"),
    ]
    aprovado, rejeitado = processar_lote("lote_01", linhas, {}, LIMITE, LIMITE_MKT)
    assert aprovado == {"lote": "lote_01", "id_pagamento": "PG-1", "cnpj": "22.333.444/0001-81",
                        "valor": "830.40", "vencimento": "06/12/2026", "status": APROVADO}
    assert rejeitado["cnpj"] == "11.222.333/0001-00"
    assert rejeitado["valor"] == "300.00"