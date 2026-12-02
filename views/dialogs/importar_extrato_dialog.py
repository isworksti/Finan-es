from pathlib import Path
from tkinter import Tk, filedialog
import math
import traceback
import flet as ft

from database.crud import executar_importacao_extrato, preparar_importacao_extrato


ITENS_POR_PAGINA = 50


def _abrir_modal(page: ft.Page, dialogo: ft.AlertDialog):
    if hasattr(page, "open"):
        page.open(dialogo)
    else:
        if dialogo not in page.overlay:
            page.overlay.append(dialogo)
        dialogo.open = True
        page.update()


def _fechar_modal(page: ft.Page, dialogo: ft.AlertDialog):
    if hasattr(page, "close"):
        page.close(dialogo)
    else:
        dialogo.open = False
        page.update()


def _notificar(page: ft.Page, mensagem: str):
    sb = ft.SnackBar(ft.Text(mensagem))
    if hasattr(page, "open"):
        page.open(sb)
    else:
        page.snack_bar = sb
        sb.open = True
        page.update()


def abrir_dialogo_importar_extrato(
    page: ft.Page,
    perfil_id: int,
    on_concluido=None,
):
    caminhos_atuais: list[str] = []
    itens_previa: list[dict] = []
    pagina_atual = 0

    ignorar_internos = ft.Switch(
        label="Ignorar movimentos internos (cofre, rendimentos, reservas)",
        value=True,
    )
    ordenar_data = ft.Switch(
        label="Ordenar por data",
        value=True,
    )
    info_status = ft.Text(
        "Selecione um ou mais PDFs de extrato para gerar a prévia.",
        size=12,
    )
    resumo_lote = ft.Text("", size=12, weight=ft.FontWeight.BOLD)
    txt_pagina = ft.Text("Página 0 de 0", size=12)

    btn_anterior = ft.OutlinedButton(
        "Anterior",
        icon=ft.Icons.CHEVRON_LEFT,
        disabled=True,
    )
    btn_proxima = ft.OutlinedButton(
        "Próxima",
        icon=ft.Icons.CHEVRON_RIGHT,
        disabled=True,
    )
    campo_data_ini = ft.TextField(
        label="De (DD/MM/AAAA)",
        hint_text="01/01/2025",
        width=155,
        dense=True,
    )
    campo_data_fim = ft.TextField(
        label="Até (DD/MM/AAAA)",
        hint_text="31/01/2025",
        width=155,
        dense=True,
    )
    btn_aplicar_filtro = ft.OutlinedButton(
        "Filtrar período",
        icon=ft.Icons.FILTER_ALT,
    )
    btn_limpar_filtro = ft.TextButton(
        "Limpar datas",
        icon=ft.Icons.CLEAR,
    )
    tabela = ft.DataTable(
        columns=[
            ft.DataColumn(ft.Text("Importar")),
            ft.DataColumn(ft.Text("Data")),
            ft.DataColumn(ft.Text("Banco")),
            ft.DataColumn(ft.Text("Tipo")),
            ft.DataColumn(ft.Text("Valor")),
            ft.DataColumn(ft.Text("Status")),
            ft.DataColumn(ft.Text("Descrição")),
        ],
        rows=[],
    )

    btn_confirmar = ft.FilledButton(
        "Confirmar importação",
        icon=ft.Icons.CHECK,
        disabled=True,
    )

    def _total_paginas() -> int:
        if not itens_previa:
            return 0
        return math.ceil(len(itens_previa) / ITENS_POR_PAGINA)

    def _atualizar_controles_paginacao():
        total_pags = _total_paginas()
        if total_pags == 0:
            txt_pagina.value = "Página 0 de 0"
            btn_anterior.disabled = True
            btn_proxima.disabled = True
            return

        pag_exibida = pagina_atual + 1
        txt_pagina.value = f"Página {pag_exibida} de {total_pags}"
        btn_anterior.disabled = pagina_atual <= 0
        btn_proxima.disabled = pagina_atual >= total_pags - 1

    def _montar_tabela():
        nonlocal pagina_atual
        total_pags = _total_paginas()
        if total_pags == 0:
            pagina_atual = 0
            tabela.rows = []
            _atualizar_controles_paginacao()
            return

        if pagina_atual >= total_pags:
            pagina_atual = total_pags - 1
        elif pagina_atual < 0:
            pagina_atual = 0

        inicio = pagina_atual * ITENS_POR_PAGINA
        fim = inicio + ITENS_POR_PAGINA
        fatia = itens_previa[inicio:fim]

        novas_linhas = []
        for offset, item in enumerate(fatia):
            idx_global = inicio + offset

            def _on_toggle_linha(e, i=idx_global):
                itens_previa[i]["selecionado"] = bool(e.control.value)
                _atualizar_resumo()

            duplicado = bool(item.get("duplicado"))
            status_label = "Duplicata" if duplicado else "Novo"
            cor_status = ft.Colors.AMBER_400 if duplicado else ft.Colors.GREEN_400
            cor_tipo = (
                ft.Colors.GREEN_400 if item.get("tipo") == "Entrada" else ft.Colors.RED_400
            )

            novas_linhas.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(
                            ft.Checkbox(
                                value=bool(item.get("selecionado", not duplicado)),
                                on_change=_on_toggle_linha,
                            )
                        ),
                        ft.DataCell(ft.Text(item["data_dt"].strftime("%d/%m/%Y"))),
                        ft.DataCell(ft.Text(item.get("banco") or "-")),
                        ft.DataCell(
                            ft.Text(
                                item.get("tipo") or "",
                                color=cor_tipo,
                                weight=ft.FontWeight.BOLD,
                            )
                        ),
                        ft.DataCell(ft.Text(f"R$ {float(item.get('valor') or 0.0):.2f}")),
                        ft.DataCell(ft.Text(status_label, color=cor_status)),
                        ft.DataCell(
                            ft.Text(
                                item.get("descricao") or "",
                                tooltip=item.get("descricao") or "",
                            )
                        ),
                    ]
                )
            )

        tabela.rows = novas_linhas
        _atualizar_controles_paginacao()

    def _atualizar_resumo():
        total = len(itens_previa)
        duplicados = sum(1 for i in itens_previa if i.get("duplicado"))
        selecionados = sum(1 for i in itens_previa if i.get("selecionado"))
        resumo_lote.value = (
            f"Lidos: {total} | Novos: {total - duplicados} | "
            f"Duplicados: {duplicados} | Selecionados p/ gravar: {selecionados}"
        )
        btn_confirmar.disabled = selecionados == 0
        page.update()

    def _mudar_pagina(delta: int):
        nonlocal pagina_atual
        total_pags = _total_paginas()
        nova_pag = pagina_atual + delta
        if 0 <= nova_pag < total_pags:
            pagina_atual = nova_pag
            _montar_tabela()
            page.update()

    def _carregar_previa():
        nonlocal itens_previa, pagina_atual
        if not caminhos_atuais:
            return
        try:
            itens_previa = preparar_importacao_extrato(
                caminhos_atuais,
                perfil_id=perfil_id,
                ignorar_movimentos_internos=ignorar_internos.value,
                ordenar_por_data=ordenar_data.value,
                data_inicial=campo_data_ini.value,
                data_final=campo_data_fim.value,
            )
            pagina_atual = 0
            nomes = ", ".join(Path(p).name for p in caminhos_atuais)
            info_status.value = f"Arquivos: {nomes}"
            info_status.color = ft.Colors.GREEN_300
            _montar_tabela()
            _atualizar_resumo()
        except Exception as exc:
            traceback.print_exc()
            itens_previa = []
            pagina_atual = 0
            info_status.value = f"Erro ao preparar prévia: {exc}"
            info_status.color = ft.Colors.RED_400
            _montar_tabela()
            resumo_lote.value = ""
            btn_confirmar.disabled = True
            page.update()

    def _escolher_pdfs(_):
        root = Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selecionados = filedialog.askopenfilenames(
            title="Selecionar PDFs de Extrato",
            filetypes=[("Arquivos PDF", "*.pdf")],
        )
        root.destroy()
        if selecionados:
            caminhos_atuais.clear()
            caminhos_atuais.extend(selecionados)
            _carregar_previa()

    def _limpar_datas(_):
        campo_data_ini.value = ""
        campo_data_fim.value = ""
        if caminhos_atuais:
            _carregar_previa()
        else:
            page.update()

    btn_aplicar_filtro.on_click = lambda _: _carregar_previa() if caminhos_atuais else None
    btn_limpar_filtro.on_click = _limpar_datas
    campo_data_ini.on_submit = lambda _: _carregar_previa() if caminhos_atuais else None
    campo_data_fim.on_submit = lambda _: _carregar_previa() if caminhos_atuais else None

    def _confirmar(_):
        resultado = executar_importacao_extrato(
            itens_previa,
            perfil_id=perfil_id,
        )
        _fechar_modal(page, dialogo)

        msg = (
            f"Importados: {resultado['importados']} | "
            f"Ignorados: {resultado['ignorados']}"
        )
        if resultado["erros"]:
            msg += f" | Erros: {len(resultado['erros'])}"

        _notificar(page, msg)

        if callable(on_concluido):
            on_concluido(resultado)

    btn_anterior.on_click = lambda _: _mudar_pagina(-1)
    btn_proxima.on_click = lambda _: _mudar_pagina(1)
    ignorar_internos.on_change = lambda _: _carregar_previa()
    ordenar_data.on_change = lambda _: _carregar_previa()
    btn_confirmar.on_click = _confirmar

    dialogo = ft.AlertDialog(
        modal=True,
        title=ft.Text("Importar Extratos Bancários"),
        content=ft.Container(
            width=920,
            height=540,
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.FilledButton(
                                "Selecionar Arquivos",
                                icon=ft.Icons.UPLOAD_FILE,
                                on_click=_escolher_pdfs,
                            ),
                            ft.Row([ordenar_data, ignorar_internos], wrap=True),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        wrap=True,
                    ),
                    info_status,
                    ft.Row(
                        [
                            campo_data_ini,
                            campo_data_fim,
                            btn_aplicar_filtro,
                            btn_limpar_filtro,
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        wrap=True,
                    ),
                    ft.Row(
                        [
                            resumo_lote,
                            ft.Row(
                                [btn_anterior, txt_pagina, btn_proxima],
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        wrap=True,
                    ),
                    ft.Divider(height=1),
                    ft.Container(
                        content=ft.Column([tabela], scroll=ft.ScrollMode.AUTO, expand=True),
                        expand=True,
                        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                        border_radius=8,
                        padding=8,
                    ),
                ],
                expand=True,
            ),
        ),
        actions=[
            ft.TextButton(
                "Cancelar",
                on_click=lambda _: _fechar_modal(page, dialogo),
            ),
            btn_confirmar,
        ],
    )

    _abrir_modal(page, dialogo)