import json
import re
import unicodedata
from collections import Counter
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import pyarrow as pa
import pyarrow.parquet as pq

PORTAL = "https://diariooficial.fortaleza.ce.gov.br/"
CIDADE = "Fortaleza"
CHAVE_INVENTARIO = b"fortaleza.inventario"
COLUNAS = ["nm_cidade", "nm_tipo", "nm_url", "ds_texto_completo", "dh_data_extracao"]
TIPOS = {"normal", "extra", "suplemento"}
PALAVRA = re.compile(r"[^\W\d_]{2,}")
TEXTO_CORROMPIDO = re.compile(r"\(cid:\d+\)|Ã[\x80-\xbf]|Â[\x80-\xbf]|â[€‚]|ï¿½")
DATA_HORA = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")


def meses_no_intervalo(inicio, fim):
    ano, mes = inicio.year, inicio.month
    while (ano, mes) <= (fim.year, fim.month):
        yield f"{ano:04d}-{mes:02d}"
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)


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


def problema_texto(texto):
    if not isinstance(texto, str) or not texto.strip():
        return "vazio"
    texto = unicodedata.normalize("NFC", texto)
    letras = sum(c.isalpha() for c in texto)
    corrompidos = len(TEXTO_CORROMPIDO.findall(texto)) + sum(
        c == "\ufffd" or (unicodedata.category(c) in {"Cc", "Co"} and c not in "\t\n\r\f")
        for c in texto
    )
    palavras = PALAVRA.findall(texto)
    if (
        not palavras
        or (letras < 8 and len(palavras) < 2)
        or corrompidos > max(1, letras * 0.02)
        or letras < sum(c.isalnum() for c in texto) * 0.10
        or len(set("".join(palavras).casefold())) < 3
    ):
        return "possivelmente ilegível"
    return None


def hash_texto(texto):
    normalizado = "\f".join(" ".join(pagina.split()) for pagina in texto.split("\f"))
    return sha256(normalizado.encode("utf-8")).hexdigest()


def validar_inventario(inventario):
    inicio = date.fromisoformat(inventario["inicio"])
    fim = date.fromisoformat(inventario["fim"])
    meses = inventario["meses"]
    if inicio > fim or [m["mes"] for m in meses] != list(meses_no_intervalo(inicio, fim)):
        raise ValueError("o inventário não cobre todos os meses do intervalo")

    esperadas = {}
    identificadores = set()
    for mes in meses:
        if type(mes["total"]) is not int or len(mes["edicoes"]) != mes["total"]:
            raise ValueError(f"a contagem de {mes['mes']} diverge do total informado pelo portal")
        for edicao in mes["edicoes"]:
            publicacao = date.fromisoformat(edicao["data"])
            url = edicao["url"]
            identificador = id_documento(url)
            if not identificador or identificador in identificadores:
                raise ValueError(f"URL inválida ou documento repetido no inventário: {url}")
            if publicacao.isoformat()[:7] != mes["mes"] or edicao["tipo"] not in TIPOS:
                raise ValueError(f"data ou tipo inválido no inventário: {url}")
            identificadores.add(identificador)
            if inicio <= publicacao <= fim:
                esperadas[url] = edicao["tipo"]

    paginas = inventario["paginas_pdf"]
    if not isinstance(paginas, dict) or any(
        url not in esperadas or type(qtd) is not int or qtd <= 0 for url, qtd in paginas.items()
    ):
        raise ValueError("contagem de páginas dos PDFs inválida no inventário")
    removidas = inventario.get("duplicadas", {})
    for url, copia in removidas.items():
        mantida = copia["url_mantida"]
        if (url not in paginas or mantida not in paginas or mantida in removidas
                or paginas[url] != paginas[mantida] or not re.fullmatch(r"[0-9a-f]{64}", copia["sha256"])):
            raise ValueError(f"Duplicata inválida no inventário. {url}")
    return inicio, fim, esperadas, paginas


def ler_coleta(arquivo):
    tabela = pq.read_table(arquivo, use_threads=False, pre_buffer=False)
    if tabela.column_names != COLUNAS or any(
        not (pa.types.is_string(campo.type) or pa.types.is_large_string(campo.type)) for campo in tabela.schema
    ):
        raise ValueError(f"Esquema inválido. Esperadas as colunas de texto {COLUNAS}.")
    inventario = (tabela.schema.metadata or {}).get(CHAVE_INVENTARIO)
    if inventario is None:
        raise ValueError("Inventário ausente nos metadados do Parquet.")
    return tabela.to_pylist(), json.loads(inventario)


def verificar(arquivo):
    completude, duplicatas, legibilidade = [], [], []
    try:
        registros, inventario = ler_coleta(arquivo)
        inicio, fim, esperadas, paginas = validar_inventario(inventario)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, pa.ArrowException) as erro:
        print(f"Coleta completa? Não foi possível verificar. {erro}")
        return 1
    removidas = inventario.get("duplicadas", {})
    print(f"Período de {inicio} a {fim}. {len(esperadas)} URLs no portal e {len(registros)} linhas no Parquet.")
    print(f"Cópias removidas na coleta: {len(removidas)}")

    identificadores = Counter()
    textos = {}
    urls = set()
    for numero, linha in enumerate(registros, start=1):
        url = linha["nm_url"]
        referencia = url or f"linha {numero}"
        identificador = id_documento(url)
        if identificador:
            identificadores[identificador] += 1
            urls.add(url)
        else:
            completude.append(f"URL inválida em {referencia}")
        if linha["nm_cidade"] != CIDADE or linha["nm_tipo"] not in TIPOS:
            completude.append(f"cidade ou tipo inválido em {referencia}")
        elif url in esperadas and linha["nm_tipo"] != esperadas[url]:
            completude.append(f"tipo diverge do inventário em {referencia}")

        extracao = linha["dh_data_extracao"] or ""
        try:
            if not DATA_HORA.fullmatch(extracao):
                raise ValueError
            datetime.fromisoformat(extracao.replace("Z", "+00:00"))
        except ValueError:
            completude.append(f"data de extração inválida em {referencia}")

        texto = linha["ds_texto_completo"]
        if not texto or not texto.strip():
            legibilidade.append(f"texto vazio em {referencia}")
        else:
            partes = texto.split("\f")
            for pagina, parte in enumerate(partes, start=1):
                problema = problema_texto(parte)
                if problema:
                    legibilidade.append(f"página {pagina} com texto {problema} em {referencia}")
            if url in paginas and len(partes) != paginas[url]:
                completude.append(f"{len(partes)} de {paginas[url]} páginas em {referencia}")
            resumo = hash_texto(texto)
            anterior = textos.setdefault(resumo, referencia)
            if anterior != referencia:
                duplicatas.append(f"texto idêntico em {anterior} e {referencia}")

    for identificador, qtd in identificadores.items():
        if qtd > 1:
            duplicatas.append(f"documento {identificador} tem {qtd} linhas")
    for url, copia in removidas.items():
        if url in urls:
            duplicatas.append(f"Cópia ainda presente no Parquet. {url}")
        if textos.get(copia["sha256"]) != copia["url_mantida"]:
            completude.append(f"A cópia removida {url} ficou sem documento correspondente no Parquet.")
    for url in sorted(esperadas.keys() - urls - removidas.keys()):
        completude.append(f"edição ausente: {url}")
    for url in sorted(urls - esperadas.keys()):
        completude.append(f"edição sem correspondência no inventário: {url}")
    for url in sorted((urls & esperadas.keys()) - paginas.keys()):
        completude.append(f"PDF sem contagem de páginas: {url}")

    print(f"Coleta completa? {'Não' if completude else 'Sim, em relação ao inventário do portal.'}")
    print(f"Há duplicatas? {'Sim' if duplicatas else 'Não'}")
    print(f"Algum texto saiu vazio ou possivelmente ilegível? {'Sim' if legibilidade else 'Não'}")
    for falha in completude + duplicatas + legibilidade:
        print(f"- {falha}")
    return int(bool(completude or duplicatas or legibilidade))


def main():
    arquivo = Path(__file__).resolve().parents[1] / "output" / "fortaleza.parquet"
    return verificar(arquivo)


if __name__ == "__main__":
    raise SystemExit(main())
