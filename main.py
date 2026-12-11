from pathlib import Path
import sys
import flet as ft
from database.connection import Base, engine
from database.migracoes import aplicar_migracoes
import database.models  # noqa: F401  (registra todas as tabelas, inclusive faturas_mensais)
from views.components.dashboard.dashboard_view import DashboardView
from views.components.perfil.selecao_perfil_view import SelecaoPerfilView

Base.metadata.create_all(bind=engine)
aplicar_migracoes(engine)  # acrescenta colunas novas em bancos antigos, sem perder dados


def _obter_caminho_logo() -> str | None:
    nomes = ["logo_finanses.ico", "logo_finanses.png"]
    candidatos: list[Path] = []

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_bundle = Path(sys._MEIPASS)
        for nome in nomes:
            candidatos.append(base_bundle / "utils" / "logo" / nome)
            candidatos.append(base_bundle / nome)

    raiz_programa = Path(__file__).resolve().parent
    for nome in nomes:
        candidatos.append(raiz_programa / "utils" / "logo" / nome)

    for caminho in candidatos:
        if caminho.is_file():
            return str(caminho.resolve())

    return None


def main(page: ft.Page):
    page.title = "Finan$$es"
    page.theme_mode = ft.ThemeMode.DARK
    page.window.width = 1280
    page.window.height = 760
    page.window.min_width = 960
    page.window.min_height = 600

    caminho_logo = _obter_caminho_logo()
    if caminho_logo:
        page.window.icon = caminho_logo

    perfil_ativo_id = [None]

    def trocar_perfil(novo_id: int):
        perfil_ativo_id[0] = novo_id
        selecao_view.visible = False
        dashboard_view.carregar_perfis_header()
        dashboard_view.carregar_dados()
        dashboard_view.visible = True
        page.update()

    def ir_para_selecao_perfil():
        dashboard_view.visible = False
        selecao_view.carregar_perfis()
        selecao_view.visible = True
        page.update()

    selecao_view = SelecaoPerfilView(page=page, on_selecionar=trocar_perfil)
    dashboard_view = DashboardView(
        page=page,
        perfil_ativo_id=perfil_ativo_id,
        on_trocar_perfil=ir_para_selecao_perfil,
    )

    page.add(selecao_view, dashboard_view)
    selecao_view.carregar_perfis()
    page.update()


ft.run(main)