from datetime import date
from unittest.mock import patch
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    ContaRecorrente,
    PagamentoConta,
    Perfil,
    Transacao,
)
from database.crud import (
    alternar_pagamento_conta,
    obter_contas_do_mes,
    remover_conta_recorrente,
    salvar_conta_recorrente,
)


@pytest.fixture
def db_session():
    """Cria um banco SQLite em memória com foreign keys ativas e injeta em obter_sessao."""
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    session.add(Perfil(id=1, nome="Principal"))
    session.commit()

    with patch("database.crud.obter_sessao") as mock_obter_sessao:
        mock_obter_sessao.return_value.__enter__.return_value = session
        yield session

    session.close()


def test_conta_fixa_mensal_e_pagamento_ciclo_completo(db_session):
    """Testa conta fixa sem fim, listagem no mês, pagamento criando saída e estorno."""
    salvar_conta_recorrente(
        descricao="Internet Fibra",
        valor=120.0,
        dia_vencimento=15,
        forma_pagamento="PIX",
        perfil_id=1,
        mes_inicio=10,
        ano_inicio=2026,
        total_parcelas=None,
    )

    # Antes do início (setembro/2026) não deve aparecer
    assert obter_contas_do_mes(perfil_id=1, mes=9, ano=2026) == []

    # Em outubro/2026 deve aparecer como não paga
    contas_out = obter_contas_do_mes(perfil_id=1, mes=10, ano=2026)
    assert len(contas_out) == 1
    conta = contas_out[0]
    assert conta["descricao"] == "Internet Fibra"
    assert conta["valor"] == 120.0
    assert conta["vencimento"] == date(2026, 10, 15)
    assert conta["pago"] is False
    assert conta["numero_parcela"] is None

    # Marca como paga -> cria Transacao de Saída e PagamentoConta
    assert alternar_pagamento_conta(conta_id=conta["id"], mes=10, ano=2026, pago=True) is True

    transacoes = db_session.query(Transacao).all()
    pagamentos = db_session.query(PagamentoConta).all()
    assert len(transacoes) == 1
    assert len(pagamentos) == 1
    assert transacoes[0].descricao == "Internet Fibra"
    assert transacoes[0].valor == 120.0
    assert transacoes[0].tipo == "Saída"
    assert transacoes[0].data == date(2026, 10, 15)
    assert transacoes[0].pago is True

    contas_out_pagas = obter_contas_do_mes(perfil_id=1, mes=10, ano=2026)
    assert contas_out_pagas[0]["pago"] is True
    assert contas_out_pagas[0]["valor_efetivo"] == 120.0

    # Desmarca pagamento -> remove PagamentoConta e a Transacao gerada
    assert alternar_pagamento_conta(conta_id=conta["id"], mes=10, ano=2026, pago=False) is True
    assert db_session.query(PagamentoConta).count() == 0
    assert db_session.query(Transacao).count() == 0


def test_parcelamento_projecao_e_encerramento(db_session):
    """Testa divisão do valor total em parcelas, progressão mensal e fim do prazo."""
    # R$ 100,00 em 3 parcelas -> 33.33, 33.33, 33.34 (valor unitário base salvo = 33.33)
    salvar_conta_recorrente(
        descricao="Notebook",
        valor=100.0,
        dia_vencimento=10,
        forma_pagamento="Débito",
        perfil_id=1,
        mes_inicio=9,
        ano_inicio=2026,
        total_parcelas=3,
        parcela_mes=1,
    )

    p1 = obter_contas_do_mes(1, mes=9, ano=2026)[0]
    p2 = obter_contas_do_mes(1, mes=10, ano=2026)[0]
    p3 = obter_contas_do_mes(1, mes=11, ano=2026)[0]

    assert p1["numero_parcela"] == 1
    assert p2["numero_parcela"] == 2
    assert p3["numero_parcela"] == 3

    # Paga a 3ª parcela e confere o ajuste de centavos (33.34) na transação
    assert alternar_pagamento_conta(conta_id=p3["id"], mes=11, ano=2026, pago=True) is True
    transacao_p3 = db_session.query(Transacao).first()
    assert transacao_p3.descricao == "Notebook (3/3)"
    assert transacao_p3.valor == 33.34

    # Em dezembro/2026 o parcelamento de 3 meses já encerrou
    assert obter_contas_do_mes(1, mes=12, ano=2026) == []


def test_salvar_conta_recorrente_validacoes_e_remocao(db_session):
    """Valida erros em entradas inválidas e remoção da conta recorrente."""
    with pytest.raises(ValueError):
        salvar_conta_recorrente(
            descricao="Inválida",
            valor=0,
            dia_vencimento=10,
            forma_pagamento="PIX",
            perfil_id=1,
            mes_inicio=11,
            ano_inicio=2026,
        )

    with pytest.raises(ValueError):
        salvar_conta_recorrente(
            descricao="Dia inválido",
            valor=50.0,
            dia_vencimento=35,
            forma_pagamento="PIX",
            perfil_id=1,
            mes_inicio=11,
            ano_inicio=2026,
        )

    salvar_conta_recorrente(
        descricao="Academia",
        valor=95.0,
        dia_vencimento=5,
        forma_pagamento="PIX",
        perfil_id=1,
        mes_inicio=11,
        ano_inicio=2026,
    )

    conta_db = db_session.query(ContaRecorrente).first()
    assert conta_db is not None
    assert remover_conta_recorrente(conta_db.id) is True
    assert db_session.query(ContaRecorrente).count() == 0