from datetime import date, datetime
from pathlib import Path

from services.deduplicador_extrato import intervalo_datas_lote, marcar_duplicatas
from services.importador_extrato import ler_extrato_pdf


def buscar_transacoes_intervalo(
    perfil_id: int,
    data_ini: date,
    data_fim: date,
    *,
    obter_sessao_fn,
    modelo_transacao,
) -> list[dict]:
    """Busca transações já salvas no perfil dentro do intervalo [data_ini, data_fim]."""
    with obter_sessao_fn() as db:
        registros = (
            db.query(modelo_transacao)
            .filter(
                modelo_transacao.perfil_id == perfil_id,
                modelo_transacao.data >= data_ini,
                modelo_transacao.data <= data_fim,
            )
            .all()
        )
        return [
            {
                "data_dt": r.data,
                "tipo": r.tipo,
                "valor": float(r.valor or 0.0),
                "descricao": r.descricao or "",
                "banco": getattr(r, "banco", "") or "",
            }
            for r in registros
        ]


def _parse_data_filtro(valor: str | date | None) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Data inválida: '{texto}'. Use DD/MM/AAAA.")


def preparar_previa_extrato(
    caminhos_pdfs: list[str],
    *,
    perfil_id: int,
    buscar_transacoes_fn,
    categoria_padrao: str = "Sem categoria",
    ignorar_movimentos_internos: bool = True,
    ordenar_por_data: bool = True,
    data_inicial: str | date | None = None,
    data_final: str | date | None = None,
) -> list[dict]:
    """Lê um ou mais PDFs, filtra intervalo de datas, ordena e marca duplicatas."""
    dt_ini = _parse_data_filtro(data_inicial)
    dt_fim = _parse_data_filtro(data_final)
    if dt_ini and dt_fim and dt_ini > dt_fim:
        raise ValueError("A data inicial não pode ser maior que a data final.")

    lote: list[dict] = []

    for caminho in caminhos_pdfs:
        itens = ler_extrato_pdf(
            caminho,
            categoria_padrao=categoria_padrao,
            ignorar_movimentos_internos=ignorar_movimentos_internos,
        )
        for item in itens:
            copia = dict(item)
            copia["_arquivo_origem"] = Path(caminho).name
            lote.append(copia)

    if dt_ini or dt_fim:
        lote = [
            i for i in lote
            if (dt_ini is None or i["data_dt"] >= dt_ini)
            and (dt_fim is None or i["data_dt"] <= dt_fim)
        ]

    if ordenar_por_data:
        lote.sort(key=lambda x: x["data_dt"])

    intervalo = intervalo_datas_lote(lote)
    existentes: list[dict] = []
    if intervalo:
        data_ini_lote, data_fim_lote = intervalo
        existentes = buscar_transacoes_fn(perfil_id, data_ini_lote, data_fim_lote) or []

    return marcar_duplicatas(lote, existentes)


def confirmar_importacao_extrato(
    itens_previa: list[dict],
    *,
    perfil_id: int,
    salvar_transacao_fn,
    cartao_id: int | None = None,
) -> dict:
    """Grava no banco apenas os lançamentos selecionados pelo usuário."""
    selecionados = [i for i in itens_previa if i.get("selecionado", True)]
    ignorados = len(itens_previa) - len(selecionados)
    salvos = 0
    erros: list[str] = []

    for item in selecionados:
        try:
            salvar_transacao_fn(
                descricao=item["descricao"],
                valor=float(item["valor"]),
                tipo=item["tipo"],
                forma_pagamento=item.get("forma_pagamento") or "Transferência",
                data_dt=item["data_dt"],
                perfil_id=perfil_id,
                cartao_id=cartao_id,
                parcelas=1,
                categoria=item.get("categoria"),
            )
            salvos += 1
        except Exception as exc:
            erros.append(f"{item.get('descricao', 'Item')}: {exc}")

    return {
        "total_lidos": len(itens_previa),
        "importados": salvos,
        "ignorados": ignorados,
        "erros": erros,
    }