from datetime import date, datetime
import os
from pathlib import Path
import flet as ft
from utils.date_utils import extrair_data

PASTA_RAIZ_PROJETO = Path(__file__).resolve().parent.parent.parent


class VisualizarTransacaoDialog(ft.AlertDialog):
    """Modal de visualização rápida dos detalhes e comprovante de um lançamento."""

    def __init__(
        self,
        page_ref: ft.Page,
        formatar_moeda_func,
        on_editar_cb=None,
        on_anexar_cb=None,
    ):
        self.page_ref = page_ref
        self.formatar = formatar_moeda_func
        self.on_editar_cb = on_editar_cb
        self.on_anexar_cb = on_anexar_cb
        self._transacao_atual = None

        self.txt_titulo = ft.Text("", size=18, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE)
        self.badge_tipo = ft.Container(
            padding=ft.Padding(left=10, right=10, top=4, bottom=4),
            border_radius=6,
            content=ft.Text("", size=12, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
        )

        self.txt_data = ft.Text("-", size=13, weight=ft.FontWeight.BOLD)
        self.txt_valor = ft.Text("R$ 0,00", size=15, weight=ft.FontWeight.BOLD)
        self.txt_categoria = ft.Text("-", size=13)
        self.txt_pagamento = ft.Text("-", size=13)
        self.txt_cartao = ft.Text("-", size=13)
        self.txt_status = ft.Text("-", size=13)

        self.txt_anexo_nome = ft.Text("Nenhum anexo", size=13, color=ft.Colors.GREY_400)
        self.btn_abrir_anexo = ft.OutlinedButton(
            "Abrir arquivo",
            icon=ft.Icons.OPEN_IN_NEW,
            visible=False,
            on_click=self._abrir_comprovante,
        )
        self.btn_anexar_modal = ft.OutlinedButton(
            "Anexar / Trocar",
            icon=ft.Icons.ATTACH_FILE,
            visible=False,
            on_click=self._solicitar_anexo,
        )

        self.btn_editar_modal = ft.OutlinedButton(
            "Editar",
            icon=ft.Icons.EDIT_OUTLINED,
            visible=False,
            on_click=self._solicitar_edicao,
        )

        super().__init__(
            modal=True,
            title=ft.Row(
                [
                    ft.Column([self.txt_titulo], expand=True),
                    self.badge_tipo,
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            content=ft.Container(
                width=560,
                padding=ft.Padding(top=6, bottom=6, left=4, right=4),
                content=ft.Column(
                    [
                        ft.Text(
                            "DADOS DO LANÇAMENTO",
                            size=11,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.GREY_400,
                        ),
                        ft.Container(
                            padding=12,
                            border_radius=8,
                            border=ft.Border.all(1, ft.Colors.WHITE_12),
                            bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.WHITE),
                            content=ft.Column(
                                [
                                    ft.Row(
                                        [
                                            self._bloco_campo("VALOR", self.txt_valor, expand=True),
                                            self._bloco_campo("DATA", self.txt_data, expand=True),
                                            self._bloco_campo("STATUS", self.txt_status, expand=True),
                                        ],
                                        spacing=12,
                                    ),
                                    ft.Divider(height=8, color=ft.Colors.WHITE_12),
                                    ft.Row(
                                        [
                                            self._bloco_campo("CATEGORIA", self.txt_categoria, expand=True),
                                            self._bloco_campo("PAGAMENTO", self.txt_pagamento, expand=True),
                                            self._bloco_campo("CARTÃO", self.txt_cartao, expand=True),
                                        ],
                                        spacing=12,
                                    ),
                                ],
                                spacing=10,
                            ),
                        ),
                        ft.Container(height=4),
                        ft.Text(
                            "ANEXO / COMPROVANTE",
                            size=11,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.GREY_400,
                        ),
                        ft.Container(
                            padding=12,
                            border_radius=8,
                            border=ft.Border.all(1, ft.Colors.WHITE_12),
                            bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.WHITE),
                            content=ft.Row(
                                [
                                    ft.Row(
                                        [
                                            ft.Icon(ft.Icons.DESCRIPTION_OUTLINED, color=ft.Colors.LIGHT_BLUE_300),
                                            self.txt_anexo_nome,
                                        ],
                                        spacing=8,
                                        expand=True,
                                    ),
                                    ft.Row(
                                        [self.btn_abrir_anexo, self.btn_anexar_modal],
                                        spacing=8,
                                    ),
                                ],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                        ),
                    ],
                    tight=True,
                    spacing=8,
                ),
            ),
            actions=[
                self.btn_editar_modal,
                ft.FilledButton(
                    "Fechar",
                    bgcolor=ft.Colors.BLUE_600,
                    color=ft.Colors.WHITE,
                    on_click=lambda e: self.fechar(),
                ),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )

    @staticmethod
    def _bloco_campo(rotulo: str, controle_valor: ft.Control, expand: bool = False) -> ft.Container:
        return ft.Container(
            expand=expand,
            content=ft.Column(
                [
                    ft.Text(rotulo, size=10, weight=ft.FontWeight.BOLD, color=ft.Colors.GREY_400),
                    controle_valor,
                ],
                spacing=3,
            ),
        )

    @staticmethod
    def _campo(obj, nome: str, padrao=None):
        if isinstance(obj, dict):
            return obj.get(nome, padrao)
        return getattr(obj, nome, padrao)

    def _resolver_caminho_comprovante(self, comprovante_raw: str | None) -> Path | None:
        limpo = str(comprovante_raw or "").strip()
        if not limpo:
            return None
        caminho = Path(limpo)
        if caminho.is_file():
            return caminho
        relativo_raiz = PASTA_RAIZ_PROJETO / limpo
        if relativo_raiz.is_file():
            return relativo_raiz
        return None

    def _abrir_comprovante(self, e=None):
        if not self._transacao_atual:
            return
        comprovante_raw = self._campo(self._transacao_atual, "comprovante_path")
        caminho = self._resolver_caminho_comprovante(comprovante_raw)
        if not caminho:
            return
        try:
            if os.name == "nt":
                os.startfile(str(caminho))
        except Exception:
            pass

    def _solicitar_anexo(self, e=None):
        if not self._transacao_atual or not self.on_anexar_cb:
            return
        t_id = self._campo(self._transacao_atual, "id")
        if t_id is not None:
            self.fechar()
            self.on_anexar_cb(t_id)

    def _solicitar_edicao(self, e=None):
        if not self._transacao_atual or not self.on_editar_cb:
            return
        tx = self._transacao_atual
        self.fechar()
        self.on_editar_cb(tx)

    def abrir(self, transacao):
        self._transacao_atual = transacao

        descricao = str(self._campo(transacao, "descricao", "") or "").strip() or "Sem descrição"
        tipo = str(self._campo(transacao, "tipo", "Saída") or "Saída").strip()
        valor = float(self._campo(transacao, "valor", 0.0) or 0.0)
        categoria = str(self._campo(transacao, "categoria", "") or "").strip() or "Não alocado"
        pagamento = str(self._campo(transacao, "forma_pagamento", "") or "").strip() or "-"
        pago = bool(self._campo(transacao, "pago", True))

        cartao_obj = self._campo(transacao, "cartao")
        cartao_id = self._campo(transacao, "cartao_id")
        if cartao_obj:
            nome_cartao = str(self._campo(cartao_obj, "nome", "-") or "-")
        elif cartao_id:
            nome_cartao = f"Cartão #{cartao_id}"
        else:
            nome_cartao = "-"

        dt_raw = extrair_data(transacao) if callable(extrair_data) else self._campo(transacao, "data")
        if isinstance(dt_raw, datetime):
            dt_raw = dt_raw.date()
        data_fmt = dt_raw.strftime("%d/%m/%Y") if isinstance(dt_raw, date) else "-"

        eh_entrada = tipo.casefold() == "entrada"
        cor_tipo = ft.Colors.GREEN_400 if eh_entrada else ft.Colors.RED_400

        self.txt_titulo.value = descricao
        self.badge_tipo.bgcolor = ft.Colors.GREEN_700 if eh_entrada else ft.Colors.RED_700
        self.badge_tipo.content.value = tipo.upper()

        self.txt_valor.value = self.formatar(valor)
        self.txt_valor.color = cor_tipo
        self.txt_data.value = data_fmt
        self.txt_status.value = "—" if eh_entrada else ("Pago" if pago else "Pendente")
        self.txt_status.color = (
            ft.Colors.GREY_400
            if eh_entrada
            else (ft.Colors.GREEN_400 if pago else ft.Colors.AMBER_400)
        )
        self.txt_categoria.value = categoria
        self.txt_pagamento.value = pagamento
        self.txt_cartao.value = nome_cartao

        comprovante_raw = str(self._campo(transacao, "comprovante_path", "") or "").strip()
        caminho_existente = self._resolver_caminho_comprovante(comprovante_raw)
        tx_id = self._campo(transacao, "id")

        if comprovante_raw:
            self.txt_anexo_nome.value = Path(comprovante_raw).name
            self.txt_anexo_nome.color = ft.Colors.GREEN_300
            self.btn_abrir_anexo.visible = caminho_existente is not None
        else:
            self.txt_anexo_nome.value = "Nenhum anexo"
            self.txt_anexo_nome.color = ft.Colors.GREY_400
            self.btn_abrir_anexo.visible = False

        self.btn_anexar_modal.visible = bool(self.on_anexar_cb and tx_id is not None)
        self.btn_editar_modal.visible = bool(self.on_editar_cb)

        self.open = True
        if self.page_ref:
            self.page_ref.update()

    def fechar(self):
        self.open = False
        if self.page_ref:
            self.page_ref.update()