import re
from pathlib import Path
from urllib.parse import urlsplit

import fn_extracoes
from fn_extracoes import COLUNAS, hash_texto, meses_no_intervalo, problema_texto

PORTAL = "https://diariooficial.fortaleza.ce.gov.br/"
CIDADE = "Fortaleza"
CHAVE_INVENTARIO = b"fortaleza.inventario"


def id_documento(url):
    if not isinstance(url, str):
        return None
    try:
        partes = urlsplit(url)
    except ValueError:
        return None
    caminho = re.fullmatch(r"/api/nodes/([\w.-]+)/content", partes.path)
    if partes.scheme == "https" and partes.netloc == urlsplit(PORTAL).netloc and caminho:
        return caminho[1]
    return None


def validar_inventario(inventario):
    return fn_extracoes.validar_inventario(inventario, id_documento)


def ler_coleta(arquivo):
    return fn_extracoes.ler_coleta(arquivo, CHAVE_INVENTARIO)


def verificar(arquivo):
    return fn_extracoes.verificar(arquivo, CIDADE, CHAVE_INVENTARIO, id_documento)


def main():
    arquivo = Path(__file__).resolve().parents[1] / "output" / "fortaleza.parquet"
    return verificar(arquivo)


if __name__ == "__main__":
    raise SystemExit(main())
