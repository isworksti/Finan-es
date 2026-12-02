from datetime import date, datetime
from pathlib import Path
import re
from pypdf import PdfReader


MESES_PT = {
    "JAN": 1, "FEV": 2, "MAR": 3, "ABR": 4, "MAI": 5, "JUN": 6,
    "JUL": 7, "AGO": 8, "SET": 9, "OUT": 10, "NOV": 11, "DEZ": 12,
}

PADRAO_NEON_LINHA = re.compile(
    r"^(?P<desc>.+?)\s+(?P<data>\d{2}/\d{2}/\d{4})\s+(?P<hora>\d{2}[:∶]\d{2})\s+"
    r":?\s*(?P<valor>-?R\$\s*[\d.,]+)\s+:?\s*(?P<saldo>-?R\$\s*[\d.,]+)(?:\s+(?P<cartao>Físico|Virtual|-))?$"
)

RE_DATA_BR = re.compile(r"^\d{2}/\d{2}/\d{4}$")
RE_HORA_BR = re.compile(r"^\d{2}[:∶]\d{2}$")
RE_VALOR_NEON = re.compile(r"^-?R\$\s*[\d.,]+$")

RE_RUIDO_NEON = re.compile(
    r"^(neon(\s+pagamentos(\s+s/a)?)?|extrato\s+por\s+per[ií]odo|ano\s+base.*|conta\s+digital|"
    r"data\s+da\s+solicita[çc][aã]o|hora\s+da\s+solicita[çc][aã]o|cliente|ag[êe]ncia\s+banc[aá]ria|"
    r"conta|\d{5,6}-\d|0655|descri[çc][aã]o|data|hora|valor|saldo|cart[aã]o|\||"
    r"chat\s+(do|no)\s+app|24\s+horas\s+por\s+dia|fale\s+com\s+a\s+gente|whatsapp|"
    r"ouvidoria|0800[-\d\s]+|\+?55\s*\(\d{2}\)\s*[\d\s-]+|f|x|in\s*/?timeneon)$",
    re.IGNORECASE,
)

RE_DATA_NUBANK = re.compile(
    r"\b(\d{1,2})\s+(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)\s+(\d{4})\b",
    re.IGNORECASE,
)
RE_VALOR_NUBANK = re.compile(r"^([+-])\s*R?\$?\s*([\d.,]+)$")

RE_IGNORAR_NUBANK = re.compile(
    r"^(VALORES EM R\$|Saldo inicial|Rendimento líquido|Total de entradas|Total de saídas|"
    r"Saldo final do período|Movimentações|O saldo líquido|Não nos responsabilizamos|"
    r"Asseguramos a autenticidade|Nu Financeira|Nu Pagamentos|CNPJ:|Tem alguma dúvida|"
    r"Caso a solução|Extrato gerado|\d+\s+de\s+\d+|Igor dos Santos|CPF\.|Agência\s+\d+|Conta\s+[\d-]+)$",
    re.IGNORECASE,
)

RE_DATA_MP = re.compile(r"\b(\d{2}-\d{2}-\d{4})\b")
RE_VALOR_MP = re.compile(r"R\$\s*(-?[\d.]+,\d{2})")
RE_ID_OP_MP = re.compile(r"\b\d{10,}\b")
RE_IGNORAR_MP = re.compile(
    r"^(mercado\s*pago|EXTRATO DE CONTA|Igor Dos Santos|CPF/CNPJ:|Periodo:|"
    r"Entradas:|Saldas:|Saídas:|Saldo inicial:|Saldo final:|DETALHE DOS MOVIMENTOS|"
    r"Data\s+Descrição\s+ID da operação\s+Valor\s+Saldo|\||"
    r"Data de geração:|Você tem alguma dúvida|Conte com o nosso|Se deseja falar|"
    r"Se já nos contatou|Mercado Pago Instituição|CNPJ n\.º|Av\. das Nações Unidas|"
    r"Encontre nossos canais|\d+/\d+)$",
    re.IGNORECASE,
)

DESCRICOES_INTERNAS_PADRAO = (
    "aplicação em livre",
    "aplicacao em livre",
    "resgate em livre",
    "complemento resgate em livre",
    "dinheiro reservado",
    "dinheiro retirado",
    "rendimentos",
    "liberação de dinheiro",
    "liberacao de dinheiro",
)


def _limpar_moeda(texto: str) -> float:
    limpo = (
        str(texto or "")
        .replace("R$", "")
        .replace("r$", "")
        .replace("\u00a0", "")
        .replace(" ", "")
        .strip()
    )
    if not limpo:
        raise ValueError("Valor vazio")

    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            limpo = limpo.replace(",", "")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")

    return float(limpo)


def _eh_movimento_interno(descricao: str) -> bool:
    desc_norm = re.sub(r"\s+", " ", (descricao or "").strip().casefold())
    return any(desc_norm.startswith(prefixo) for prefixo in DESCRICOES_INTERNAS_PADRAO)


def _inferir_forma_pagamento(descricao: str, cartao: str | None = None) -> str:
    if cartao:
        return "Débito"
    desc_low = (descricao or "").casefold()
    if "pix" in desc_low:
        return "PIX"
    if "crédito" in desc_low or "credito" in desc_low or "fatura" in desc_low:
        return "Crédito"
    if "débito" in desc_low or "debito" in desc_low:
        return "Débito"
    return "Transferência"


def _normalizar_lancamento(
    *,
    data_dt: date,
    descricao: str,
    valor_num: float,
    banco: str,
    hora: str = "",
    cartao: str | None = None,
    tipo_forcado: str | None = None,
    categoria_padrao: str = "Sem categoria",
) -> dict | None:
    """Padroniza qualquer lançamento extraído no formato universal do Finan$$es."""
    if valor_num == 0:
        return None

    desc_limpa = re.sub(r"\s+", " ", (descricao or "").strip())
    tipo = tipo_forcado or ("Saída" if valor_num < 0 else "Entrada")
    cartao_limpo = None if (cartao or "").strip() in ("", "-") else (cartao or "").strip()

    return {
        "data_dt": data_dt,
        "hora": (hora or "").strip(),
        "descricao": desc_limpa,
        "valor": abs(round(valor_num, 2)),
        "tipo": tipo,
        "forma_pagamento": _inferir_forma_pagamento(desc_limpa, cartao_limpo),
        "categoria": categoria_padrao,
        "cartao": cartao_limpo,
        "banco": banco,
    }


def _detectar_banco_pdf(texto: str) -> str:
    txt = texto.casefold()
    if "neon pagamentos" in txt or "neon" in txt:
        return "Neon"
    if "mercado pago" in txt:
        return "Mercado Pago"
    if "nubank" in txt or "nu pagamentos" in txt:
        return "Nubank"
    return "Neon"

def _parse_neon_pdf(texto_total: str, categoria_padrao: str) -> list[dict]:
    texto_limpo = texto_total.replace("\x00", ":")
    texto_limpo = re.sub(r":\s*(R\$)", r"\1", texto_limpo)
    texto_limpo = re.sub(r"R\$\s*\n\s*", "R$ ", texto_limpo)
    linhas = [re.sub(r"\s+", " ", l).strip() for l in texto_limpo.splitlines() if l.strip()]

    linhas_agrupadas: list[str] = []
    for linha in linhas:
        if PADRAO_NEON_LINHA.match(linha):
            linhas_agrupadas.append(linha)
        elif linhas_agrupadas and not PADRAO_NEON_LINHA.match(linhas_agrupadas[-1]):
            linhas_agrupadas[-1] = f"{linhas_agrupadas[-1]} {linha}".strip()
        elif not re.match(
            r"^(DESCRIÇÃO|DATA|HORA|VALOR|SALDO|CARTÃO|\||Nome:|Agência:|Conta:|CPF:|Período:|Extrato|\d{2}/\d{2}/\d{4} a \d{2}/\d{2}/\d{4}|chat no app|24 horas|fale com|0800|whats app|\(11\)|email ouvidoria|ouvidoria@|fin/timeneon|telefone ouvidoria)",
            linha,
            re.IGNORECASE,
        ):
            linhas_agrupadas.append(linha)

    itens: list[dict] = []
    pendente_prefixo_desc = ""
    saldo_anterior: float | None = None

    for item_str in linhas_agrupadas:
        m = PADRAO_NEON_LINHA.match(item_str)
        if not m:
            if not re.search(r"\d{2}/\d{2}/\d{4}", item_str):
                pendente_prefixo_desc = f"{pendente_prefixo_desc} {item_str}".strip()
            continue

        desc = m.group("desc").strip()
        if pendente_prefixo_desc:
            desc = f"{pendente_prefixo_desc} {desc}".strip()
            pendente_prefixo_desc = ""

        data_dt = datetime.strptime(m.group("data"), "%d/%m/%Y").date()
        valor_bruto = _limpar_moeda(m.group("valor"))
        saldo_atual = _limpar_moeda(m.group("saldo"))
        hora = m.group("hora").replace("∶", ":").strip()

        tipo = _inferir_tipo_neon(desc, valor_bruto, saldo_atual, saldo_anterior)
        valor_com_sinal = -abs(valor_bruto) if tipo == "Saída" else abs(valor_bruto)
        saldo_anterior = saldo_atual

        item = _normalizar_lancamento(
            data_dt=data_dt,
            descricao=desc,
            valor_num=valor_com_sinal,
            banco="Neon",
            hora=hora,
            cartao=m.group("cartao"),
            tipo_forcado=tipo,
            categoria_padrao=categoria_padrao,
        )
        if item:
            itens.append(item)

    return itens

def _inferir_tipo_neon(descricao: str, valor_abs: float, saldo_atual: float | None, saldo_anterior: float | None) -> str:
    if saldo_atual is not None and saldo_anterior is not None:
        delta = round(saldo_atual - saldo_anterior, 2)
        if delta < 0:
            return "Saída"
        if delta > 0:
            return "Entrada"

    desc_low = (descricao or "").casefold()
    if any(p in desc_low for p in ("pix enviado", "pix devolvido para", "aplicação em", "aplicacao em", "compra", "pagamento")):
        return "Saída"
    if any(p in desc_low for p in ("pix recebido", "pix devolvido por", "resgate em", "complemento de resgate", "compensação de boleto", "compensacao de boleto")):
        return "Entrada"
    return "Saída" if valor_abs < 0 else "Entrada"

def _parse_nubank_pdf(texto_total: str, categoria_padrao: str) -> list[dict]:
    if "nenhuma movimentação realizada" in texto_total.casefold():
        return []

    linhas = [re.sub(r"\s+", " ", l).strip() for l in texto_total.splitlines() if l.strip()]
    data_atual: date | None = None
    descricao_atual = ""
    itens: list[dict] = []

    for linha in linhas:
        m_dt = RE_DATA_NUBANK.search(linha)
        if m_dt and len(linha) <= 25:
            dia = int(m_dt.group(1))
            mes = MESES_PT.get(m_dt.group(2).upper())
            ano = int(m_dt.group(3))
            if mes:
                try:
                    data_atual = date(ano, mes, dia)
                    continue
                except ValueError:
                    pass

        if RE_IGNORAR_NUBANK.match(linha) or linha in ("|", "-"):
            continue

        m_val = RE_VALOR_NUBANK.match(linha)
        if m_val:
            sinal = m_val.group(1)
            valor_num = _limpar_moeda(f"{sinal}{m_val.group(2)}")
            tipo = "Saída" if sinal == "-" else "Entrada"
            desc = descricao_atual.strip() or (
                "Transferência recebida pelo Pix" if tipo == "Entrada" else "Movimentação"
            )
            item = _normalizar_lancamento(
                data_dt=data_atual or datetime.now().date(),
                descricao=desc,
                valor_num=valor_num,
                banco="Nubank",
                tipo_forcado=tipo,
                categoria_padrao=categoria_padrao,
            )
            if item:
                itens.append(item)
            descricao_atual = ""
            continue

        if linha.startswith(("Transferência", "Pagamento", "Pix", "Compra", "Depósito", "Resgate", "Aplicação")):
            descricao_atual = linha
        elif not descricao_atual and not linha.startswith(("MERCADO PAGO", "Agência:", "Conta:")):
            descricao_atual = linha

    return itens


def _limpar_descricao_mp(texto: str) -> str:
    limpo = RE_ID_OP_MP.sub(" ", texto or "")
    limpo = RE_VALOR_MP.sub(" ", limpo)
    limpo = RE_DATA_MP.sub(" ", limpo)
    limpo = re.sub(
        r"\b(Saldo final:|Data Descrição ID da operação Valor Saldo|Agência:|Conta:|CPF/CNPJ:)\b.*",
        " ",
        limpo,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", limpo).strip(" -|")


def _parse_mercado_pago_pdf(
    texto_total: str,
    categoria_padrao: str,
) -> list[dict]:
    idx_inicio = texto_total.upper().find("DETALHE DOS MOVIMENTOS")
    recorte = texto_total[idx_inicio:] if idx_inicio != -1 else texto_total

    linhas = [re.sub(r"\s+", " ", l).strip() for l in recorte.splitlines() if l.strip()]
    itens: list[dict] = []
    buffer_desc: list[str] = []

    for linha in linhas:
        if RE_IGNORAR_MP.match(linha):
            continue

        m_data = RE_DATA_MP.search(linha)
        valores = RE_VALOR_MP.findall(linha)

        if m_data and valores:
            data_dt = datetime.strptime(m_data.group(1), "%d-%m-%Y").date()

            resto_limpo = _limpar_descricao_mp(linha)
            if resto_limpo:
                buffer_desc.append(resto_limpo)

            desc_final = _limpar_descricao_mp(" ".join(buffer_desc))
            buffer_desc.clear()

            valor_num = _limpar_moeda(valores[0])

            item = _normalizar_lancamento(
                data_dt=data_dt,
                descricao=desc_final or "Movimentação Mercado Pago",
                valor_num=valor_num,
                banco="Mercado Pago",
                categoria_padrao=categoria_padrao,
            )
            if item:
                itens.append(item)
            continue

        if m_data and not valores and linha.strip() == m_data.group(1):
            continue

        if not RE_VALOR_MP.search(linha) and not re.fullmatch(r"[\d\s.,R$-]+", linha):
            frag = _limpar_descricao_mp(linha)
            if frag:
                buffer_desc.append(frag)

    return itens


def ler_extrato_pdf(
    caminho_pdf: str,
    categoria_padrao: str = "Sem categoria",
    ignorar_movimentos_internos: bool = True,
    banco_forcado: str | None = None,
) -> list[dict]:
    """Lê um PDF de extrato e despacha automaticamente para o parser adequado."""
    caminho = Path(caminho_pdf)
    if not caminho.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {caminho_pdf}")

    reader = PdfReader(str(caminho))
    texto_total = "\n".join((page.extract_text() or "") for page in reader.pages)
    banco = (banco_forcado or _detectar_banco_pdf(texto_total)).strip()

    if banco.casefold() == "nubank":
        itens = _parse_nubank_pdf(texto_total, categoria_padrao)
    elif banco.casefold() == "mercado pago":
        itens = _parse_mercado_pago_pdf(texto_total, categoria_padrao)
    else:
        itens = _parse_neon_pdf(texto_total, categoria_padrao)

    if ignorar_movimentos_internos:
        itens = [i for i in itens if not _eh_movimento_interno(i["descricao"])]

    return itens

    