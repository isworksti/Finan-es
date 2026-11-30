import flet as ft

from database.crud import (
    buscar_transacoes_do_perfil,
    excluir_orcamento_categoria,
    listar_orcamentos_mes,
    salvar_orcamento_categoria,
)
from services.contas_service import calcular_resumo_orcamentos
from utils.ui_helpers import mostrar_mensagem


CATEGORIAS_PADRAO = [
    "Alimentação",
    "Moradia",
    "Transporte",
    "Saúde",
    "Lazer",
    "Educação",
    "Assinaturas",
    "Outros",
]


class PainelOrcamentoCategorias(ft.Container):
    def __init__(
        self,
        page_ref: ft.Page,
        perfil_ativo_id: list,
        obter_periodo,
        on_atualizar,
        formatar_moeda_func,
    ):
        super().__init__(
            padding=15,
            border=ft.Border.all(1, ft.Colors.WHITE_24),
            border_radius=10,
        )
        self.page_ref = page_ref
        self.perfil_ativo_id = perfil_ativo_id
        self.obter_periodo = obter_periodo
        self.on_atualizar = on_atualizar
        self.formatar_moeda = formatar_moeda_func

        self.dd_categoria = ft.Dropdown(
            label="Categoria",
            width=190,
            options=[ft.dropdown.Option(c) for c in CATEGORIAS_PADRAO],
            value=CATEGORIAS_PADRAO[0],
            content_padding=ft.Padding(left=12, right=12, top=10, bottom=10),
        )
        self.tf_limite = ft.TextField(
            label="Limite mensal (R$)",
            width=160,
            keyboard_type=ft.KeyboardType.NUMBER,
            hint_text="Ex: 1200.00",
            content_padding=ft.Padding(left=12, right=12, top=10, bottom=10),
        )
        self.btn_salvar = ft.FilledButton(
            "Salvar limite",
            icon=ft.Icons.SAVE,
            on_click=self._ao_salvar_limite,
        )

        self.txt_resumo_geral = ft.Text("", size=13, color=ft.Colors.GREY_300)
        self.coluna_itens = ft.Column([], spacing=10)

        self.content = ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("Orçamento por Categoria", size=16, weight=ft.FontWeight.BOLD),
                        self.txt_resumo_geral,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ft.Row(
                    [self.dd_categoria, self.tf_limite, self.btn_salvar],
                    spacing=10,
                    wrap=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Divider(height=10, color=ft.Colors.WHITE_12),
                self.coluna_itens,
            ],
            spacing=10,
        )

    def _ao_salvar_limite(self, e):
        perfil_id = self.perfil_ativo_id[0]
        if not perfil_id:
            return

        categoria = (self.dd_categoria.value or "").strip()
        bruto = (self.tf_limite.value or "").strip().replace(",", ".")

        try:
            valor_limite = float(bruto)
        except ValueError:
            mostrar_mensagem(self.page_ref, "⚠️ Informe um valor de limite válido.")
            return

        if valor_limite <= 0:
            mostrar_mensagem(self.page_ref, "⚠️ O limite deve ser maior que zero.")
            return

        mes_sel, ano_sel = self.obter_periodo()
        salvo = salvar_orcamento_categoria(
            perfil_id=perfil_id,
            categoria=categoria,
            mes=mes_sel,
            ano=ano_sel,
            valor_limite=valor_limite,
        )
        if not salvo:
            mostrar_mensagem(self.page_ref, "⚠️ Não foi possível salvar o orçamento.")
            return

        self.tf_limite.value = ""
        mostrar_mensagem(self.page_ref, f"✅ Orçamento de {categoria} atualizado.")
        self.on_atualizar()

    def _ao_excluir_categoria(self, categoria: str):
        perfil_id = self.perfil_ativo_id[0]
        if not perfil_id:
            return

        mes_sel, ano_sel = self.obter_periodo()
        excluido = excluir_orcamento_categoria(
            perfil_id=perfil_id,
            categoria=categoria,
            mes=mes_sel,
            ano=ano_sel,
            limpar_transacoes=True,
        )
        if excluido:
            mostrar_mensagem(self.page_ref, f"🗑️ Categoria '{categoria}' removida.")
            self.on_atualizar()
        else:
            mostrar_mensagem(self.page_ref, "⚠️ Não foi possível excluir a categoria.")

    def _construir_linha_categoria(self, item: dict) -> ft.Container:
        categoria = item["categoria"]
        gasto = float(item["gasto"])
        limite = float(item["limite"])
        restante = float(item["restante"])
        percentual = float(item["percentual"])
        nao_alocado = bool(
            item.get("nao_alocado")
            or categoria.strip().casefold() == "sem categoria"
        )
        estourou = False if nao_alocado else bool(item.get("estourou", limite > 0 and gasto > limite))

        if nao_alocado:
            cor_barra = ft.Colors.BLUE_GREY_400
            status_texto = f"{self.formatar_moeda(gasto)} não alocados"
            cor_status = ft.Colors.BLUE_GREY_300
            progresso_visual = 0.0
            resumo_valores = f"{self.formatar_moeda(gasto)} não alocados"
        elif estourou:
            cor_barra = ft.Colors.RED_400
            status_texto = f"Estouro de {self.formatar_moeda(abs(restante))}"
            cor_status = ft.Colors.RED_400
            progresso_visual = min(max(percentual / 100.0, 0.0), 1.0)
            resumo_valores = (
                f"{self.formatar_moeda(gasto)} / {self.formatar_moeda(limite)} ({percentual:.1f}%)"
            )
        elif percentual >= 80:
            cor_barra = ft.Colors.AMBER_400
            status_texto = f"Resta {self.formatar_moeda(restante)}"
            cor_status = ft.Colors.AMBER_400
            progresso_visual = min(max(percentual / 100.0, 0.0), 1.0)
            resumo_valores = (
                f"{self.formatar_moeda(gasto)} / {self.formatar_moeda(limite)} ({percentual:.1f}%)"
            )
        else:
            cor_barra = ft.Colors.GREEN_400
            status_texto = f"Resta {self.formatar_moeda(restante)}"
            cor_status = ft.Colors.GREEN_400
            progresso_visual = min(max(percentual / 100.0, 0.0), 1.0)
            resumo_valores = (
                f"{self.formatar_moeda(gasto)} / {self.formatar_moeda(limite)} ({percentual:.1f}%)"
            )

        acoes_direita = [
            ft.Text(
                resumo_valores,
                size=13,
                color=cor_status if estourou else ft.Colors.WHITE,
            )
        ]
        if not nao_alocado:
            acoes_direita.append(
                ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    icon_size=18,
                    tooltip=f"Excluir categoria {categoria}",
                    on_click=lambda e, cat=categoria: self._ao_excluir_categoria(cat),
                )
            )

        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(categoria, weight=ft.FontWeight.BOLD, size=14),
                            ft.Row(acoes_direita, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    ft.ProgressBar(
                        value=progresso_visual,
                        color=cor_barra,
                        bgcolor=ft.Colors.WHITE_12,
                        height=8,
                        border_radius=4,
                    ),
                    ft.Row(
                        [
                            ft.Text(status_texto, size=12, color=cor_status),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                    ),
                ],
                spacing=4,
            ),
            padding=10,
            border_radius=8,
            bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.WHITE),
        )

    def atualizar(self, mes_sel: int, ano_sel: int):
        perfil_id = self.perfil_ativo_id[0]
        if not perfil_id:
            return

        orcamentos = listar_orcamentos_mes(perfil_id=perfil_id, mes=mes_sel, ano=ano_sel)
        transacoes = buscar_transacoes_do_perfil(perfil_id=perfil_id)
        itens = calcular_resumo_orcamentos(orcamentos, transacoes, mes=mes_sel, ano=ano_sel)

        if not itens:
            self.txt_resumo_geral.value = "Nenhum teto definido neste mês"
            self.coluna_itens.controls = [
                ft.Text(
                    "Defina um limite mensal acima para acompanhar o consumo por categoria.",
                    size=13,
                    color=ft.Colors.GREY_400,
                )
            ]
            return

        itens_alocados = [
            i
            for i in itens
            if not bool(
                i.get("nao_alocado")
                or str(i.get("categoria", "")).strip().casefold() == "sem categoria"
            )
        ]

        total_gasto = sum(float(i["gasto"]) for i in itens_alocados)
        total_limite = sum(float(i["limite"]) for i in itens_alocados)
        self.txt_resumo_geral.value = (
            f"Consumido: {self.formatar_moeda(total_gasto)} de {self.formatar_moeda(total_limite)}"
        )
        self.coluna_itens.controls = [self._construir_linha_categoria(item) for item in itens]