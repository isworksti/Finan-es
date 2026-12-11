from datetime import date, datetime
from pathlib import Path
import time
from dateutil.relativedelta import relativedelta
import flet as ft

from database.crud import (
    remover_transacao,
    remover_transacoes_em_lote,
    salvar_comprovante_transacao,
    salvar_transacao,
    alternar_status_pagamento,
    buscar_cartoes_do_perfil,
)
from views.components.dashboard.orcamento_categorias import (
    CATEGORIA_NAO_ALOCADO,
    CATEGORIAS_PADRAO,
)
from views.components.lancamentos.tabelas_transacoes import gerar_linhas_tabela
from views.dialogs.visualizar_transacao_dialog import VisualizarTransacaoDialog
from utils.ui_helpers import mostrar_mensagem

CATEGORIA_POUPANCA_INVESTIMENTO = "Poupança/Investimento"
CATEGORIAS_NOVAS = ["Vestimenta", "Autocuidado", CATEGORIA_NAO_ALOCADO]
CATEGORIAS_ENTRADA = ["Pagamento", "Dreadlocks / Manutenção", "Extra"]
EXTENSOES_COMPROVANTE = ["pdf", "png", "jpg", "jpeg", "webp"]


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
        self.ids_selecionados: set[int] = set()
        self._ids_visiveis: list[int] = []
        self._ultimo_dados: dict = {}
        self._arquivo_comprovante_path: str | None = None

        # Estado de ordenação da tabela (índice 1 = "Data", começa do último para o primeiro)
        self._coluna_ordenacao: int | None = 1
        self._ordem_ascendente: bool = False

        self._construir_ui()
        self._configurar_dialogo_visualizacao()

    def _configurar_dialogo_visualizacao(self):
        self.dialog_visualizar = VisualizarTransacaoDialog(
            page_ref=self.page_ref,
            formatar_moeda_func=self.formatar,
            on_editar_cb=self.on_editar_transacao,
            on_anexar_cb=self._ao_clicar_anexar_item,
        )
        if self.page_ref and self.dialog_visualizar not in self.page_ref.overlay:
            self.page_ref.overlay.append(self.dialog_visualizar)

    def _abrir_visualizacao_rapida(self, transacao):
        if hasattr(self, "dialog_visualizar") and self.dialog_visualizar:
            self.dialog_visualizar.abrir(transacao)

    def _montar_opcoes_categorias(self, categorias_extras: list[str] | None = None) -> list[str]:
        tipo_atual = (
            getattr(self, "dropdown_tipo", None).value
            if getattr(self, "dropdown_tipo", None) is not None
            else "Saída"
        )
        if tipo_atual == "Entrada":
            nomes_entrada: list[str] = []
            for origem in (CATEGORIAS_ENTRADA, categorias_extras or []):
                for item in origem:
                    limpo = (item or "").strip()
                    if limpo and limpo not in nomes_entrada:
                        nomes_entrada.append(limpo)
            return nomes_entrada or list(CATEGORIAS_ENTRADA)

        nomes: list[str] = []
        for origem in (
            CATEGORIAS_PADRAO or [],
            CATEGORIAS_NOVAS,
            [CATEGORIA_POUPANCA_INVESTIMENTO],
            categorias_extras or [],
        ):
            for item in origem:
                limpo = (item or "").strip()
                if limpo and limpo not in nomes:
                    nomes.append(limpo)
        return nomes or ["Outros", *CATEGORIAS_NOVAS, CATEGORIA_POUPANCA_INVESTIMENTO]

    def _atualizar_opcoes_categorias(self, categorias_extras: list[str] | None = None):
        valor_atual = self.dropdown_categoria.value
        nomes = self._montar_opcoes_categorias(categorias_extras)
        self.dropdown_categoria.options = [ft.dropdown.Option(n) for n in nomes]
        if valor_atual in nomes:
            self.dropdown_categoria.value = valor_atual
        elif nomes:
            self.dropdown_categoria.value = nomes[0]

    def _definir_comprovante_novo(self, caminho: str | None):
        self._arquivo_comprovante_path = caminho
        if caminho:
            self.txt_arquivo_anexo.value = Path(caminho).name
            self.txt_arquivo_anexo.visible = True
            self.btn_anexar_novo.text = "Trocar"
        else:
            self.txt_arquivo_anexo.value = ""
            self.txt_arquivo_anexo.visible = False
            self.btn_anexar_novo.text = "Anexar"

        if self.page_ref:
            self.page_ref.update()

    async def _escolher_comprovante_novo(self, e=None):
        arquivos = await self._file_picker.pick_files(
            dialog_title="Selecionar comprovante (PDF ou imagem)",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=EXTENSOES_COMPROVANTE,
            allow_multiple=False,
        )
        if arquivos:
            caminho = getattr(arquivos[0], "path", None)
            if caminho:
                self._definir_comprovante_novo(caminho)

    def _ao_clicar_anexar_item(self, transacao_id: int):
        if self.page_ref and transacao_id:
            self.page_ref.run_task(self._anexar_em_transacao_existente, transacao_id)

    async def _anexar_em_transacao_existente(self, transacao_id: int):
        if not transacao_id:
            return
        arquivos = await self._file_picker.pick_files(
            dialog_title="Selecionar comprovante (PDF ou imagem)",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=EXTENSOES_COMPROVANTE,
            allow_multiple=False,
        )
        if not arquivos:
            return

        caminho = getattr(arquivos[0], "path", None)
        if not caminho:
            mostrar_mensagem(self.page_ref, "⚠️ Não foi possível ler o caminho do arquivo.")
            return

        try:
            salvo = salvar_comprovante_transacao(
                transacao_id=int(transacao_id),
                caminho_arquivo=caminho,
            )
            if salvo:
                mostrar_mensagem(self.page_ref, "✅ Comprovante anexado ao lançamento!")
                self.on_atualizar()
            else:
                mostrar_mensagem(self.page_ref, "⚠️ Não foi possível anexar o comprovante.")
        except Exception as ex:
            mostrar_mensagem(self.page_ref, f"❌ {ex}")

    def _atualizar_botao_lote(self):
        qtd = len(self.ids_selecionados)
        self.btn_excluir_lote.disabled = qtd == 0
        self.btn_excluir_lote.text = (
            f"Excluir Varios ({qtd})" if qtd > 0 else "Excluir Varios"
        )
        todos_visiveis = (
            bool(self._ids_visiveis)
            and all(tid in self.ids_selecionados for tid in self._ids_visiveis)
        )
        self.chk_selecionar_todos.value = todos_visiveis

    def _toggle_selecao(self, transacao_id: int, marcado: bool):
        if marcado:
            self.ids_selecionados.add(transacao_id)
        else:
            self.ids_selecionados.discard(transacao_id)
        self._atualizar_botao_lote()
        if self.page_ref:
            self.page_ref.update()

    def _ao_selecionar_todos(self, e):
        marcado = bool(e.control.value)
        if marcado:
            self.ids_selecionados.update(self._ids_visiveis)
        else:
            for tid in self._ids_visiveis:
                self.ids_selecionados.discard(tid)
        self._atualizar_botao_lote()
        if self.page_ref:
            self.page_ref.update()
        self.on_atualizar()

    def _fechar_dialogo(self, dialogo: ft.AlertDialog):
        page = self.page_ref
        if not page:
            return
        if hasattr(page, "close"):
            page.close(dialogo)
        else:
            dialogo.open = False
            page.update()

    def _executar_exclusao_lote(self, dialogo: ft.AlertDialog | None = None):
        if dialogo is not None:
            self._fechar_dialogo(dialogo)
        if not self.ids_selecionados:
            return

        removidos = remover_transacoes_em_lote(list(self.ids_selecionados))
        self.ids_selecionados.clear()
        self._atualizar_botao_lote()
        mostrar_mensagem(self.page_ref, f"✅ {removidos} lançamento(s) removido(s)!")
        self.on_atualizar()

    def _excluir_selecionados(self, _=None):
        qtd = len(self.ids_selecionados)
        if qtd == 0:
            return

        page = self.page_ref
        if not page:
            self._executar_exclusao_lote()
            return

        dialogo = ft.AlertDialog(
            modal=True,
            title=ft.Text("Confirmar exclusão em lote"),
            content=ft.Text(
                f"Deseja realmente excluir {qtd} lançamento(s) selecionado(s)? "
                "Essa ação não pode ser desfeita."
            ),
            actions=[
                ft.TextButton(
                    "Cancelar",
                    on_click=lambda e: self._fechar_dialogo(dialogo),
                ),
                ft.FilledButton(
                    "Excluir",
                    icon=ft.Icons.DELETE,
                    bgcolor=ft.Colors.RED_600,
                    color=ft.Colors.WHITE,
                    on_click=lambda e: self._executar_exclusao_lote(dialogo),
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

        if hasattr(page, "open"):
            page.open(dialogo)
        else:
            if dialogo not in page.overlay:
                page.overlay.append(dialogo)
            dialogo.open = True
            page.update()

    def _campo_transacao(self, t, nome: str, default=None):
        if isinstance(t, dict):
            return t.get(nome, default)
        return getattr(t, nome, default)

    def _normalizar_data_ordenacao(self, dt_raw) -> tuple[int, int, int, int]:
        if dt_raw is None:
            return (0, 0, 0, 0)
        if isinstance(dt_raw, datetime):
            return (1, dt_raw.year, dt_raw.month, dt_raw.day)
        if isinstance(dt_raw, date):
            return (1, dt_raw.year, dt_raw.month, dt_raw.day)
        if self.extrair_data:
            try:
                dt_conv = self.extrair_data(dt_raw)
                if isinstance(dt_conv, datetime):
                    return (1, dt_conv.year, dt_conv.month, dt_conv.day)
                if isinstance(dt_conv, date):
                    return (1, dt_conv.year, dt_conv.month, dt_conv.day)
            except Exception:
                pass
        if isinstance(dt_raw, str):
            for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                try:
                    dt_p = datetime.strptime(dt_raw.strip()[:10], fmt).date()
                    return (1, dt_p.year, dt_p.month, dt_p.day)
                except ValueError:
                    continue
        return (0, 0, 0, 0)

    def _chave_ordenacao(self, t, col_index: int):
        if col_index == 1:  # Data
            dt_val = self._campo_transacao(t, "data") or self._campo_transacao(t, "data_dt")
            return self._normalizar_data_ordenacao(dt_val)
        if col_index == 2:  # Descrição
            return str(self._campo_transacao(t, "descricao", "") or "").strip().lower()
        if col_index == 3:  # Tipo
            return str(self._campo_transacao(t, "tipo", "") or "").strip().lower()
        if col_index == 4:  # Status (Pago)
            pago = bool(self._campo_transacao(t, "pago", True))
            return 1 if pago else 0
        if col_index == 5:  # Categoria
            return str(self._campo_transacao(t, "categoria", "") or "").strip().lower()
        if col_index == 6:  # Método (forma_pagamento)
            return str(self._campo_transacao(t, "forma_pagamento", "") or "").strip().lower()
        if col_index == 7:  # Valor
            try:
                return float(self._campo_transacao(t, "valor", 0.0) or 0.0)
            except (TypeError, ValueError):
                return 0.0
        return 0

    def _ao_ordenar_coluna(self, e, col_fallback: int | None = None):
        col_idx = getattr(e, "column_index", None)
        if col_idx is None:
            col_idx = col_fallback
        if col_idx is None:
            return

        if self._coluna_ordenacao == col_idx:
            self._ordem_ascendente = not self._ordem_ascendente
        else:
            self._coluna_ordenacao = col_idx
            self._ordem_ascendente = False

        self.tabela.sort_column_index = self._coluna_ordenacao
        self.tabela.sort_ascending = self._ordem_ascendente
        self.atualizar(self._ultimo_dados)

    def _construir_ui(self):
        altura_busca = 48
        altura_acao = 40

        self._file_picker = ft.FilePicker()
        if self.page_ref and hasattr(self.page_ref, "services"):
            if self._file_picker not in self.page_ref.services:
                self.page_ref.services.append(self._file_picker)
        elif self.page_ref and self._file_picker not in self.page_ref.overlay:
            self.page_ref.overlay.append(self._file_picker)

        self.campo_busca = ft.TextField(
            hint_text="Buscar",
            text_size=12,
            height=altura_busca,
            width=665,
            content_padding=ft.Padding(left=12, right=12, top=0, bottom=0),
            on_change=lambda e: self.on_atualizar(),
        )
        self.coluna_historico = ft.Column(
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
        self.coluna_pagamento = ft.Column(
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

        self.btn_excluir_lote = ft.FilledButton(
            "Excluir Varios",
            icon=ft.Icons.DELETE_SWEEP,
            height=altura_acao,
            bgcolor=ft.Colors.RED_400,
            color=ft.Colors.WHITE,
            disabled=True,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=20)),
            on_click=self._excluir_selecionados,
        )

        self.barra_topo = ft.Row(
            [
                self.coluna_historico,
                self.coluna_pagamento,
                self.btn_adicionar,
                self.btn_excluir_lote,
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.END,
            visible=True,
        )

        self.btn_fechar = ft.IconButton(
            icon=ft.Icons.CLOSE,
            tooltip="Fechar formulário",
            width=34,
            height=34,
            padding=0,
            on_click=self.fechar_formulario,
        )

        self.txt_data = ft.TextField(
            label="Dia",
            value=f"{date.today().day:02d}",
            width=66,
            hint_text="DD",
            text_size=10,
            on_submit=self.salvar,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.txt_descricao = ft.TextField(
            label="Descrição",
            width=185,
            hint_text="Ex: Mercado, aluguel...",
            text_size=10,
            on_submit=self.salvar,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.txt_valor = ft.TextField(
            label="Valor",
            width=110,
            hint_text="0,00",
            text_size=10,
            keyboard_type=ft.KeyboardType.NUMBER,
            on_submit=self.salvar,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        self.dropdown_tipo = ft.Dropdown(
            label="Tipo",
            width=108,
            text_size=10,
            value="Saída",
            options=[ft.dropdown.Option(o) for o in ["Entrada", "Saída"]],
            on_select=self._ao_mudar_tipo,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )
        categorias_iniciais = self._montar_opcoes_categorias()
        self.dropdown_categoria = ft.Dropdown(
            label="Categoria",
            width=185,
            text_size=10,
            value=categorias_iniciais[0] if categorias_iniciais else "Outros",
            options=[ft.dropdown.Option(c) for c in categorias_iniciais],
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )

        self.chk_pago = ft.Checkbox(label="Pago", value=True, visible=True)
        self.dropdown_pagamento = ft.Dropdown(
            label="Pagamento",
            width=130,
            text_size=10,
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
            width=155,
            text_size=10,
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
            width=92,
            text_size=10,
            value="2",
            options=[ft.dropdown.Option(str(i)) for i in range(2, 25)],
            visible=False,
            content_padding=ft.Padding(left=10, right=10, top=10, bottom=10),
        )

        self.btn_anexar_novo = ft.OutlinedButton(
            "Anexar",
            icon=ft.Icons.ATTACH_FILE,
            height=40,
            tooltip="Anexar comprovante (PDF ou imagem)",
            on_click=self._escolher_comprovante_novo,
        )
        self.txt_arquivo_anexo = ft.Text(
            "",
            size=10,
            color=ft.Colors.LIGHT_BLUE_300,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
            visible=False,
        )

        self.btn_salvar = ft.FilledButton(
            "Salvar",
            icon=ft.Icons.SAVE,
            height=40,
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
                self.btn_anexar_novo,
                self.txt_arquivo_anexo,
                self.btn_salvar,
                self.btn_fechar,
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            wrap=False,
            scroll=ft.ScrollMode.AUTO,
        )

        self.painel_formulario = ft.Container(
            content=ft.Column([linha_campos], spacing=0),
            padding=ft.Padding(top=10, bottom=2, left=0, right=0),
            visible=False,
        )

        self.chk_selecionar_todos = ft.Checkbox(
            value=False,
            on_change=self._ao_selecionar_todos,
        )
        colunas_ordenaveis = [
            "Data",
            "Descrição",
            "Tipo",
            "Status",
            "Categoria",
            "Método",
            "Valor",
        ]
        self.tabela = ft.DataTable(
            sort_column_index=self._coluna_ordenacao,
            sort_ascending=self._ordem_ascendente,
            columns=[
                ft.DataColumn(self.chk_selecionar_todos),
                *[
                    ft.DataColumn(
                        ft.Text(c),
                        numeric=(c == "Valor"),
                        on_sort=lambda e, idx=i + 1: self._ao_ordenar_coluna(e, idx),
                    )
                    for i, c in enumerate(colunas_ordenaveis)
                ],
                ft.DataColumn(ft.Text("Ações")),
            ],
            rows=[],
        )

        self.content = ft.Column(
            [
                self.barra_topo,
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
        self.barra_topo.visible = False
        self.painel_formulario.visible = True
        self._atualizar_opcoes_categorias()
        self._atualizar_visibilidade_cartao_e_parcelas()
        self._ativar_atalhos_teclado()
        if self.page_ref:
            self.page_ref.update()
            await self.txt_data.focus()

    def fechar_formulario(self, e=None):
        self.painel_formulario.visible = False
        self.barra_topo.visible = True
        self._definir_comprovante_novo(None)
        self._restaurar_atalhos_teclado()
        if self.page_ref:
            self.page_ref.update()

    def _ao_mudar_tipo(self, e=None):
        eh_saida = self.dropdown_tipo.value == "Saída"
        self.chk_pago.visible = eh_saida
        if not eh_saida:
            self.chk_pago.value = True
        self._atualizar_opcoes_categorias()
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

            tipo_lanc = self.dropdown_tipo.value or "Saída"
            categoria_padrao_tipo = (
                CATEGORIAS_ENTRADA[0] if tipo_lanc == "Entrada" else CATEGORIA_NAO_ALOCADO
            )
            categoria_sel = self.dropdown_categoria.value or categoria_padrao_tipo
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

            transacoes_criadas = []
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
                    criada = salvar_transacao(
                        descricao=f"{desc} ({idx}/{qtd_parcelas})",
                        valor=valor_parcela,
                        tipo=tipo_lanc,
                        forma_pagamento=forma_pgto,
                        data_dt=dt_parcela,
                        perfil_id=self.perfil_ativo_id[0],
                        cartao_id=cartao_id,
                        categoria=categoria_sel,
                    )
                    if criada:
                        transacoes_criadas.append(criada)
            else:
                criada = salvar_transacao(
                    descricao=desc,
                    valor=val,
                    tipo=tipo_lanc,
                    forma_pagamento=forma_pgto,
                    data_dt=dt,
                    perfil_id=self.perfil_ativo_id[0],
                    cartao_id=cartao_id,
                    categoria=categoria_sel,
                )
                if criada:
                    transacoes_criadas.append(criada)

            comprovante_pendente = self._arquivo_comprovante_path
            self._definir_comprovante_novo(None)

            if comprovante_pendente and transacoes_criadas:
                primeira_tx = transacoes_criadas[0]
                tx_id = (
                    primeira_tx.get("id")
                    if isinstance(primeira_tx, dict)
                    else getattr(primeira_tx, "id", None)
                )
                if tx_id:
                    try:
                        salvar_comprovante_transacao(
                            transacao_id=int(tx_id),
                            caminho_arquivo=comprovante_pendente,
                        )
                    except Exception as ex_anexo:
                        mostrar_mensagem(
                            self.page_ref,
                            f"⚠️ Lançamento salvo, mas houve erro no anexo: {ex_anexo}",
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
        self.ids_selecionados.discard(transacao_id)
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

    def _extrair_id(self, t) -> int | None:
        raw_id = t.get("id") if isinstance(t, dict) else getattr(t, "id", None)
        return int(raw_id) if raw_id is not None else None

    def atualizar(self, dados: dict):
        self._ultimo_dados = dados or {}
        self._carregar_opcoes_cartoes()
        self._atualizar_opcoes_categorias()
        self.tabela.rows = []
        self._ids_visiveis = []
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

        if self._coluna_ordenacao is not None:
            transacoes_unicas.sort(
                key=lambda item: self._chave_ordenacao(item, self._coluna_ordenacao),
                reverse=not self._ordem_ascendente,
            )

        self.tabela.sort_column_index = self._coluna_ordenacao
        self.tabela.sort_ascending = self._ordem_ascendente

        linhas_base = gerar_linhas_tabela(
            transacoes_unicas,
            self.on_editar_transacao,
            self._excluir,
            self.extrair_data,
            self.formatar,
            modo_cartao=False,
            on_mudar_status_pago_cb=self._ao_mudar_pago,
            on_anexar_cb=self._ao_clicar_anexar_item,
            on_visualizar_cb=self._abrir_visualizacao_rapida,
        )

        linhas_com_selecao = []
        for t, linha in zip(transacoes_unicas, linhas_base):
            tid = self._extrair_id(t)
            cat_texto = (
                str(self._campo_transacao(t, "categoria", "") or "").strip()
                or CATEGORIA_NAO_ALOCADO
            )
            celula_categoria = ft.DataCell(
                ft.Text(cat_texto, size=12, color=ft.Colors.GREY_300)
            )

            celulas_linha = list(linha.cells)
            celulas_linha.insert(4, celula_categoria)

            if tid is not None:
                self._ids_visiveis.append(tid)
                chk = ft.Checkbox(
                    value=tid in self.ids_selecionados,
                    on_change=lambda e, item_id=tid: self._toggle_selecao(
                        item_id, bool(e.control.value)
                    ),
                )
                celula_chk = ft.DataCell(chk)
            else:
                celula_chk = ft.DataCell(ft.Container(width=20))

            linhas_com_selecao.append(
                ft.DataRow(
                    cells=[celula_chk, *celulas_linha],
                    selected=tid in self.ids_selecionados if tid is not None else False,
                )
            )

        self.tabela.rows = linhas_com_selecao
        self._atualizar_botao_lote()
        self._atualizar_tabela_seguro()