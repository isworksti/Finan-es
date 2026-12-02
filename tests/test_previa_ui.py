import sys
from pathlib import Path
from tkinter import Tk, filedialog
import flet as ft

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
if str(RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROJETO))

from services.importador_extrato import ler_extrato_pdf


def main(page: ft.Page):
    page.title = "Finan$$es — Teste Isolado de Prévia de Extrato"
    page.window_width = 1040
    page.window_height = 700
    page.padding = 20

    ignorar_internos_switch = ft.Switch(
        label="Ignorar movimentos internos (cofre, rendimentos, reservas)",
        value=True,
    )
    ordenar_data_switch = ft.Switch(
        label="Ordenar por data",
        value=True,
    )
    status_texto = ft.Text(
        "Modo isolado ativo: nenhum dado é gravado no banco de dados.",
        size=12,
        italic=True,
        color=ft.Colors.AMBER_300,
    )
    resumo_row = ft.Row(wrap=True, spacing=20)

    tabela = ft.DataTable(
        columns=[
            ft.DataColumn(ft.Text("Data")),
            ft.DataColumn(ft.Text("Banco")),
            ft.DataColumn(ft.Text("Tipo")),
            ft.DataColumn(ft.Text("Meio")),
            ft.DataColumn(ft.Text("Valor")),
            ft.DataColumn(ft.Text("Descrição")),
        ],
        rows=[],
    )

    def _atualizar_previa_multiplos(caminhos_arquivos: list[str]):
        todos_itens: list[dict] = []
        erros: list[str] = []
        bancos_encontrados: list[str] = []

        for caminho in caminhos_arquivos:
            try:
                itens = ler_extrato_pdf(
                    caminho,
                    categoria_padrao="Sem categoria",
                    ignorar_movimentos_internos=ignorar_internos_switch.value,
                )
                for item in itens:
                    item_copia = dict(item)
                    item_copia["_arquivo"] = Path(caminho).name
                    todos_itens.append(item_copia)
                    if item_copia["banco"] not in bancos_encontrados:
                        bancos_encontrados.append(item_copia["banco"])
            except Exception as exc:
                erros.append(f"{Path(caminho).name}: {exc}")

        if ordenar_data_switch.value:
            todos_itens.sort(key=lambda x: x["data_dt"])

        total_entradas = sum(i["valor"] for i in todos_itens if i["tipo"] == "Entrada")
        total_saidas = sum(i["valor"] for i in todos_itens if i["tipo"] == "Saída")
        bancos_label = ", ".join(bancos_encontrados) if bancos_encontrados else "Nenhum / Sem movimentos"
        nomes_arquivos = ", ".join(Path(p).name for p in caminhos_arquivos)

        if erros:
            status_texto.value = f"Arquivos: {nomes_arquivos} | Avisos/Erros: {' ; '.join(erros)}"
            status_texto.color = ft.Colors.AMBER_400
        else:
            status_texto.value = (
                f"{len(caminhos_arquivos)} arquivo(s) unificado(s): {nomes_arquivos} "
                f"(somente simulação em memória)"
            )
            status_texto.color = ft.Colors.GREEN_300

        resumo_row.controls = [
            ft.Text(f"Bancos: {bancos_label}", weight=ft.FontWeight.BOLD),
            ft.Text(f"Lançamentos: {len(todos_itens)}"),
            ft.Text(f"Entradas: R$ {total_entradas:.2f}", color=ft.Colors.GREEN_400),
            ft.Text(f"Saídas: R$ {total_saidas:.2f}", color=ft.Colors.RED_400),
            ft.Text(f"Diferença: R$ {(total_entradas - total_saidas):.2f}"),
        ]

        novas_linhas = []
        for item in todos_itens:
            cor_tipo = ft.Colors.GREEN_400 if item["tipo"] == "Entrada" else ft.Colors.RED_400
            novas_linhas.append(
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(item["data_dt"].strftime("%d/%m/%Y"))),
                        ft.DataCell(ft.Text(item["banco"])),
                        ft.DataCell(ft.Text(item["tipo"], color=cor_tipo, weight=ft.FontWeight.BOLD)),
                        ft.DataCell(ft.Text(item["forma_pagamento"])),
                        ft.DataCell(ft.Text(f"R$ {item['valor']:.2f}")),
                        ft.DataCell(
                            ft.Text(
                                item["descricao"],
                                tooltip=f"{item['descricao']} ({item.get('_arquivo', '')})",
                            )
                        ),
                    ]
                )
            )
        tabela.rows = novas_linhas
        page.update()

    arquivos_atuais: list[str] = []

    def _selecionar_pdfs(_):
        root = Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        caminhos = filedialog.askopenfilenames(
            title="Selecionar PDFs de Extrato",
            filetypes=[("Arquivos PDF", "*.pdf")],
        )
        root.destroy()

        if caminhos:
            arquivos_atuais.clear()
            arquivos_atuais.extend(caminhos)
            _atualizar_previa_multiplos(arquivos_atuais)

    def _reprocessar(_):
        if arquivos_atuais:
            _atualizar_previa_multiplos(arquivos_atuais)

    ignorar_internos_switch.on_change = _reprocessar
    ordenar_data_switch.on_change = _reprocessar

    botao_escolher = ft.FilledButton(
        "Selecionar PDF(s) de Extrato",
        icon=ft.Icons.UPLOAD_FILE,
        on_click=_selecionar_pdfs,
    )

    page.add(
        ft.Row(
            [
                botao_escolher,
                ft.Row([ordenar_data_switch, ignorar_internos_switch], wrap=True),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            wrap=True,
        ),
        status_texto,
        ft.Divider(),
        resumo_row,
        ft.Container(
            content=ft.Column([tabela], scroll=ft.ScrollMode.AUTO, expand=True),
            expand=True,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            padding=10,
        ),
    )


if __name__ == "__main__":
    ft.run(main)