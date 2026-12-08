from database.crud import (
    buscar_cartoes_do_perfil,
    buscar_transacoes_do_perfil,
    obter_contas_do_mes,
)
from services.contas_service import calcular_renda_comprometida
from services.fatura_service import obter_mes_ano_fatura

CATEGORIAS_INVESTIMENTO = {
    "poupança/investimento",
    "poupanca/investimento",
    "poupança / investimento",
    "poupanca / investimento",
    "investimento",
    "investimentos",
}


class DashboardController:
    def __init__(self, perfil_ativo_id):
        self.perfil_ativo_id = perfil_ativo_id

    @staticmethod
    def _eh_credito(transacao) -> bool:
        forma = str(getattr(transacao, "forma_pagamento", "") or "").strip().lower()
        return forma in ("crédito", "credito")

    @staticmethod
    def _eh_categoria_investimento(transacao) -> bool:
        cat = str(getattr(transacao, "categoria", "") or "").strip().lower()
        return cat in CATEGORIAS_INVESTIMENTO

    def _filtrar_lancamentos_gerais(
        self, transacoes_todas, mes_sel: int, ano_sel: int, texto_busca: str = "", forma_sel: str = "Todas"
    ):
        """Retorna:
- transacoes_caixa: entradas/saídas do mês que compõem o fluxo de caixa do dashboard (sem crédito)
- transacoes_tabela: lançamentos do mês exibidos na tabela geral (incluindo crédito)
        """
        transacoes_caixa = []
        transacoes_tabela = []

        busca_norm = (texto_busca or "").strip().lower()
        forma_norm = (forma_sel or "Todas").strip().lower()

        for t in transacoes_todas:
            dt = getattr(t, "data", None) or getattr(t, "data_dt", None)
            if not dt or dt.month != mes_sel or dt.year != ano_sel:
                continue

            eh_cred = self._eh_credito(t)
            if not eh_cred:
                transacoes_caixa.append(t)

            forma_t = str(getattr(t, "forma_pagamento", "") or "").strip().lower()
            if forma_norm not in ("", "todas") and forma_t != forma_norm:
                continue

            desc_t = str(getattr(t, "descricao", "") or "").lower()
            if busca_norm and busca_norm not in desc_t:
                continue

            transacoes_tabela.append(t)

        return transacoes_caixa, transacoes_tabela

    def _calcular_metricas_dashboard(
        self,
        perfil_id: int,
        mes_sel: int,
        ano_sel: int,
        transacoes_todas,
        transacoes_caixa,
        mapa_cartoes,
        texto_busca: str,
    ):
        """Calcula KPIs, fatura do mês e renda comprometida exclusivos do Dashboard."""
        transacoes_saldo = [
            t for t in transacoes_caixa if not self._eh_categoria_investimento(t)
        ]

        total_entradas = sum(
            t.valor for t in transacoes_saldo if t.tipo == "Entrada" and getattr(t, "pago", True)
        )
        total_saidas = sum(
            t.valor for t in transacoes_saldo if t.tipo == "Saída" and getattr(t, "pago", True)
        )
        saldo_mes = total_entradas - total_saidas

        tc_mes = []
        busca_norm = (texto_busca or "").strip().lower()
        for t in transacoes_todas:
            if not self._eh_credito(t):
                continue

            t_dt = getattr(t, "data", None) or getattr(t, "data_dt", None)
            if not t_dt:
                continue

            dia_fechamento = None
            if getattr(t, "cartao", None):
                dia_fechamento = t.cartao.dia_fechamento
            elif getattr(t, "cartao_id", None) in mapa_cartoes:
                dia_fechamento = mapa_cartoes[t.cartao_id].dia_fechamento

            mes_fatura, ano_fatura = obter_mes_ano_fatura(t_dt, dia_fechamento, t.tipo)
            if mes_fatura == mes_sel and ano_fatura == ano_sel:
                if busca_norm and busca_norm not in str(getattr(t, "descricao", "") or "").lower():
                    continue
                tc_mes.append(t)

        compras_cartao_mes = sum(tc.valor for tc in tc_mes if tc.tipo == "Saída")
        pagamentos_cartao_mes = sum(tc.valor for tc in tc_mes if tc.tipo == "Entrada")
        fatura_mes_total = max(0.0, compras_cartao_mes - pagamentos_cartao_mes)

        contas_mes = obter_contas_do_mes(perfil_id, mes_sel, ano_sel)
        total_contas_pagas = sum(c["valor_efetivo"] for c in contas_mes if c["pago"])
        total_contas_pendentes = sum(c["valor"] for c in contas_mes if not c["pago"])

        renda_mes = sum(
            t.valor
            for t in transacoes_todas
            if (getattr(t, "data", None) or getattr(t, "data_dt", None))
            and (getattr(t, "data", None) or getattr(t, "data_dt", None)).month == mes_sel
            and (getattr(t, "data", None) or getattr(t, "data_dt", None)).year == ano_sel
            and not self._eh_categoria_investimento(t)
            and t.tipo == "Entrada"
            and getattr(t, "pago", True)
        )

        comprometimento = calcular_renda_comprometida(
            renda_mes, total_contas_pagas, total_contas_pendentes
        )

        return {
            "tc_mes": tc_mes,
            "total_entradas": total_entradas,
            "total_saidas": total_saidas,
            "saldo_mes": saldo_mes,
            "fatura_mes_total": fatura_mes_total,
            "contas_mes": contas_mes,
            "comprometimento": comprometimento,
        }

    def obter_dados_filtrados(self, mes_sel: int, ano_sel: int, texto_busca: str = "", forma_sel: str = "Todas"):
        """Busca e organiza os dados do painel e das abas."""
        if not self.perfil_ativo_id[0]:
            return None

        perfil_id = self.perfil_ativo_id[0]
        cartoes_lista = buscar_cartoes_do_perfil(perfil_id)
        mapa_cartoes = {c.id: c for c in cartoes_lista}
        transacoes_todas = buscar_transacoes_do_perfil(perfil_id)

        transacoes_mes, transacoes_tabela_gerais = self._filtrar_lancamentos_gerais(
            transacoes_todas, mes_sel, ano_sel, texto_busca, forma_sel
        )

        metricas_dashboard = self._calcular_metricas_dashboard(
            perfil_id, mes_sel, ano_sel, transacoes_todas, transacoes_mes, mapa_cartoes, texto_busca
        )

        return {
            "cartoes_lista": cartoes_lista,
            "mapa_cartoes": mapa_cartoes,
            "transacoes_todas": transacoes_todas,
            "transacoes_mes": transacoes_mes,
            "transacoes_tabela_gerais": transacoes_tabela_gerais,
            **metricas_dashboard,
        }