from datetime import date
import time
from dateutil.relativedelta import relativedelta
import flet as ft

from database.crud import (
    remover_transacao,
    salvar_transacao,
    alternar_status_pagamento,
    buscar_cartoes_do_perfil,
)
from views.components.dashboard.orcamento_categorias import CATEGORIAS_PADRAO
from views.components.lancamentos.tabelas_transacoes import gerar_linhas_tabela
from utils.ui_helpers import mostrar_mensagem


class AbaLancamentosGerais(ft.Container):
    """Aba dedicada aos lançamentos gerais (entradas e saídas)."""

    def __init__(
        self,
        page_ref,
        perfil_ativo_id,
        obter_periodo,
        on_atualizar,
        formatar_moeda_func,
        extrair_data_func,
        on_editar_transacao,
    ):
        super().__init__(padding=10, visible=True, expand=True)
        self.page_ref = page_ref
        self.perfil_ativo_id = perfil_ativo_id
        self.obter_periodo = obter_periodo
        self.on_atualizar = on_atualizar
        self.formatar = formatar_moeda_func
        self.extrair_data = extrair_data_func
        self.on_editar_transacao = on_editar_transacao
        self._handler_teclado_anterior = None

        self._construir_ui()

    def _construir_ui(self):
        # ==========================================================
        # 1. BARRA SUPERIOR (HISTÓRICO, FILTRO DE PAGAMENTO E AÇÃO)
        # ==========================================================
        altura_busca = 48
        altura_acao = 40

        self.campo_busca = ft.TextField(
            hint_text="Buscar",
            text_size=12,
            height=altura_busca,
            width=665,
            content_padding=ft.Padding(left=12, right=12, top=0, bottom=0),
            on_change=lambda e: self.on_atualizar(),
        )
        coluna_historico = ft.Column(
            [
                ft.Text("Histórico", size=13, weight=ft.FontWeight.BOLD),
                self.campo_busca,
            ],
            spacing=5,
        )

        self.dropdown_forma = ft.Dropdown(
            dense=True,
            text_size=12,
            width=120,
            content_padding=ft.Padding(left=10, right=8, top=0, bottom=0),
            options=[
                ft.dropdown.Option(o)
                for o in ["Todas", "Débito", "PIX", "Dinheiro", "Crédito"]
            ],
            value="Todas",
            on_select=lambda e: self.on_atualizar(),
        )
        coluna_pagamento = ft.Column(
            [
                ft.Text("Pagamento", size=13, weight=ft.FontWeight.BOLD),
                self.dropdown_forma,
            ],
            spacing=5,
        )

        self.btn_adicionar = ft.FilledButton(
            "Adicionar",
            icon=ft.Icons.ADD,
            height=altura_acao,
            bgcolor=ft.Colors.BLUE_600,
            color=ft.Colors.WHITE,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=20)),
            on_click=self.abrir_formulario,
        )

        barra_topo = ft.Row(
            [
                coluna_historico,
                coluna_pagamento,
                self.btn_adicionar,
            ],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.END,
        )

        # ==========================================================
        # 2. FORMULÁRIO DE NOVO LANÇAMENTO (RECOLHÍVEL)
        # ==========================================================
        self.btn_fechar = ft.IconButton(
            icon=ft.Icons.CLOSE,
            tooltip="Fechar formulário",
            on_click=self.fechar_formulario,
        )

        # Campos básicos (data, descrição, valor, categoria e tipo)
        self.txt_data = ft.TextField(
            label="Dia",
            value=f"{date.today().day:02d}",
            width=68,
            hint_text="DD",
            text_size=12,
            on_submit=self.salvar,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.txt_descricao = ft.TextField(
            label="Descrição",
            width=185,
            hint_text="Ex: Mercado, aluguel...",
            text_size=12,
            on_submit=self.salvar,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.txt_valor = ft.TextField(
            label="Valor",
            width=110,
            hint_text="0,00",
            text_size=12,
            keyboard_type=ft.KeyboardType.NUMBER,
            on_submit=self.salvar,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.dropdown_categoria = ft.Dropdown(
            label="Categoria",
            width=145,
            text_size=12,
            value=CATEGORIAS_PADRAO[0] if CATEGORIAS_PADRAO else "Outros",
            options=[ft.dropdown.Option(c) for c in CATEGORIAS_PADRAO],
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.dropdown_tipo = ft.Dropdown(
            label="Tipo",
            width=110,
            text_size=12,
            value="Saída",
            options=[ft.dropdown.Option(o) for o in ["Entrada", "Saída"]],
            on_select=self._ao_mudar_tipo,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )

        # Campos de pagamento, cartão e parcelamento
        self.chk_pago = ft.Checkbox(label="Pago", value=True, visible=True)
        self.dropdown_pagamento = ft.Dropdown(
            label="Pagamento",
            width=130,
            text_size=12,
            value="PIX",
            options=[
                ft.dropdown.Option(o)
                for o in ["Dinheiro", "PIX", "Débito", "Crédito"]
            ],
            on_select=self._ao_mudar_pagamento,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.dropdown_cartao = ft.Dropdown(
            label="Cartão",
            width=165,
            text_size=12,
            options=[],
            visible=False,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.chk_parcelar = ft.Checkbox(
            label="Parcelar",
            value=False,
            visible=False,
            on_change=self._ao_mudar_parcelar,
        )
        self.dropdown_parcelas = ft.Dropdown(
            label="Parcelas",
            width=95,
            text_size=12,
            value="2",
            options=[ft.dropdown.Option(str(i)) for i in range(2, 25)],
            visible=False,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )

        # Ação de salvar formulário
        self.btn_salvar = ft.FilledButton(
            "Salvar",
            icon=ft.Icons.SAVE,
            height=42,
            bgcolor=ft.Colors.BLUE_600,
            color=ft.Colors.WHITE,
            on_click=self.salvar,
        )

        linha_campos = ft.Row(
            [
                self.txt_data,
                self.txt_descricao,
                self.txt_valor,
                self.dropdown_categoria,
                self.dropdown_tipo,
                self.chk_pago,
                self.dropdown_pagamento,
                self.dropdown_cartao,
                self.chk_parcelar,
                self.dropdown_parcelas,
                self.btn_salvar,
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            wrap=False,
            scroll=ft.ScrollMode.AUTO,
        )

        self.painel_formulario = ft.Column(
            [
                ft.Row([self.btn_fechar], alignment=ft.MainAxisAlignment.END),
                linha_campos,
            ],
            spacing=6,
            visible=False,
        )

        # ==========================================================
        # 3. TABELA DE LANÇAMENTOS E MONTAGEM FINAL
        # ==========================================================
        self.tabela = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text(c))
                for c in ["Data", "Descrição", "Tipo", "Status", "Pagamento", "Valor", "Ações"]
            ],
            rows=[],
        )

        self.content = ft.Column(
            [
                barra_topo,
                self.painel_formulario,
                ft.Column(
                    [ft.Row([self.tabela], scroll=ft.ScrollMode.AUTO)],
                    scroll=ft.ScrollMode.AUTO,
                    expand=True,
                ),
            ],
            scroll=ft.ScrollMode.AUTO,
            spacing=10,
            expand=True,
        )

    def _carregar_opcoes_cartoes(self):
        perfil_id = self.perfil_ativo_id[0] if self.perfil_ativo_id else None
        cartoes = buscar_cartoes_do_perfil(perfil_id) if perfil_id else []
        valor_atual = self.dropdown_cartao.value
        novas_opcoes = [ft.dropdown.Option(key=str(c.id), text=c.nome) for c in cartoes]
        self.dropdown_cartao.options = novas_opcoes

        ids_validos = {o.key for o in novas_opcoes}
        if valor_atual in ids_validos:
            self.dropdown_cartao.value = valor_atual
        elif novas_opcoes:
            self.dropdown_cartao.value = novas_opcoes[0].key
        else:
            self.dropdown_cartao.value = None

    def _atualizar_visibilidade_cartao_e_parcelas(self):
        eh_saida = (self.dropdown_tipo.value or "Saída") == "Saída"
        forma = self.dropdown_pagamento.value or "PIX"
        eh_cartao = eh_saida and forma in ("Crédito", "Débito")
        eh_credito = eh_saida and forma == "Crédito"

        if eh_cartao:
            self._carregar_opcoes_cartoes()

        self.dropdown_cartao.visible = eh_cartao
        self.chk_parcelar.visible = eh_credito
        if not eh_credito:
            self.chk_parcelar.value = False
        self.dropdown_parcelas.visible = eh_credito and bool(self.chk_parcelar.value)

    def _ao_tecla_pressionada(self, e: ft.KeyboardEvent):
        if not self.painel_formulario.visible:
            return
        if e.key == "Enter":
            self.salvar(e)
        elif e.key == "Escape":
            self.fechar_formulario(e)

    def _ativar_atalhos_teclado(self):
        if self.page_ref and self.page_ref.on_keyboard_event != self._ao_tecla_pressionada:
            self._handler_teclado_anterior = self.page_ref.on_keyboard_event
            self.page_ref.on_keyboard_event = self._ao_tecla_pressionada

    def _restaurar_atalhos_teclado(self):
        if self.page_ref and self.page_ref.on_keyboard_event == self._ao_tecla_pressionada:
            self.page_ref.on_keyboard_event = self._handler_teclado_anterior
            self._handler_teclado_anterior = None

    def obter_filtros(self):
        busca = (self.campo_busca.value or "").strip().lower()
        forma = self.dropdown_forma.value or "Todas"
        return busca, forma

    async def abrir_formulario(self, e=None):
        self.painel_formulario.visible = True
        self.btn_adicionar.visible = False
        self._atualizar_visibilidade_cartao_e_parcelas()
        self._ativar_atalhos_teclado()
        if self.page_ref:
            self.page_ref.update()
            await self.txt_data.focus()

    def fechar_formulario(self, e=None):
        self.painel_formulario.visible = False
        self.btn_adicionar.visible = True
        self._restaurar_atalhos_teclado()
        if self.page_ref:
            self.page_ref.update()

    def _ao_mudar_tipo(self, e=None):
        eh_saida = self.dropdown_tipo.value == "Saída"
        self.chk_pago.visible = eh_saida
        if not eh_saida:
            self.chk_pago.value = True
        self._atualizar_visibilidade_cartao_e_parcelas()
        if self.page_ref:
            self.page_ref.update()

    def _ao_mudar_pagamento(self, e=None):
        self._atualizar_visibilidade_cartao_e_parcelas()
        if self.page_ref:
            self.page_ref.update()

    def _ao_mudar_parcelar(self, e=None):
        self._atualizar_visibilidade_cartao_e_parcelas()
        if self.page_ref:
            self.page_ref.update()

    def _parse_valor_moeda(self, raw_valor: str) -> float:
        limpo = (
            str(raw_valor or "")
            .replace("R$", "")
            .replace("r$", "")
            .replace(" ", "")
            .strip()
        )
        if not limpo:
            raise ValueError("VALOR_VAZIO")

        if "," in limpo:
            limpo = limpo.replace(".", "").replace(",", ".")

        return float(limpo)

    def salvar(self, e=None):
        agora = time.monotonic()
        if agora - getattr(self, "_ultimo_salvar_em", 0.0) < 0.25:
            return
        self._ultimo_salvar_em = agora

        try:
            if not self.perfil_ativo_id[0]:
                mostrar_mensagem(self.page_ref, "❌ Selecione um perfil primeiro!")
                return

            mes, ano = self.obter_periodo()
            dia_str = (self.txt_data.value or "").strip()
            if not dia_str.isdigit():
                mostrar_mensagem(self.page_ref, "❌ Informe um dia válido!")
                return

            dia = int(dia_str)
            dt = date(ano, mes, dia)

            desc = (self.txt_descricao.value or "").strip()
            try:
                val = self._parse_valor_moeda(self.txt_valor.value)
            except ValueError:
                mostrar_mensagem(self.page_ref, "❌ Preencha descrição e um valor maior que zero!")
                return

            if not desc or val <= 0:
                mostrar_mensagem(self.page_ref, "❌ Preencha descrição e um valor maior que zero!")
                return

            categoria_sel = self.dropdown_categoria.value or (
                CATEGORIAS_PADRAO[0] if CATEGORIAS_PADRAO else "Outros"
            )
            tipo_lanc = self.dropdown_tipo.value or "Saída"
            forma_pgto = self.dropdown_pagamento.value or "PIX"

            cartao_id = None
            if tipo_lanc == "Saída" and forma_pgto in ("Crédito", "Débito"):
                if self.dropdown_cartao.value:
                    cartao_id = int(self.dropdown_cartao.value)
                else:
                    cartoes = buscar_cartoes_do_perfil(self.perfil_ativo_id[0])
                    if cartoes:
                        cartao_id = cartoes[0].id

            parcelado = (
                tipo_lanc == "Saída"
                and forma_pgto == "Crédito"
                and bool(self.chk_parcelar.value)
            )
            qtd_parcelas = int(self.dropdown_parcelas.value or 2) if parcelado else 1

            if qtd_parcelas > 1:
                valor_base = round(val / qtd_parcelas, 2)
                soma_anteriores = 0.0
                for idx in range(1, qtd_parcelas + 1):
                    if idx < qtd_parcelas:
                        valor_parcela = valor_base
                        soma_anteriores += valor_parcela
                    else:
                        valor_parcela = round(val - soma_anteriores, 2)

                    dt_parcela = dt + relativedelta(months=idx - 1)
                    salvar_transacao(
                        descricao=f"{desc} ({idx}/{qtd_parcelas})",
                        valor=valor_parcela,
                        tipo=tipo_lanc,
                        forma_pagamento=forma_pgto,
                        data_dt=dt_parcela,
                        perfil_id=self.perfil_ativo_id[0],
                        cartao_id=cartao_id,
                        categoria=categoria_sel,
                    )
            else:
                salvar_transacao(
                    descricao=desc,
                    valor=val,
                    tipo=tipo_lanc,
                    forma_pagamento=forma_pgto,
                    data_dt=dt,
                    perfil_id=self.perfil_ativo_id[0],
                    cartao_id=cartao_id,
                    categoria=categoria_sel,
                )

            self.txt_descricao.value = ""
            self.txt_valor.value = ""
            self.chk_parcelar.value = False
            self._atualizar_visibilidade_cartao_e_parcelas()

            mostrar_mensagem(self.page_ref, "✅ Lançamento adicionado com sucesso!")
            self.on_atualizar()
            if self.page_ref:
                self.page_ref.run_task(self.txt_descricao.focus)
        except Exception as ex:
            mostrar_mensagem(self.page_ref, f"❌ Erro ao adicionar lançamento: {ex}")
        finally:
            self._salvando = False

    def _ao_mudar_pago(self, transacao_id, novo_status):
        alternar_status_pagamento(transacao_id, novo_status)
        self.on_atualizar()

    def _atualizar_tabela_seguro(self):
        try:
            self.tabela.update()
        except RuntimeError:
            pass

    def _excluir(self, transacao_id):
        if remover_transacao(transacao_id):
            mostrar_mensagem(self.page_ref, "✅ Transação removida!")
            self.on_atualizar()

    def _chave_transacao(self, t):
        t_id = t.get("id") if isinstance(t, dict) else getattr(t, "id", None)
        if t_id is not None:
            return ("id", t_id)

        if isinstance(t, dict):
            return (
                "fallback",
                t.get("data"),
                t.get("descricao"),
                t.get("tipo"),
                t.get("forma_pagamento"),
                t.get("valor"),
            )
        return (
            "fallback",
            getattr(t, "data", None),
            getattr(t, "descricao", None),
            getattr(t, "tipo", None),
            getattr(t, "forma_pagamento", None),
            getattr(t, "valor", None),
        )

    def atualizar(self, dados: dict):
        self._carregar_opcoes_cartoes()
        self.tabela.rows = []
        if not dados:
            self._atualizar_tabela_seguro()
            return

        fonte_linhas = dados.get("transacoes_tabela_gerais")
        if fonte_linhas is None:
            fonte_linhas = dados.get("transacoes_mes")
        if fonte_linhas is None:
            fonte_linhas = dados.get("transacoes_todas", [])

        busca, forma = self.obter_filtros()
        forma_norm = (forma or "Todas").strip().lower()

        vistas = set()
        transacoes_unicas = []
        for t in fonte_linhas or []:
            chave = self._chave_transacao(t)
            if chave in vistas:
                continue

            desc_t = str(
                t.get("descricao", "") if isinstance(t, dict) else getattr(t, "descricao", "")
            ).lower()
            forma_t = str(
                t.get("forma_pagamento", "")
                if isinstance(t, dict)
                else getattr(t, "forma_pagamento", "")
            ).strip().lower()

            if busca and busca not in desc_t:
                continue
            if forma_norm not in ("", "todas") and forma_t != forma_norm:
                continue

            vistas.add(chave)
            transacoes_unicas.append(t)

        self.tabela.rows = gerar_linhas_tabela(
            transacoes_unicas,
            self.on_editar_transacao,
            self._excluir,
            self.extrair_data,
            self.formatar,
            modo_cartao=False,
            on_mudar_status_pago_cb=self._ao_mudar_pago,
        )
        self._atualizar_tabela_seguro()