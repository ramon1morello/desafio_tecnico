import re
from pathlib import Path
from urllib.parse import urlsplit

import fn_extracoes
from fn_extracoes import COLUNAS, hash_texto, meses_no_intervalo, problema_texto

PORTAL = "https://diariooficial.fortaleza.ce.gov.br/"
CIDADE = "Fortaleza"
CHAVE_INVENTARIO = b"fortaleza.inventario"


def id_documento(url):
    # Extrai o ID do documento a partir de uma URL válida do portal.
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


def classificar_tipo(numero):
    # Classifica como suplemento as edições cujo número termina em S.
    suplemento = re.fullmatch(r"\d+(?:\.\d{3})*\s*[-–]?\s*s", str(numero).strip(), re.IGNORECASE)
    return "suplemento" if suplemento else "normal"


def validar_inventario(inventario):
    # Aplica as regras de identificação e classificação de Fortaleza ao inventário.
    return fn_extracoes.validar_inventario(inventario, id_documento, classificar_tipo)


def ler_coleta(arquivo):
    # Recupera o Parquet e seu inventário pela chave de Fortaleza.
    return fn_extracoes.ler_coleta(arquivo, CHAVE_INVENTARIO)


def verificar(arquivo):
    # Executa as checagens com as regras do Diário Oficial de Fortaleza.
    return fn_extracoes.verificar(arquivo, CIDADE, CHAVE_INVENTARIO, id_documento, classificar_tipo)


def main():
    # Abre a verificação do Parquet padrão de Fortaleza.
    arquivo = Path(__file__).resolve().parents[1] / "output" / "fortaleza.parquet"
    return verificar(arquivo)


if __name__ == "__main__":
    raise SystemExit(main())
