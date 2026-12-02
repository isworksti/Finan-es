from datetime import date, timedelta
import re
import unicodedata


def normalizar_descricao_chave(descricao: str) -> str:
    txt = unicodedata.normalize("NFKD", str(descricao or ""))
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = txt.casefold()
    txt = re.sub(r"[^a-z0-9]+", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def gerar_chave_lancamento(item: dict) -> tuple:
    dt = item["data_dt"]
    if isinstance(dt, str):
        dt = date.fromisoformat(dt[:10])
    data_iso = dt.isoformat()
    tipo = str(item.get("tipo") or "").strip().capitalize()
    valor = round(float(item.get("valor") or 0.0), 2)
    banco = str(item.get("banco") or "").strip().casefold()
    desc_norm = normalizar_descricao_chave(item.get("descricao") or "")
    return (data_iso, tipo, valor, banco, desc_norm)


def marcar_duplicatas(
    itens: list[dict],
    transacoes_existentes: list[dict],
) -> list[dict]:
    """
    Marca cada item com:
      - duplicado_banco: True se já existe no banco
      - duplicado_lote: True se já apareceu antes no mesmo lote de importação
      - selecionado: False por padrão se for duplicata, True caso contrário
    """
    chaves_banco = {gerar_chave_lancamento(t) for t in transacoes_existentes}
    chaves_vistas_no_lote: set[tuple] = set()
    resultado: list[dict] = []

    for item in itens:
        copia = dict(item)
        chave = gerar_chave_lancamento(copia)
        no_banco = chave in chaves_banco
        no_lote = chave in chaves_vistas_no_lote
        chaves_vistas_no_lote.add(chave)

        copia["chave_duplicata"] = chave
        copia["duplicado_banco"] = no_banco
        copia["duplicado_lote"] = no_lote
        copia["duplicado"] = no_banco or no_lote
        copia["selecionado"] = not (no_banco or no_lote)
        resultado.append(copia)

    return resultado


def intervalo_datas_lote(itens: list[dict], margem_dias: int = 2) -> tuple[date, date] | None:
    if not itens:
        return None
    datas = [
        date.fromisoformat(i["data_dt"][:10]) if isinstance(i["data_dt"], str) else i["data_dt"]
        for i in itens
        if i.get("data_dt")
    ]
    if not datas:
        return None
    return (min(datas) - timedelta(days=margem_dias), max(datas) + timedelta(days=margem_dias))