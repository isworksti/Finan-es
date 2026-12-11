from datetime import date, datetime
import flet as ft

from database.crud import buscar_transacoes_do_perfil
from utils.date_utils import extrair_data


CATEGORIAS_FONTES_RENDA = [
    "Pagamento",
    "Dreadlocks / Manutenção",
    "Extra",
]

CORES_FONTES = [
    ft.Colors.GREEN_400,
    ft.Colors.LIGHT_BLUE_300,
    ft.Colors.AMBER_400,
]


class CardOrigemEntradas(ft.Container):
    """Card do Dashboard que exibe sempre as 3 fontes de renda e sua contribuição percentual."""

    def __init__(
        self,
        perfil_ativo_id: list,
        formatar_moeda_func,
        extrair_data_func=extrair_data,
    ):
        super().__init__(
            padding=15,
            border=ft.Border.all(1, ft.Colors.WHITE_24),
            border_radius=10,
            bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.WHITE),
        )
        self.perfil_ativo_id = perfil_ativo_id
        self.formatar_moeda = formatar_moeda_func
        self.extrair_data = extrair_data_func or extrair_data

        self.txt_total_entradas = ft.Text(
            "", size=13, color=ft.Colors.GREEN_300, weight=ft.FontWeight.BOLD
        )
        self.coluna_fontes = ft.Column([], spacing=10)

        self.content = ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("Fontes de renda", size=16, weight=ft.FontWeight.BOLD),
                        self.txt_total_entradas,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ft.Divider(height=8, color=ft.Colors.WHITE_12),
                self.coluna_fontes,
            ],
            spacing=8,
        )

    @staticmethod
    def _campo_transacao(t, nome: str, default=None):
        if isinstance(t, dict):
            return t.get(nome, default)
        return getattr(t, nome, default)

    @staticmethod
    def _normalizar_categoria_entrada(categoria_raw: str | None) -> str:
        limpa = str(categoria_raw or "").strip()
        if not limpa:
            return "Extra"
        mapa_canonico = {c.casefold(): c for c in CATEGORIAS_FONTES_RENDA}
        if limpa.casefold() in mapa_canonico:
            return mapa_canonico[limpa.casefold()]
        if limpa.casefold() in {
            "dreadlocks/manutenção",
            "dreadlocks / manutencao",
            "dreadlocks/manutencao",
        }:
            return "Dreadlocks / Manutenção"
        return "Extra"

    def _converter_data(self, dt_raw) -> date | None:
        if dt_raw is None:
            return None
        if isinstance(dt_raw, datetime):
            return dt_raw.date()
        if isinstance(dt_raw, date):
            return dt_raw
        if self.extrair_data:
            try:
                conv = self.extrair_data(dt_raw)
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

    def _construir_linha_fonte(
        self,
        nome_fonte: str,
        valor: float,
        percentual: float,
        cor: str,
    ) -> ft.Container:
        progresso = min(max(percentual / 100.0, 0.0), 1.0)
        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(
                                nome_fonte,
                                size=14,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.WHITE,
                            ),
                            ft.Text(
                                f"{self.formatar_moeda(valor)} ({percentual:.1f}%)",
                                size=13,
                                weight=ft.FontWeight.BOLD,
                                color=cor if valor > 0 else ft.Colors.GREY_400,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    ft.ProgressBar(
                        value=progresso,
                        color=cor,
                        bgcolor=ft.Colors.WHITE_12,
                        height=8,
                        border_radius=4,
                    ),
                ],
                spacing=5,
            ),
            padding=10,
            border_radius=8,
            bgcolor=ft.Colors.with_opacity(0.04, ft.Colors.WHITE),
        )

    def atualizar(self, mes_sel: int, ano_sel: int, transacoes: list | None = None):
        perfil_id = self.perfil_ativo_id[0] if self.perfil_ativo_id else None
        if not perfil_id:
            return

        lista_transacoes = (
            transacoes
            if transacoes is not None
            else buscar_transacoes_do_perfil(perfil_id=perfil_id)
        )

        totais_por_fonte: dict[str, float] = {cat: 0.0 for cat in CATEGORIAS_FONTES_RENDA}
        for t in lista_transacoes or []:
            tipo = str(self._campo_transacao(t, "tipo", "") or "").strip().casefold()
            if tipo != "entrada":
                continue

            dt_raw = self._campo_transacao(t, "data") or self._campo_transacao(t, "data_dt")
            dt_obj = self._converter_data(dt_raw)
            if dt_obj is None or dt_obj.month != int(mes_sel) or dt_obj.year != int(ano_sel):
                continue

            try:
                valor = abs(float(self._campo_transacao(t, "valor", 0.0) or 0.0))
            except (TypeError, ValueError):
                valor = 0.0
            if valor <= 0:
                continue

            fonte = self._normalizar_categoria_entrada(
                self._campo_transacao(t, "categoria", "")
            )
            totais_por_fonte[fonte] = totais_por_fonte.get(fonte, 0.0) + valor

        total_entradas = sum(totais_por_fonte.values())

        self.coluna_fontes.controls = [
            self._construir_linha_fonte(
                nome_fonte=nome,
                valor=totais_por_fonte[nome],
                percentual=(totais_por_fonte[nome] / total_entradas * 100.0)
                if total_entradas > 0
                else 0.0,
                cor=CORES_FONTES[idx % len(CORES_FONTES)],
            )
            for idx, nome in enumerate(CATEGORIAS_FONTES_RENDA)
        ]