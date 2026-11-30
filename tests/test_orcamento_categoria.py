from datetime import date
from unittest.mock import patch
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ajuste os imports abaixo conforme o local onde você colocar as funções
from database.models import Base, OrcamentoCategoria, Perfil, Transacao
from database.crud import listar_orcamentos_mes, salvar_orcamento_categoria
from services.fatura_service import calcular_resumo_orcamentos
# Exemplo se calcular_resumo_orcamentos estiver em fatura_service.py ou dashboard_controller.py:
# from fatura_service import calcular_resumo_orcamentos


@pytest.fixture
def db_session():
    """Cria um banco SQLite em memória isolado e injeta em obter_sessao."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()

    perfil = Perfil(id=1, nome="Principal")
    session.add(perfil)
    session.commit()

    with patch("database.crud.obter_sessao") as mock_obter_sessao:
        mock_obter_sessao.return_value.__enter__.return_value = session
        yield session

    session.close()


def test_salvar_e_listar_orcamentos_mes_com_upsert(db_session):
    """Testa criação, atualização (sem duplicar) e listagem filtrada por mês/ano."""
    criado = salvar_orcamento_categoria(
        perfil_id=1,
        categoria="Alimentação",
        mes=11,
        ano=2026,
        valor_limite=1200.0,
    )
    assert criado is not None
    assert criado.valor_limite == 1200.0

    # Atualiza a mesma categoria no mesmo mês/ano
    atualizado = salvar_orcamento_categoria(
        perfil_id=1,
        categoria="Alimentação",
        mes=11,
        ano=2026,
        valor_limite=1500.0,
    )
    assert atualizado is not None
    assert atualizado.id == criado.id
    assert atualizado.valor_limite == 1500.0

    # Outro mês e outra categoria para validar o filtro
    salvar_orcamento_categoria(
        perfil_id=1,
        categoria="Transporte",
        mes=11,
        ano=2026,
        valor_limite=400.0,
    )
    salvar_orcamento_categoria(
        perfil_id=1,
        categoria="Alimentação",
        mes=12,
        ano=2026,
        valor_limite=1800.0,
    )

    orcamentos_nov = listar_orcamentos_mes(perfil_id=1, mes=11, ano=2026)
    assert len(orcamentos_nov) == 2
    assert [o.categoria for o in orcamentos_nov] == ["Alimentação", "Transporte"]

    orcamento_alimentacao_nov = next(o for o in orcamentos_nov if o.categoria == "Alimentação")
    assert orcamento_alimentacao_nov.valor_limite == 1500.0


def test_salvar_orcamento_invalido_retorna_none(db_session):
    """Garante rejeição de limite negativo, categoria vazia ou perfil inválido."""
    assert salvar_orcamento_categoria(1, "Lazer", 11, 2026, -50.0) is None
    assert salvar_orcamento_categoria(1, "   ", 11, 2026, 200.0) is None
    assert salvar_orcamento_categoria(0, "Lazer", 11, 2026, 200.0) is None


def test_calcular_resumo_orcamentos(db_session):
    """Valida cálculo de gasto, restante, estouro de teto e categoria sem orçamento."""
    orcamentos = [
        OrcamentoCategoria(perfil_id=1, categoria="Alimentação", mes=11, ano=2026, valor_limite=1000.0),
        OrcamentoCategoria(perfil_id=1, categoria="Lazer", mes=11, ano=2026, valor_limite=500.0),
    ]

    transacoes = [
        # Saídas válidas em Novembro/2026
        Transacao(
            descricao="Supermercado",
            valor=750.0,
            categoria="Alimentação",
            tipo="Saída",
            data=date(2026, 11, 10),
            perfil_id=1,
        ),
        Transacao(
            descricao="Restaurante",
            valor=400.0,
            categoria="Alimentação",
            tipo="Saída",
            data=date(2026, 11, 20),
            perfil_id=1,
        ),
        # Categoria sem orçamento cadastrado
        Transacao(
            descricao="Farmácia",
            valor=150.0,
            categoria="Saúde",
            tipo="Saída",
            data=date(2026, 11, 15),
            perfil_id=1,
        ),
        # Entrada e outro mês não devem entrar como saída de Novembro/2026
        Transacao(
            descricao="Salário",
            valor=5000.0,
            categoria="Salário",
            tipo="Entrada",
            data=date(2026, 11, 5),
            perfil_id=1,
        ),
        Transacao(
            descricao="Cinema Outubro",
            valor=300.0,
            categoria="Lazer",
            tipo="Saída",
            data=date(2026, 10, 12),
            perfil_id=1,
        ),
    ]

    resumo = calcular_resumo_orcamentos(orcamentos, transacoes, mes=11, ano=2026)
    por_cat = {item["categoria"]: item for item in resumo}

    # Alimentação: 1150 gasto vs 1000 limite -> estourou
    assert por_cat["Alimentação"]["gasto"] == 1150.0
    assert por_cat["Alimentação"]["restante"] == -150.0
    assert por_cat["Alimentação"]["percentual"] == 115.0
    assert por_cat["Alimentação"]["estourou"] is True

    # Lazer: 0 gasto em Novembro vs 500 limite
    assert por_cat["Lazer"]["gasto"] == 0.0
    assert por_cat["Lazer"]["restante"] == 500.0
    assert por_cat["Lazer"]["percentual"] == 0.0
    assert por_cat["Lazer"]["estourou"] is False

    # Saúde: 150 gasto sem teto definido
    assert "Saúde" in por_cat
    assert por_cat["Saúde"]["gasto"] == 150.0
    assert por_cat["Saúde"]["limite"] == 0.0
    assert por_cat["Saúde"]["estourou"] is False