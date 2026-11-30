import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import fn_extracoes

PORTAL = "https://macapa.ap.gov.br/diarios-oficiais/"
CIDADE = "Macapá"
CHAVE_INVENTARIO = b"macapa.inventario"


def id_documento(url):
    # Usa o caminho de um PDF dos domínios oficiais como identificador.
    if not isinstance(url, str):
        return None
    try:
        partes = urlsplit(url)
    except ValueError:
        return None
    caminho = unquote(partes.path)
    if (partes.scheme == "https" and partes.netloc in {"macapa.ap.gov.br", "agencia.macapa.ap.gov.br"}
            and caminho.lower().endswith(".pdf")):
        return caminho
    return None


def classificar_tipo(numero):
    # Classifica como extra as edições com uma letra após o número do diário.
    extra = re.fullmatch(r"\d+(?:\.\d{3})*\s*[-–]?\s*[A-Za-z]", str(numero).strip())
    return "extra" if extra else "normal"


def verificar(arquivo):
    # Executa as checagens com as regras do Diário Oficial de Macapá.
    return fn_extracoes.verificar(arquivo, CIDADE, CHAVE_INVENTARIO, id_documento, classificar_tipo)


def main():
    # Abre a verificação do Parquet padrão de Macapá.
    arquivo = Path(__file__).resolve().parents[1] / "output" / "macapa.parquet"
    return verificar(arquivo)


if __name__ == "__main__":
    raise SystemExit(main())
