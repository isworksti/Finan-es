import sys
from pathlib import Path

RAIZ_PROJETO = Path(__file__).resolve().parent.parent
if str(RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROJETO))

from database.crud import salvar_transacao
from services.importador_extrato import ler_extrato_pdf

CAMINHO_PDF = r"C:\Users\Multfacil\Documents\Projs\FinanSSes\tests\teste.pdf"
PERFIL_TESTE_ID = 999  # usa um ID de perfil de teste
GRAVAR_NO_BANCO = False  # muda para True quando quiseres testar a inserção


def main():
    itens = ler_extrato_pdf(
        CAMINHO_PDF,
        categoria_padrao="Sem categoria",
        ignorar_movimentos_internos=True,
    )

    print(f"Total de lançamentos extraídos: {len(itens)}\n")
    for item in itens[:15]:
        print(
            f"{item['data_dt']} | {item['hora']} | {item['tipo']:7s} | "
            f"R$ {item['valor']:8.2f} | {item['forma_pagamento']:13s} | {item['descricao']}"
        )

    if GRAVAR_NO_BANCO:
        gravados = 0
        for item in itens:
            ok = salvar_transacao(
                descricao=item["descricao"],
                valor=item["valor"],
                tipo=item["tipo"],
                forma_pagamento=item["forma_pagamento"],
                data_dt=item["data_dt"],
                perfil_id=PERFIL_TESTE_ID,
                categoria=item["categoria"],
            )
            if ok:
                gravados += 1
        print(f"\nGravados no perfil {PERFIL_TESTE_ID}: {gravados}")


if __name__ == "__main__":
    main()