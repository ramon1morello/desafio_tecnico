from pathlib import Path
from urllib.parse import unquote, urlsplit

import fn_extracoes

PORTAL = "https://macapa.ap.gov.br/diarios-oficiais/"
CIDADE = "Macapá"
CHAVE_INVENTARIO = b"macapa.inventario"


def id_documento(url):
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


def verificar(arquivo):
    return fn_extracoes.verificar(arquivo, CIDADE, CHAVE_INVENTARIO, id_documento)


def main():
    arquivo = Path(__file__).resolve().parents[1] / "output" / "macapa.parquet"
    return verificar(arquivo)


if __name__ == "__main__":
    raise SystemExit(main())
