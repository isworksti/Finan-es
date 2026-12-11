from datetime import date, datetime
import flet as ft
import flet_charts as fch

from database.crud import (
    MAPA_MESES,
    MESES,
    buscar_todos_perfis,
    calcular_limites_cartao,
    reabrir_fatura_mensal,
)
from controllers.dashboard_controller import DashboardController
from views.dialogs.gestao_cartoes_dialog import GestaoCartoesDialog
from views.dialogs.editar_transacao_dialog import EditarTransacaoDialog

from utils.date_utils import extrair_data
from utils.ui_helpers import mostrar_mensagem
from views.dialogs.importar_extrato_dialog import abrir_dialogo_importar_extrato

# Componentes modularizados
from views.components.dashboard.kpi_cards import criar_linha_kpis
from views.components.contas.contas_recorrentes import AbaContasRecorrentes, GraficoRendaComprometida
from views.components.lancamentos.lancamentos_gerais import AbaLancamentosGerais
from views.components.cartoes.cartao_credito import AbaCartaoCredito
from views.components.dashboard.orcamento_categorias import PainelOrcamentoCategorias
from views.components.dashboard.origem_entradas import CardOrigemEntradas


def formatar_moeda(val: float) -> str:
    return f"R$ {val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


class DashboardView(ft.Column):
    def __init__(self, page: ft.Page, perfil_ativo_id, on_trocar_perfil):
        super().__init__(expand=True, visible=False)
        self.page_ref = page
        self.perfil_ativo_id = perfil_ativo_id
        self.on_trocar_perfil_cb = on_trocar_perfil
        self.aba_atual = "dashboard"

        self.controller = DashboardController(perfil_ativo_id)

        self.dialog_gestao_cartoes = GestaoCartoesDialog(
            page_ref=self.page_ref,
            perfil_ativo_id=self.perfil_ativo_id,
            on_atualizar_dados_dashboard=self.carregar_dados,
        )
        self.dialog_editar = EditarTransacaoDialog(
            page_ref=self.page_ref,
            perfil_ativo_id=self.perfil_ativo_id,
            on_sucesso=self.carregar_dados,
        )
        self.page_ref.overlay.extend([self.dialog_gestao_cartoes, self.dialog_editar])

        self._construir_controles_ui()
        self._construir_layout_principal()

    def _make_dd(self, label, options, value=None, width=None, expand=False, on_select=None):
        opts = [
            ft.dropdown.Option(str(o[0]), text=str(o[1])) if isinstance(o, tuple) else ft.dropdown.Option(str(o))
            for o in options
        ]
        return ft.Dropdown(
            label=label,
            width=width,
            expand=expand,
            value=value,
            options=opts,
            on_select=on_select,
            content_padding=ft.Padding(left=12, right=12, top=12, bottom=12),
            menu_height=200,
        )

    def _txt_kpi(self, color):
        return ft.Text("R$ 0,00", size=20, weight=ft.FontWeight.BOLD, color=color)

    def _construir_controles_ui(self):
        self.dropdown_filtro_mes = self._make_dd(
            "Mês da Fatura",
            MESES,
            value=str(datetime.now().month),
            width=160,
            on_select=self.ao_filtrar_data,
        )
        self.dropdown_filtro_ano = self._make_dd(
            "Ano",
            [str(y) for y in range(2024, 2028)],
            value=str(datetime.now().year),
            width=110,
            on_select=self.ao_filtrar_data,
        )
        self.dropdown_perfis_header = self._make_dd(
            "Perfil Ativo",
            [],
            width=170,
            on_select=self.ao_mudar_perfil_header,
        )

        self.avatar_perfil_header = ft.CircleAvatar(
            radius=16,
            bgcolor=ft.Colors.BLUE_700,
            content=ft.Text("P", size=12, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
        )
        self.txt_nome_perfil_header = ft.Text(
            "Perfil", size=14, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE
        )
        self.container_perfil_header = ft.Row(
            [self.avatar_perfil_header, self.txt_nome_perfil_header],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        self.card_origem_entradas = CardOrigemEntradas(
            perfil_ativo_id=self.perfil_ativo_id,
            formatar_moeda_func=formatar_moeda,
            extrair_data_func=extrair_data,
        )
        self.painel_orcamento = PainelOrcamentoCategorias(
            page_ref=self.page_ref,
            perfil_ativo_id=self.perfil_ativo_id,
            obter_periodo=self._obter_periodo,
            on_atualizar=self.carregar_dados,
            formatar_moeda_func=formatar_moeda,
        )

        # Controles exclusivos da aba Dashboard
        self.txt_kpi_entradas = self._txt_kpi(ft.Colors.GREEN_400)
        self.txt_kpi_saidas = self._txt_kpi(ft.Colors.RED_400)
        self.txt_kpi_saldo = self._txt_kpi(ft.Colors.BLUE_400)
        self.txt_fatura_total = self._txt_kpi(ft.Colors.AMBER_400)
        self.chart_geral = fch.PieChart(sections=[], sections_space=2, center_space_radius=40)
        self.chart_limite_cartoes = fch.PieChart(
            sections=[],
            sections_space=2,
            center_space_radius=40,
        )
        self.chart_poupanca_investimento = fch.PieChart(
            sections=[],
            sections_space=2,
            center_space_radius=36,
        )
        self.txt_valor_poupanca_investimento = ft.Text(
            "Total investido: R$ 0,00",
            size=13,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.GREEN_400,
            text_align=ft.TextAlign.CENTER,
        )
        self.grafico_comprometida = GraficoRendaComprometida(formatar_moeda)

        # Botões de navegação entre abas
        self.btn_tab_dashboard = ft.OutlinedButton(
            "Dashboard",
            icon=ft.Icons.ANALYTICS_OUTLINED,
            style=self._obter_estilo_aba(True),
            on_click=lambda e: self.mudar_aba("dashboard"),
        )
        self.btn_tab_geral = ft.OutlinedButton(
            "Lançamentos Gerais",
            icon=ft.Icons.TABLE_ROWS_OUTLINED,
            style=self._obter_estilo_aba(False),
            on_click=lambda e: self.mudar_aba("geral"),
        )
        self.btn_tab_cartao = ft.OutlinedButton(
            "Cartão de Crédito",
            icon=ft.Icons.CREDIT_CARD,
            style=self._obter_estilo_aba(False),
            on_click=lambda e: self.mudar_aba("cartao"),
        )
        self.btn_tab_contas = ft.OutlinedButton(
            "Contas Recorrentes",
            icon=ft.Icons.REPEAT,
            style=self._obter_estilo_aba(False),
            on_click=lambda e: self.mudar_aba("contas"),
        )
        self.btn_importar_extrato = ft.OutlinedButton(
            "Importar Extrato",
            icon=ft.Icons.UPLOAD_FILE,
            on_click=self._abrir_importar_extrato,
        )

        # Abas modulares
        self.aba_dashboard = self._criar_aba_dashboard()
        self.aba_geral = AbaLancamentosGerais(
            page_ref=self.page_ref,
            perfil_ativo_id=self.perfil_ativo_id,
            obter_periodo=self._obter_periodo,
            on_atualizar=self.carregar_dados,
            formatar_moeda_func=formatar_moeda,
            extrair_data_func=extrair_data,
            on_editar_transacao=self.abrir_dialog_edicao,
        )
        self.aba_cartao_content = AbaCartaoCredito(
            page_ref=self.page_ref,
            perfil_ativo_id=self.perfil_ativo_id,
            obter_periodo=self._obter_periodo,
            on_atualizar=self.carregar_dados,
            formatar_moeda_func=formatar_moeda,
            extrair_data_func=extrair_data,
            on_editar_transacao=self.abrir_dialog_edicao,
            on_abrir_gestao_cartoes=self.abrir_gestao_cartoes,
        )
        self.aba_contas = AbaContasRecorrentes(
            page_ref=self.page_ref,
            perfil_ativo_id=self.perfil_ativo_id,
            obter_periodo=self._obter_periodo,
            on_atualizar=self.carregar_dados,
            formatar_moeda_func=formatar_moeda,
        )
        self.aba_contas.expand = True

    def _criar_aba_dashboard(self):
        cards_kpi = criar_linha_kpis(
            self.txt_kpi_entradas,
            self.txt_kpi_saidas,
            self.txt_kpi_saldo,
            self.txt_fatura_total,
        )

        def make_chart_box(title, chart, rodape_control=None, chart_height=220):
            itens = [
                ft.Text(title, size=15, weight=ft.FontWeight.BOLD),
                ft.Container(
                    content=chart,
                    width=300,
                    height=chart_height,
                    alignment=ft.Alignment(0, 0),
                ),
            ]
            if rodape_control is not None:
                itens.append(rodape_control)

            return ft.Container(
                content=ft.Column(
                    itens,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                padding=15,
                height=290,
                border=ft.Border.all(1, ft.Colors.WHITE_24),
                border_radius=10,
                expand=True,
            )

        box_poupanca_investimento = make_chart_box(
            "Poupança / Investimento",
            self.chart_poupanca_investimento,
            rodape_control=self.txt_valor_poupanca_investimento,
            chart_height=188,
        )

        graficos_row = ft.Row(
            [
                make_chart_box("Entradas x Saídas", self.chart_geral),
                self.grafico_comprometida,
                make_chart_box("Limite Usado x Total", self.chart_limite_cartoes),
                box_poupanca_investimento,
            ],
            spacing=15,
            expand=False,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

        return ft.Container(
            content=ft.Column(
                [
                    cards_kpi,
                    ft.Container(height=15),
                    self.card_origem_entradas,
                    ft.Container(height=15),
                    graficos_row,
                    ft.Container(height=15),
                    self.painel_orcamento,
                ],
                scroll=ft.ScrollMode.AUTO,
                expand=True,
            ),
            padding=10,
            visible=True,
            expand=True,
        )

    def _construir_layout_principal(self):
        self.container_aba_ativa = ft.Container(
            content=self.aba_dashboard,
            expand=True,
        )

        header = ft.Container(
            content=ft.Row(
                [
                    ft.Text("Painel Financeiro", size=24, weight=ft.FontWeight.BOLD),
                    ft.Row(
                        [
                            ft.Text("Período:", weight=ft.FontWeight.BOLD),
                            self.dropdown_filtro_mes,
                            self.dropdown_filtro_ano,
                            ft.VerticalDivider(),
                            self.container_perfil_header,
                            ft.TextButton(
                                "Trocar Perfil",
                                icon=ft.Icons.SWAP_HORIZ,
                                on_click=lambda e: self.on_trocar_perfil_cb(),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            margin=10,
        )

        self.controls = [
            header,
            ft.Row(
                [
                    ft.Row(
                        [
                            self.btn_tab_dashboard,
                            self.btn_tab_geral,
                            self.btn_tab_cartao,
                            self.btn_tab_contas,
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    self.btn_importar_extrato,
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Divider(),
            self.container_aba_ativa,
        ]

    def mudar_aba(self, nome_aba: str):
        mapa_abas = {
            "dashboard": self.aba_dashboard,
            "geral": self.aba_geral,
            "cartao": self.aba_cartao_content,
            "contas": self.aba_contas,
        }
        self.aba_atual = nome_aba if nome_aba in mapa_abas else "dashboard"
        aba_escolhida = mapa_abas[self.aba_atual]

        for chave, aba in mapa_abas.items():
            aba.visible = chave == self.aba_atual

        self.container_aba_ativa.content = aba_escolhida

        self.btn_tab_dashboard.style = self._obter_estilo_aba(self.aba_atual == "dashboard")
        self.btn_tab_geral.style = self._obter_estilo_aba(self.aba_atual == "geral")
        self.btn_tab_cartao.style = self._obter_estilo_aba(self.aba_atual == "cartao")
        self.btn_tab_contas.style = self._obter_estilo_aba(self.aba_atual == "contas")

        self.carregar_dados()
        if self.page_ref:
            self.page_ref.update()

    def _obter_filtros_ativos(self):
        if self.aba_atual == "cartao":
            return self.aba_cartao_content.obter_filtros()
        return self.aba_geral.obter_filtros()

    def carregar_dados(self):
        if not self.perfil_ativo_id[0]:
            if self.page_ref:
                self.page_ref.update()
            return

        try:
            mes_sel, ano_sel = self._obter_periodo()
            texto_busca, forma_sel = self._obter_filtros_ativos()

            dados = self.controller.obter_dados_filtrados(mes_sel, ano_sel, texto_busca, forma_sel)
            if not dados:
                if self.page_ref:
                    self.page_ref.update()
                return

            if self.aba_atual == "dashboard":
                self.atualizar_dashboard(dados, mes_sel, ano_sel)

            self.aba_geral.atualizar(dados)
            self.aba_cartao_content.atualizar(dados)
            self.aba_contas.atualizar(dados)

            if self.page_ref:
                self.page_ref.update()

        except Exception as ex:
            import traceback
            traceback.print_exc()
            mostrar_mensagem(self.page_ref, f"❌ Erro ao carregar dados: {ex}")

    def atualizar_dashboard(self, dados, mes_sel, ano_sel):
        self._atualizar_kpis(dados)
        self._atualizar_grafico_geral(dados)
        self._atualizar_grafico_limite_cartoes(dados)
        self._atualizar_grafico_poupanca_investimento(dados, mes_sel, ano_sel)
        if "comprometimento" in dados:
            self.grafico_comprometida.atualizar(dados["comprometimento"])

        fonte_transacoes = dados.get("transacoes_todas")
        if fonte_transacoes is None:
            fonte_transacoes = dados.get("transacoes_mes")
        if fonte_transacoes is None:
            fonte_transacoes = dados.get("transacoes_tabela_gerais")

        self.card_origem_entradas.atualizar(mes_sel, ano_sel, transacoes=fonte_transacoes)
        self.painel_orcamento.atualizar(mes_sel, ano_sel)

    def _obter_periodo(self):
        mes_sel = (
            int(self.dropdown_filtro_mes.value)
            if str(self.dropdown_filtro_mes.value).isdigit()
            else MAPA_MESES.get(str(self.dropdown_filtro_mes.value), date.today().month)
        )
        ano_sel = int(self.dropdown_filtro_ano.value or date.today().year)
        return mes_sel, ano_sel

    def _atualizar_kpis(self, dados):
        total_entradas = dados["total_entradas"]
        total_saidas = dados["total_saidas"]
        saldo_mes = dados["saldo_mes"]

        self.txt_kpi_entradas.value = formatar_moeda(total_entradas)
        self.txt_kpi_saidas.value = formatar_moeda(total_saidas)
        self.txt_kpi_saldo.value = formatar_moeda(saldo_mes)
        self.txt_kpi_saldo.color = ft.Colors.GREEN_400 if saldo_mes >= 0 else ft.Colors.RED_400
        self.txt_fatura_total.value = formatar_moeda(dados["fatura_mes_total"])

    def _atualizar_grafico_geral(self, dados):
        tot_geral = dados["total_entradas"] + dados["total_saidas"]
        if tot_geral > 0:
            self.chart_geral.sections = [
                fch.PieChartSection(
                    value=dados["total_entradas"] or 0.001,
                    title=f"Entradas\n{(dados['total_entradas']/tot_geral)*100:.1f}%",
                    color=ft.Colors.BLUE_400,
                    radius=55,
                    title_style=ft.TextStyle(size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ),
                fch.PieChartSection(
                    value=dados["total_saidas"] or 0.001,
                    title=f"Saídas\n{(dados['total_saidas']/tot_geral)*100:.1f}%",
                    color=ft.Colors.RED_400,
                    radius=55,
                    title_style=ft.TextStyle(size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                ),
            ]
        else:
            self.chart_geral.sections = [
                fch.PieChartSection(
                    value=1.0,
                    title="Sem dados",
                    color=ft.Colors.GREY_700,
                    radius=55,
                    title_style=ft.TextStyle(size=11, color=ft.Colors.WHITE),
                )
            ]

    def _atualizar_grafico_limite_cartoes(self, dados):
        limite_total = 0.0
        limite_usado = 0.0

        for cartao in dados.get("cartoes_lista", []):
            if getattr(cartao, "ativo", True) is False or getattr(cartao, "inativo", False):
                continue
            lims = calcular_limites_cartao(cartao.id)
            limite_total += float(lims.get("total", 0.0) or 0.0)
            limite_usado += float(lims.get("comprometido", 0.0) or 0.0)

        if limite_total <= 0:
            self.chart_limite_cartoes.sections = [
                fch.PieChartSection(
                    value=1.0,
                    title="Sem limite",
                    color=ft.Colors.GREY_700,
                    radius=55,
                    title_style=ft.TextStyle(size=11, color=ft.Colors.WHITE),
                )
            ]
        elif limite_usado <= 0:
            self.chart_limite_cartoes.sections = [
                fch.PieChartSection(
                    value=1.0,
                    title="Livre\n100.0%",
                    color=ft.Colors.GREEN_400,
                    radius=55,
                    title_style=ft.TextStyle(
                        size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE
                    ),
                )
            ]
        else:
            usado_exibido = min(limite_usado, limite_total)
            disponivel = max(0.0, limite_total - limite_usado)
            perc_usado = (limite_usado / limite_total) * 100
            perc_disp = (disponivel / limite_total) * 100

            cor_usado = (
                ft.Colors.RED_400
                if perc_usado >= 70
                else ft.Colors.AMBER_400
                if perc_usado >= 40
                else ft.Colors.BLUE_400
            )

            secoes = [
                fch.PieChartSection(
                    value=usado_exibido,
                    title=f"Usado\n{perc_usado:.1f}%",
                    color=cor_usado,
                    radius=55,
                    title_style=ft.TextStyle(
                        size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE
                    ),
                )
            ]
            if disponivel > 0:
                secoes.append(
                    fch.PieChartSection(
                        value=disponivel,
                        title=f"Livre\n{perc_disp:.1f}%",
                        color=ft.Colors.GREEN_400,
                        radius=55,
                        title_style=ft.TextStyle(
                            size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE
                        ),
                    )
                )
            self.chart_limite_cartoes.sections = secoes

        if getattr(self.chart_limite_cartoes, "page", None):
            self.chart_limite_cartoes.update()

    def _converter_data_grafico(self, dt_raw):
        if dt_raw is None:
            return None
        if isinstance(dt_raw, datetime):
            return dt_raw.date()
        if isinstance(dt_raw, date):
            return dt_raw
        try:
            convertida = extrair_data(dt_raw)
            if isinstance(convertida, datetime):
                return convertida.date()
            if isinstance(convertida, date):
                return convertida
        except Exception:
            pass
        if isinstance(dt_raw, str):
            for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                try:
                    return datetime.strptime(dt_raw.strip()[:10], fmt).date()
                except ValueError:
                    continue
        return None

    def _atualizar_grafico_poupanca_investimento(self, dados, mes_sel, ano_sel):
        categorias_alvo = {
            "poupança/investimento",
            "poupanca/investimento",
            "poupança / investimento",
            "poupanca / investimento",
            "investimento",
            "investimentos",
        }

        fonte = dados.get("transacoes_todas")
        if fonte is None:
            fonte = dados.get("transacoes_mes")
        if fonte is None:
            fonte = dados.get("transacoes_tabela_gerais")
        if fonte is None:
            fonte = []

        corte_ord = int(ano_sel) * 12 + int(mes_sel)
        saldos_por_descricao: dict[str, float] = {}

        for t in fonte:
            cat_raw = t.get("categoria") if isinstance(t, dict) else getattr(t, "categoria", None)
            cat_norm = str(cat_raw or "").strip().lower()
            if cat_norm not in categorias_alvo:
                continue

            dt_raw = t.get("data") if isinstance(t, dict) else getattr(t, "data", None)
            dt_obj = self._converter_data_grafico(dt_raw)
            if dt_obj is not None:
                dt_ord = int(dt_obj.year) * 12 + int(dt_obj.month)
                if dt_ord > corte_ord:
                    continue

            desc_raw = t.get("descricao") if isinstance(t, dict) else getattr(t, "descricao", None)
            desc = str(desc_raw or "").strip() or "Sem descrição"

            valor_raw = t.get("valor") if isinstance(t, dict) else getattr(t, "valor", 0.0)
            valor = abs(float(valor_raw or 0.0))
            tipo_raw = t.get("tipo") if isinstance(t, dict) else getattr(t, "tipo", "")
            tipo_norm = str(tipo_raw or "").strip().lower()

            delta = valor if tipo_norm == "entrada" else -valor
            saldos_por_descricao[desc] = saldos_por_descricao.get(desc, 0.0) + delta

        total_investido_acumulado = sum(saldos_por_descricao.values())
        self.txt_valor_poupanca_investimento.value = (
            f"Total investido: {formatar_moeda(total_investido_acumulado)}"
        )
        self.txt_valor_poupanca_investimento.color = (
            ft.Colors.GREEN_400 if total_investido_acumulado >= 0 else ft.Colors.RED_400
        )

        fatias_positivas = [
            (desc, saldo)
            for desc, saldo in saldos_por_descricao.items()
            if saldo > 0
        ]
        total_fatias = sum(saldo for _, saldo in fatias_positivas)

        paleta = [
            ft.Colors.BLUE_400,
            ft.Colors.GREEN_400,
            ft.Colors.AMBER_400,
            ft.Colors.PURPLE_400,
            ft.Colors.CYAN_400,
            ft.Colors.PINK_400,
            ft.Colors.TEAL_400,
            ft.Colors.ORANGE_400,
        ]

        if total_fatias > 0:
            secoes = []
            for idx, (desc, saldo) in enumerate(
                sorted(fatias_positivas, key=lambda item: item[1], reverse=True)
            ):
                perc = (saldo / total_fatias) * 100
                valor_fmt = formatar_moeda(saldo)
                cor = paleta[idx % len(paleta)]
                secoes.append(
                    fch.PieChartSection(
                        value=saldo,
                        title=f"{desc}\n{perc:.1f}%\n{valor_fmt}",
                        color=cor,
                        radius=58,
                        title_style=ft.TextStyle(
                            size=10, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE
                        ),
                    )
                )
            self.chart_poupanca_investimento.sections = secoes
        else:
            self.chart_poupanca_investimento.sections = [
                fch.PieChartSection(
                    value=1.0,
                    title="Sem dados",
                    color=ft.Colors.GREY_700,
                    radius=58,
                    title_style=ft.TextStyle(size=11, color=ft.Colors.WHITE),
                )
            ]

        if getattr(self.txt_valor_poupanca_investimento, "page", None):
            self.txt_valor_poupanca_investimento.update()
        if getattr(self.chart_poupanca_investimento, "page", None):
            self.chart_poupanca_investimento.update()

    def _abrir_importar_extrato(self, e=None):
        perfil_id = (
            self.perfil_ativo_id[0]
            if isinstance(self.perfil_ativo_id, list)
            else self.perfil_ativo_id
        )
        if not perfil_id:
            mostrar_mensagem(self.page_ref, "Selecione um perfil antes de importar extratos.")
            return

        def _ao_concluir(resultado: dict):
            msg = (
                f"Importados: {resultado.get('importados', 0)} | "
                f"Ignorados: {resultado.get('ignorados', 0)}"
            )
            if resultado.get("erros"):
                msg += f" | Erros: {len(resultado['erros'])}"
            mostrar_mensagem(self.page_ref, msg)
            self.carregar_dados()

        abrir_dialogo_importar_extrato(
            page=self.page_ref,
            perfil_id=int(perfil_id),
            on_concluido=_ao_concluir,
        )

    def carregar_perfis_header(self):
        perfis = buscar_todos_perfis()
        perfil_atual = next((p for p in perfis if p.id == self.perfil_ativo_id[0]), None)
        if perfil_atual:
            self.txt_nome_perfil_header.value = perfil_atual.nome
            foto_path = getattr(perfil_atual, "foto", None) or getattr(perfil_atual, "foto_path", None) or getattr(perfil_atual, "avatar", None)
            if foto_path:
                self.avatar_perfil_header.foreground_image_src = foto_path
                self.avatar_perfil_header.content = None
            else:
                self.avatar_perfil_header.foreground_image_src = None
                iniciais = "".join(parte[0] for parte in (perfil_atual.nome or "P").split()[:2]).upper()
                self.avatar_perfil_header.content = ft.Text(
                    iniciais or "P", size=12, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE
                )

    def abrir_gestao_cartoes(self):
        self.dialog_gestao_cartoes.abrir()

    def abrir_dialog_edicao(self, transacao):
        self.dialog_editar.abrir_para_edicao(transacao)

    def ao_filtrar_data(self, e=None):
        self.carregar_dados()

    def ao_mudar_perfil_header(self, e=None):
        if self.dropdown_perfis_header.value:
            self.perfil_ativo_id[0] = int(self.dropdown_perfis_header.value)
            self.carregar_dados()

    def _obter_estilo_aba(self, selecionada=False):
        return ft.ButtonStyle(
            color=ft.Colors.WHITE if selecionada else ft.Colors.GREY_400,
            bgcolor=ft.Colors.BLUE_900 if selecionada else None,
        )