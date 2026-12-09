from datetime import date, datetime
import flet as ft

from database.crud import (
    buscar_transacoes_do_perfil,
    excluir_orcamento_categoria,
    listar_orcamentos_mes,
    obter_contas_do_mes,
    salvar_orcamento_categoria,
)
from services.contas_service import calcular_resumo_orcamentos
from utils.date_utils import extrair_data
from utils.ui_helpers import mostrar_mensagem


CATEGORIA_NAO_ALOCADO = "Não alocado"

CATEGORIAS_PADRAO = [
    "Alimentação",
    "Moradia",
    "Transporte",
    "Saúde",
    "Lazer",
    "Educação",
    "Assinaturas",
    "Vestimenta",
    "Autocuidado",
    "Outros",
]

CATEGORIAS_CONTAS_FIXAS = {
    "contas fixas",
    "conta fixa",
    "contas recorrentes",
    "conta recorrente",
}

CATEGORIAS_NAO_ALOCADAS = {
    "não alocado",
    "nao alocado",
    "sem categoria",
    "",
}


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

        self._categoria_selecionada: str | None = None
        self._ultimo_mes: int | None = None
        self._ultimo_ano: int | None = None
        self._transacoes_cache: list = []

        opcoes_dd = [*CATEGORIAS_PADRAO, CATEGORIA_NAO_ALOCADO]
        self.dd_categoria = ft.Dropdown(
            label="Categoria",
            width=165,
            options=[ft.dropdown.Option(c) for c in opcoes_dd],
            value=CATEGORIAS_PADRAO[0],
            content_padding=ft.Padding(left=10, right=10, top=0, bottom=0),
        )
        self.tf_limite = ft.TextField(
            label="Limite mensal (R$)",
            width=160,
            keyboard_type=ft.KeyboardType.NUMBER,
            hint_text="R$XXX,x",
            content_padding=ft.Padding(left=12, right=12, top=10, bottom=10),
        )
        self.btn_salvar = ft.FilledButton(
            "Salvar limite",
            icon=ft.Icons.SAVE,
            on_click=self._ao_salvar_limite,
        )

        self.txt_resumo_geral = ft.Text("", size=13, color=ft.Colors.GREY_300)
        self.coluna_itens = ft.Column([], spacing=8)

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

    @staticmethod
    def _eh_nao_alocado(categoria: str | None) -> bool:
        return str(categoria or "").strip().casefold() in CATEGORIAS_NAO_ALOCADAS

    @staticmethod
    def _eh_categoria_contas_fixas(categoria: str | None) -> bool:
        return str(categoria or "").strip().casefold() in CATEGORIAS_CONTAS_FIXAS

    def _ao_salvar_limite(self, e):
        perfil_id = self.perfil_ativo_id[0]
        if not perfil_id:
            return

        categoria = (self.dd_categoria.value or "").strip()
        if self._eh_nao_alocado(categoria):
            mostrar_mensagem(
                self.page_ref,
                "⚠️ 'Não alocado' não possui limite mensal de orçamento.",
            )
            return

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

        if self._categoria_selecionada == categoria:
            self._categoria_selecionada = None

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

    @staticmethod
    def _calcular_total_contas_mes(contas_mes: list[dict] | None) -> float:
        total = 0.0
        for conta in contas_mes or []:
            if not isinstance(conta, dict):
                continue
            pago = bool(conta.get("pago", False))
            valor_bruto = conta.get("valor_efetivo") if pago else conta.get("valor", 0.0)
            if valor_bruto is None:
                valor_bruto = conta.get("valor", 0.0)
            try:
                total += max(0.0, float(valor_bruto or 0.0))
            except (TypeError, ValueError):
                continue
        return total

    def _incorporar_contas_fixas(
        self, itens: list[dict], perfil_id: int, mes_sel: int, ano_sel: int
    ) -> list[dict]:
        contas_mes = obter_contas_do_mes(perfil_id, mes_sel, ano_sel)
        total_contas_fixas = self._calcular_total_contas_mes(contas_mes)
        if total_contas_fixas <= 0:
            return itens

        itens_atualizados = []
        encontrou_contas_fixas = False

        for item in itens:
            novo_item = dict(item)
            cat_nome = str(novo_item.get("categoria", "") or "")
            if self._eh_categoria_contas_fixas(cat_nome):
                encontrou_contas_fixas = True
                gasto_atual = float(novo_item.get("gasto", 0.0) or 0.0)
                limite_atual = float(novo_item.get("limite", 0.0) or 0.0)
                novo_gasto = gasto_atual + total_contas_fixas
                novo_restante = limite_atual - novo_gasto
                novo_percentual = (novo_gasto / limite_atual * 100.0) if limite_atual > 0 else 0.0

                novo_item["gasto"] = novo_gasto
                novo_item["restante"] = novo_restante
                novo_item["percentual"] = novo_percentual
                novo_item["estourou"] = limite_atual > 0 and novo_gasto > limite_atual

            itens_atualizados.append(novo_item)

        if not encontrou_contas_fixas:
            itens_atualizados.append(
                {
                    "categoria": "Contas fixas",
                    "gasto": total_contas_fixas,
                    "limite": 0.0,
                    "restante": -total_contas_fixas,
                    "percentual": 0.0,
                    "estourou": False,
                    "nao_alocado": False,
                }
            )

        return itens_atualizados

    def _normalizar_itens_nao_alocados(self, itens: list[dict], mes_sel: int, ano_sel: int) -> list[dict]:
        resultado: list[dict] = []
        gasto_nao_alocado = 0.0
        ja_existe_bloco = False

        for item in itens:
            cat_nome = str(item.get("categoria", "") or "")
            if item.get("nao_alocado") or self._eh_nao_alocado(cat_nome):
                gasto_nao_alocado += float(item.get("gasto", 0.0) or 0.0)
                ja_existe_bloco = True
            else:
                resultado.append(item)

        # Garante que saídas sem categoria / marcadas como Não alocado no mês sejam somadas mesmo se o service não as incluiu
        if not ja_existe_bloco:
            for t in self._transacoes_cache or []:
                dt_raw = self._campo_transacao(t, "data") or self._campo_transacao(t, "data_dt")
                dt_obj = self._converter_data(dt_raw)
                if dt_obj is None or dt_obj.month != mes_sel or dt_obj.year != ano_sel:
                    continue
                tipo = str(self._campo_transacao(t, "tipo", "") or "").strip().casefold()
                if tipo == "entrada":
                    continue
                cat_t = self._campo_transacao(t, "categoria", "")
                if self._eh_nao_alocado(cat_t):
                    try:
                        gasto_nao_alocado += abs(float(self._campo_transacao(t, "valor", 0.0) or 0.0))
                    except (TypeError, ValueError):
                        pass

        if gasto_nao_alocado > 0 or ja_existe_bloco:
            resultado.append(
                {
                    "categoria": CATEGORIA_NAO_ALOCADO,
                    "gasto": gasto_nao_alocado,
                    "limite": 0.0,
                    "restante": 0.0,
                    "percentual": 0.0,
                    "estourou": False,
                    "nao_alocado": True,
                }
            )

        return resultado

    @staticmethod
    def _campo_transacao(t, nome: str, default=None):
        if isinstance(t, dict):
            return t.get(nome, default)
        return getattr(t, nome, default)

    @staticmethod
    def _converter_data(dt_raw):
        if dt_raw is None:
            return None
        if isinstance(dt_raw, datetime):
            return dt_raw.date()
        if isinstance(dt_raw, date):
            return dt_raw
        try:
            conv = extrair_data(dt_raw)
            if isinstance(conv, datetime):
                return conv.date()
            if isinstance(conv, date):
                return conv
        except Exception:
            pass
        if isinstance(dt_raw, str):
            for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                try:
                    return datetime.strptime(dt_raw.strip()[:10], fmt).date()
                except ValueError:
                    continue
        return None

    def _coletar_itens_categoria(
        self, categoria: str, mes_sel: int, ano_sel: int
    ) -> list[tuple[str, float]]:
        cat_alvo_norm = str(categoria or "").strip().casefold()
        eh_nao_alocado = self._eh_nao_alocado(categoria)
        itens_exibicao: list[tuple[str, float]] = []

        for t in self._transacoes_cache or []:
            dt_raw = self._campo_transacao(t, "data") or self._campo_transacao(t, "data_dt")
            dt_obj = self._converter_data(dt_raw)
            if dt_obj is None or dt_obj.month != mes_sel or dt_obj.year != ano_sel:
                continue

            tipo = str(self._campo_transacao(t, "tipo", "") or "").strip().casefold()
            if tipo == "entrada":
                continue

            cat_raw = str(self._campo_transacao(t, "categoria", "") or "").strip()
            cat_norm = cat_raw.casefold()

            if eh_nao_alocado:
                if not self._eh_nao_alocado(cat_raw):
                    continue
            else:
                if cat_norm != cat_alvo_norm:
                    continue

            desc = str(self._campo_transacao(t, "descricao", "") or "").strip() or "Sem descrição"
            try:
                valor = abs(float(self._campo_transacao(t, "valor", 0.0) or 0.0))
            except (TypeError, ValueError):
                valor = 0.0

            rotulo = f"{desc} ({dt_obj.strftime('%d/%m')})"
            itens_exibicao.append((rotulo, valor))

        if self._eh_categoria_contas_fixas(categoria) and self.perfil_ativo_id[0]:
            contas_mes = obter_contas_do_mes(self.perfil_ativo_id[0], mes_sel, ano_sel)
            for conta in contas_mes or []:
                if not isinstance(conta, dict):
                    continue
                nome_conta = str(conta.get("descricao") or conta.get("nome") or "Conta fixa").strip()
                pago = bool(conta.get("pago", False))
                valor_bruto = conta.get("valor_efetivo") if pago else conta.get("valor", 0.0)
                if valor_bruto is None:
                    valor_bruto = conta.get("valor", 0.0)
                try:
                    valor_conta = abs(float(valor_bruto or 0.0))
                except (TypeError, ValueError):
                    valor_conta = 0.0
                status_tag = "Pago" if pago else "Pendente"
                itens_exibicao.append((f"{nome_conta} ({status_tag})", valor_conta))

        return itens_exibicao

    def _fechar_detalhes_categoria(self, e=None):
        self._categoria_selecionada = None
        if self._ultimo_mes is not None and self._ultimo_ano is not None:
            self.atualizar(self._ultimo_mes, self._ultimo_ano)
        if self.page_ref:
            self.page_ref.update()

    def _ao_clicar_categoria(self, categoria: str):
        if self._categoria_selecionada == categoria:
            self._categoria_selecionada = None
        else:
            self._categoria_selecionada = categoria

        if self._ultimo_mes is not None and self._ultimo_ano is not None:
            self.atualizar(self._ultimo_mes, self._ultimo_ano)
        if self.page_ref:
            self.page_ref.update()

    def _construir_box_detalhes_categoria(self, categoria: str) -> ft.Container:
        mes_sel = self._ultimo_mes
        ano_sel = self._ultimo_ano
        itens = (
            self._coletar_itens_categoria(categoria, mes_sel, ano_sel)
            if mes_sel is not None and ano_sel is not None
            else []
        )

        if itens:
            linhas_detalhe = [
                ft.Row(
                    [
                        ft.Text(nome_item, size=14, color=ft.Colors.GREY_200),
                        ft.Text(
                            self.formatar_moeda(valor_item),
                            size=14,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.AMBER_400,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                )
                for nome_item, valor_item in itens
            ]
        else:
            linhas_detalhe = [
                ft.Text(
                    "Nenhum lançamento encontrado nesta categoria no período.",
                    size=13,
                    color=ft.Colors.GREY_400,
                )
            ]

        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(
                                f"{categoria}",
                                size=15,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.LIGHT_BLUE_300,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.CLOSE,
                                icon_size=18,
                                tooltip="Fechar detalhes",
                                on_click=self._fechar_detalhes_categoria,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    *linhas_detalhe,
                ],
                spacing=8,
            ),
            padding=14,
            margin=ft.Margin(left=0, right=0, top=0, bottom=4),
            border_radius=10,
            bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.WHITE),
            border=ft.Border.all(1, ft.Colors.WHITE_12),
        )

    def _construir_linha_categoria(self, item: dict) -> ft.Container:
        categoria = item["categoria"]
        gasto = float(item["gasto"])
        limite = float(item["limite"])
        restante = float(item["restante"])
        percentual = float(item["percentual"])
        nao_alocado = bool(item.get("nao_alocado") or self._eh_nao_alocado(categoria))
        estourou = False if nao_alocado else bool(item.get("estourou", limite > 0 and gasto > limite))
        perc_restante = (restante / limite * 100.0) if limite > 0 else 0.0

        if nao_alocado:
            cor_barra = ft.Colors.BLUE_GREY_400
            status_texto = f"{self.formatar_moeda(gasto)} não alocados"
            cor_status = ft.Colors.BLUE_GREY_300
            progresso_visual = 0.0
            resumo_valores = f"{self.formatar_moeda(gasto)} não alocados"
        else:
            if perc_restante >= 75.0:
                cor_barra = ft.Colors.GREEN_400
                cor_status = ft.Colors.GREEN_400
            elif perc_restante >= 50.0:
                cor_barra = ft.Colors.AMBER_400
                cor_status = ft.Colors.AMBER_400
            elif perc_restante >= 25.0:
                cor_barra = ft.Colors.ORANGE_400
                cor_status = ft.Colors.ORANGE_400
            else:
                cor_barra = ft.Colors.RED_400
                cor_status = ft.Colors.RED_400

            progresso_visual = min(max(percentual / 100.0, 0.0), 1.0)
            resumo_valores = (
                f"{self.formatar_moeda(gasto)} / {self.formatar_moeda(limite)} ({percentual:.1f}%)"
            )

            if estourou:
                status_texto = f"Estouro de {self.formatar_moeda(abs(restante))}"
            else:
                status_texto = f"Resta {self.formatar_moeda(restante)} ({perc_restante:.1f}%)"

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

        selecionada = self._categoria_selecionada == categoria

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
            bgcolor=ft.Colors.with_opacity(0.08 if selecionada else 0.04, ft.Colors.WHITE),
            border=ft.Border.all(1, ft.Colors.LIGHT_BLUE_300 if selecionada else ft.Colors.TRANSPARENT),
            on_click=lambda e, cat=categoria: self._ao_clicar_categoria(cat),
        )

    def atualizar(self, mes_sel: int, ano_sel: int):
        perfil_id = self.perfil_ativo_id[0]
        if not perfil_id:
            return

        self._ultimo_mes = mes_sel
        self._ultimo_ano = ano_sel

        orcamentos = listar_orcamentos_mes(perfil_id=perfil_id, mes=mes_sel, ano=ano_sel)
        transacoes = buscar_transacoes_do_perfil(perfil_id=perfil_id)
        self._transacoes_cache = list(transacoes or [])

        itens = calcular_resumo_orcamentos(orcamentos, transacoes, mes=mes_sel, ano=ano_sel)
        itens = self._incorporar_contas_fixas(itens, perfil_id, mes_sel, ano_sel)
        itens = self._normalizar_itens_nao_alocados(itens, mes_sel, ano_sel)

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
            if not bool(i.get("nao_alocado") or self._eh_nao_alocado(i.get("categoria")))
        ]

        total_gasto = sum(float(i["gasto"]) for i in itens_alocados)
        total_limite = sum(float(i["limite"]) for i in itens_alocados)
        self.txt_resumo_geral.value = (
            f"Consumido: {self.formatar_moeda(total_gasto)} de {self.formatar_moeda(total_limite)}"
        )

        controles_lista: list[ft.Control] = []
        for item in itens:
            cat_nome = item["categoria"]
            controles_lista.append(self._construir_linha_categoria(item))
            if self._categoria_selecionada == cat_nome:
                controles_lista.append(self._construir_box_detalhes_categoria(cat_nome))

        self.coluna_itens.controls = controles_lista