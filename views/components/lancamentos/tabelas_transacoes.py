from pathlib import Path
import flet as ft


def _obter_campo(obj, nome: str, padrao=None):
    if isinstance(obj, dict):
        return obj.get(nome, padrao)
    return getattr(obj, nome, padrao)


def gerar_linhas_tabela(
    transacoes,
    abrir_edicao_cb,
    deletar_acao_cb,
    extrair_data_func,
    formatar_moeda_func,
    modo_cartao=False,
    mapa_cartoes=None,
    on_mudar_status_pago_cb=None,
    on_anexar_cb=None,
    on_visualizar_cb=None,
):
    """Gera as linhas DataRow para a DataTable de lançamentos gerais ou cartões."""
    linhas = []
    mapa_c = mapa_cartoes or {}

    for t in transacoes:
        t_id = _obter_campo(t, "id")
        descricao = _obter_campo(t, "descricao", "")
        tipo = _obter_campo(t, "tipo", "Saída")
        forma_pagamento = _obter_campo(t, "forma_pagamento")
        valor = float(_obter_campo(t, "valor", 0.0) or 0.0)
        comprovante = str(_obter_campo(t, "comprovante_path", "") or "").strip()
        tem_comprovante = bool(comprovante)

        btn_edit = ft.IconButton(
            icon=ft.Icons.EDIT_OUTLINED,
            icon_color=ft.Colors.BLUE_400,
            tooltip="Editar",
            on_click=lambda e, trans=t: abrir_edicao_cb(trans),
        )

        botoes_acao = [btn_edit]

        if on_anexar_cb is not None and t_id is not None:
            nome_arq = Path(comprovante).name if tem_comprovante else ""
            btn_anexar = ft.IconButton(
                icon=ft.Icons.ATTACH_FILE,
                icon_color=ft.Colors.GREEN_400 if tem_comprovante else ft.Colors.GREY_300,
                tooltip=(
                    f"Comprovante anexado ({nome_arq}) — clique para anexar/trocar"
                    if tem_comprovante
                    else "Anexar comprovante (PDF ou imagem)"
                ),
                on_click=lambda e, item_id=t_id: on_anexar_cb(item_id),
            )
            botoes_acao.append(btn_anexar)

        btn_del = ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINED,
            icon_color=ft.Colors.GREY_500,
            tooltip="Apagar",
            on_click=lambda e, item_id=t_id: deletar_acao_cb(item_id),
        )
        botoes_acao.append(btn_del)

        t_data = extrair_data_func(t)
        data_fmt = t_data.strftime("%d/%m/%Y") if t_data else "-"
        cor_val = ft.Colors.GREEN_400 if tipo == "Entrada" else ft.Colors.RED_400
        eh_saida = tipo == "Saída"

        if on_visualizar_cb is not None:
            celula_descricao = ft.DataCell(
                ft.TextButton(
                    content=ft.Text(
                        descricao,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        max_lines=1,
                    ),
                    style=ft.ButtonStyle(
                        padding=ft.Padding(left=0, right=6, top=2, bottom=2),
                        overlay_color=ft.Colors.with_opacity(0.08, ft.Colors.WHITE),
                    ),
                    tooltip="Clique para visualizar detalhes e comprovante",
                    on_click=lambda e, trans=t: on_visualizar_cb(trans),
                ),
                on_tap=lambda e, trans=t: on_visualizar_cb(trans),
            )
        else:
            celula_descricao = ft.DataCell(ft.Text(descricao))

        # Checkbox "Pago?" apenas para "Saída" (e contas recorrentes)
        if eh_saida:
            controle_pago = ft.Checkbox(
                value=bool(_obter_campo(t, "pago", True)),
                on_change=lambda e, item_id=t_id: (
                    on_mudar_status_pago_cb(item_id, e.control.value)
                    if on_mudar_status_pago_cb
                    else None
                ),
                tooltip="Pago?",
            )
        else:
            controle_pago = ft.Text("—", color=ft.Colors.GREY_500)

        cells = [
            ft.DataCell(ft.Text(data_fmt)),
            celula_descricao,
            ft.DataCell(ft.Text(tipo)),
        ]

        # Adiciona a coluna do checkbox apenas na tabela geral (não de cartões)
        if not modo_cartao:
            cells.append(ft.DataCell(controle_pago))

        if modo_cartao:
            nome_c = "-"
            cartao_obj = _obter_campo(t, "cartao")
            cartao_id = _obter_campo(t, "cartao_id")
            if cartao_obj:
                nome_c = _obter_campo(cartao_obj, "nome", "-")
            elif cartao_id in mapa_c:
                nome_c = _obter_campo(mapa_c[cartao_id], "nome", f"Cartão #{cartao_id}")
            elif cartao_id:
                nome_c = f"Cartão #{cartao_id}"
            cells.append(ft.DataCell(ft.Text(nome_c)))
        else:
            cells.append(ft.DataCell(ft.Text(forma_pagamento or "-")))

        cells.extend(
            [
                ft.DataCell(ft.Text(formatar_moeda_func(valor), color=cor_val)),
                ft.DataCell(ft.Row(botoes_acao, spacing=0)),
            ]
        )
        linhas.append(ft.DataRow(cells=cells))

    return linhas