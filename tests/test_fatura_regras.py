from datetime import date
from unittest.mock import patch
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ajuste os imports conforme a estrutura exata das suas pastas
from database.models import Base, CartaoCredito, FaturaMensal, Transacao
from database.crud import (
    _resolver_mes_ano_fechamento_cartao,
    pagar_fatura_mensal,
    reabrir_fatura_mensal,
)
# Se _filtrar_lancamentos_gerais estiver no DashboardController, importe-o aqui:
# from controllers.dashboard_controller import DashboardController


@pytest.fixture
def db_session():
    """Cria um banco SQLite em memória limpo para cada teste."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    # Injeta a sessão de teste no lugar de obter_sessao do crud.py
    with patch("database.crud.obter_sessao") as mock_obter_sessao:
        mock_obter_sessao.return_value.__enter__.return_value = session
        yield session

    session.close()


def test_resolver_mes_ano_fechamento_cartao():
    """Valida a regra do mês anterior e a virada de Janeiro para Dezembro."""
    cartao_mock = CartaoCredito(nome="Nubank", dia_fechamento=25, dia_vencimento=5, perfil_id=1)

    # Mês comum: Setembro (9) -> Agosto (8) do mesmo ano
    assert _resolver_mes_ano_fechamento_cartao(cartao_mock, 9, 2026) == (8, 2026)

    # Virada de ano: Janeiro (1) -> Dezembro (12) do ano anterior
    assert _resolver_mes_ano_fechamento_cartao(cartao_mock, 1, 2026) == (12, 2025)


def test_pagar_fatura_mensal_cria_saida_com_mes_passado(db_session):
    """Valida o pagamento da fatura, conversão de crédito para PIX e nomenclatura."""
    cartao = CartaoCredito(id=1, nome="Inter", dia_fechamento=20, dia_vencimento=1, perfil_id=1)
    db_session.add(cartao)
    db_session.commit()

    # Pagando o ciclo de Setembro/2026 passando "Crédito" (deve cair para PIX)
    sucesso = pagar_fatura_mensal(
        cartao_id=1,
        mes=9,
        ano=2026,
        valor_pago=1250.50,
        data_pagamento=date(2026, 9, 1),
        forma_pagamento="Crédito",
    )

    assert sucesso is True

    # 1. Verifica o status na tabela FaturaMensal (mantém referência 9/2026)
    fatura = db_session.query(FaturaMensal).filter_by(cartao_id=1, mes=9, ano=2026).first()
    assert fatura is not None
    assert fatura.status == "Paga"
    assert fatura.valor_pago == 1250.50

    # 2. Verifica a transação de saída no livro-razão (nomeada como "Fatura Agosto")
    saida = db_session.query(Transacao).filter_by(perfil_id=1, tipo="Saída").first()
    assert saida is not None
    assert saida.descricao == "Fatura Agosto"
    assert saida.valor == 1250.50
    assert saida.forma_pagamento == "PIX"
    assert saida.cartao_id is None
    assert saida.pago is True


def test_reabrir_fatura_mensal_isola_por_ano(db_session):
    """Garante que reabrir a fatura de 2026 não apaga a 'Fatura Agosto' de 2025."""
    cartao = CartaoCredito(id=1, nome="Itaú", dia_fechamento=25, dia_vencimento=5, perfil_id=1)
    db_session.add(cartao)

    # Histórico de 2025 (que deve permanecer intacto)
    transacao_2025 = Transacao(
        descricao="Fatura Agosto",
        valor=900.00,
        tipo="Saída",
        forma_pagamento="PIX",
        data=date(2025, 8, 1),
        perfil_id=1,
        cartao_id=None,
        pago=True,
    )
    db_session.add(transacao_2025)
    db_session.commit()

    # Paga e depois reabre a fatura do ciclo Setembro/2026 ("Fatura Agosto" de 2026)
    pagar_fatura_mensal(
        cartao_id=1,
        mes=9,
        ano=2026,
        valor_pago=1500.00,
        data_pagamento=date(2026, 8, 1),
    )

    reabriu = reabrir_fatura_mensal(cartao_id=1, mes=9, ano=2026)
    assert reabriu is True

    # Fatura volta para Aberta e zerada
    fatura = db_session.query(FaturaMensal).filter_by(cartao_id=1, mes=9, ano=2026).first()
    assert fatura.status == "Aberta"
    assert fatura.valor_pago == 0.0

    # Apenas a transação de 2025 deve restar no banco
    transacoes_restantes = db_session.query(Transacao).filter_by(descricao="Fatura Agosto").all()
    todas = db_session.query(Transacao).all()
    print([(t.id, t.descricao, t.valor, t.data) for t in todas])
    assert len(transacoes_restantes) == 1
    assert transacoes_restantes[0].data.year == 2025
    assert transacoes_restantes[0].valor == 900.00