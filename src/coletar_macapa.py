import json
import sys
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import pyarrow as pa
import pymupdf
import requests
from bs4 import BeautifulSoup

import fn_extracoes
from verificar_macapa import CHAVE_INVENTARIO, CIDADE, PORTAL, classificar_tipo, id_documento, verificar


def preparar_modelo_ocr(sessao, tessdata, tempo_espera):
    # Baixa e valida o modelo de português quando ele falta no cache.
    modelo = tessdata / "por.traineddata"
    if modelo.is_file():
        return
    print("Preparando o modelo de OCR em português.", flush=True)
    url = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/por.traineddata"
    resposta = sessao.get(url, timeout=tempo_espera)
    resposta.raise_for_status()
    if sha256(resposta.content).hexdigest() != "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb":
        raise ValueError("O modelo português de OCR baixado falhou na verificação de integridade.")
    tessdata.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=tessdata) as pasta:
        temporario = Path(pasta) / modelo.name
        temporario.write_bytes(resposta.content)
        temporario.replace(modelo)


def listar_periodo(sessao, inicio, fim, pausa, tempo_espera):
    # Consulta as abas mensais e confere a contagem de edições nas tabelas.
    resposta = sessao.get(PORTAL, timeout=tempo_espera)
    resposta.raise_for_status()
    pagina = BeautifulSoup(resposta.content, "html.parser")
    painel = pagina.find("div", attrs={"wire:snapshot": True})
    script = pagina.find("script", attrs={"data-update-uri": True, "data-csrf": True})
    if painel is None or script is None:
        raise ValueError("Não foi possível localizar o formulário de diários no portal.")
    rota = urljoin(resposta.url, script["data-update-uri"])
    if urlsplit(rota).netloc != urlsplit(PORTAL).netloc or urlsplit(rota).scheme != "https":
        raise ValueError("A consulta mensal aponta para um endereço inesperado.")
    snapshot = painel["wire:snapshot"]
    componente = json.loads(snapshot)
    if componente["memo"]["name"] != "official-diaries":
        raise ValueError("O formulário de diários mudou.")
    estado = componente["data"]

    meses = []
    for mes in reversed(list(fn_extracoes.meses_no_intervalo(inicio, fim))):
        ano, numero_mes = mes.split("-")
        chamadas = []
        if str(estado["year"]) != ano:
            chamadas.append({"path": "", "method": "changeYear", "params": [ano]})
        if chamadas or str(estado["currentTab"]).zfill(2) != numero_mes:
            chamadas.append({"path": "", "method": "setMonth", "params": [numero_mes]})
            sleep(pausa)
            resposta = sessao.post(
                rota,
                json={"_token": script["data-csrf"], "components": [
                    {"snapshot": snapshot, "updates": {}, "calls": chamadas},
                ]},
                headers={"X-Livewire": "", "Referer": PORTAL},
                timeout=tempo_espera,
                allow_redirects=False,
            )
            resposta.raise_for_status()
            componente = resposta.json()["components"][0]
            snapshot = componente["snapshot"]
            estado = json.loads(snapshot)["data"]
            painel = BeautifulSoup(componente["effects"]["html"], "html.parser")

        if str(estado["year"]) != ano or str(estado["currentTab"]).zfill(2) != numero_mes:
            raise ValueError(f"O portal retornou outro mês ao consultar {mes}.")
        total = len(estado["tabDiaries"][0])
        tabela = painel.select_one("table tbody")
        if tabela is None:
            raise ValueError(f"Tabela de edições ausente em {mes}.")
        edicoes = []
        for linha in tabela.find_all("tr", recursive=False):
            celulas = linha.find_all("td", recursive=False)
            if not total and len(celulas) == 1 and celulas[0].has_attr("colspan"):
                continue
            link = celulas[3].find("a", href=True) if len(celulas) == 4 else None
            if link is None:
                raise ValueError(f"Linha sem os dados do PDF em {mes}.")
            numero, data_publicacao = [celula.get_text(" ", strip=True) for celula in celulas[:2]]
            publicado = datetime.strptime(data_publicacao, "%d/%m/%Y").date()
            url = urljoin(PORTAL, link["href"])
            tipo = classificar_tipo(numero)
            edicoes.append({"numero": numero, "data": publicado.isoformat(), "url": url, "tipo": tipo})

        if len(edicoes) != total:
            raise ValueError(f"O portal informou {total} edições em {mes}, mas foram lidas {len(edicoes)}.")
        print(f"{mes} registrou {total} edições no índice.", flush=True)
        meses.append({"mes": mes, "total": total, "edicoes": edicoes})
    return meses[::-1]


def contar_paginas(arquivo):
    # Confere se o PDF pode ser lido e retorna sua contagem de páginas.
    with pymupdf.open(arquivo) as documento:
        if documento.needs_pass or not documento.page_count:
            raise ValueError("PDF protegido por senha ou sem páginas.")
        return documento.page_count


def baixar_pdf(sessao, url, arquivo, tempo_espera):
    # Baixa o PDF por blocos e move o arquivo validado para o cache local.
    with sessao.get(url, timeout=tempo_espera, stream=True) as resposta:
        resposta.raise_for_status()
        if "text/html" in resposta.headers.get("Content-Type", "").lower():
            raise requests.HTTPError("O portal devolveu HTML no lugar do PDF.", response=resposta)
        with TemporaryDirectory(dir=arquivo.parent) as pasta:
            temporario = Path(pasta) / arquivo.name
            with temporario.open("wb") as destino:
                for bloco in resposta.iter_content(chunk_size=512 * 1024):
                    destino.write(bloco)
            with temporario.open("rb") as origem:
                if b"%PDF-" not in origem.read(1024):
                    raise ValueError("A resposta do link não contém um PDF.")
            paginas = contar_paginas(temporario)
            temporario.replace(arquivo)
            return paginas


def main():
    # Grava os PDFs e o inventário antes de extrair o texto offline.
    # Configuração da execução.
    raiz = Path(__file__).resolve().parents[1]
    dias = 60
    inicio_fixo = None  # Exemplo: "2026-09-30"
    fim_fixo = None     # Exemplo: "2026-11-28"
    saida = raiz / "output" / "macapa.parquet"
    pasta_pdfs = raiz / "output" / "temp"
    retomar = False
    somente_baixar = False  # Use retomar = True para preencher o texto em outra execução.
    ocr = True
    dpi_ocr = 300
    tessdata = raiz / ".cache" / "tessdata"
    pausa = 2.5
    tempo_espera = 45

    try:
        if saida.suffix.lower() != ".parquet":
            raise ValueError("Configure uma saída .parquet.")
        fuso = ZoneInfo("America/Belem")
        with requests.Session() as sessao:
            dados = {}
            if retomar:
                registros, inventario = fn_extracoes.ler_coleta(saida, CHAVE_INVENTARIO)
                fn_extracoes.atualizar_tipos(registros, inventario, classificar_tipo)
                dados = {registro["nm_url"]: registro for registro in registros}
                removidas = inventario.get("duplicadas", {}).keys()
                if dados.keys() & removidas or (dados.keys() | removidas) != inventario["paginas_pdf"].keys():
                    raise ValueError("Os registros existentes divergem do inventário.")
            else:
                if dias < 1 or bool(inicio_fixo) != bool(fim_fixo):
                    raise ValueError("Configure dias positivos ou as duas datas fixas.")
                fim = date.fromisoformat(fim_fixo) if fim_fixo else datetime.now(fuso).date()
                inicio = date.fromisoformat(inicio_fixo) if inicio_fixo else fim - timedelta(days=dias - 1)
                if inicio > fim:
                    raise ValueError("A data inicial precisa ser anterior ou igual à data final.")
                print(f"Consultando o período de {inicio} a {fim}", flush=True)
                inventario = {
                    "inicio": inicio.isoformat(), "fim": fim.isoformat(),
                    "meses": listar_periodo(sessao, inicio, fim, pausa, tempo_espera), "paginas_pdf": {},
                }

            _, _, esperadas, paginas = fn_extracoes.validar_inventario(inventario, id_documento, classificar_tipo)
            pendentes = {url: tipo for url, tipo in esperadas.items() if url not in paginas}
            if retomar:
                for url, registro in dados.items():
                    if not (registro["ds_texto_completo"] or "").strip():
                        pendentes[url] = esperadas[url]

            arquivos = {}
            interrompido = False
            if pendentes:
                pasta_pdfs.mkdir(parents=True, exist_ok=True)
            for indice, (url, tipo) in enumerate(pendentes.items(), start=1):
                arquivo = pasta_pdfs / f"{sha256(url.encode('utf-8')).hexdigest()}.pdf"
                try:
                    total_paginas = 0
                    if retomar and arquivo.is_file():
                        try:
                            total_paginas = contar_paginas(arquivo)
                            print(f"PDF local {indice}/{len(pendentes)}. {url}", flush=True)
                        except (ValueError, RuntimeError, OSError):
                            print(f"PDF local inválido. {url}", file=sys.stderr)
                    if not total_paginas:
                        print(f"Baixando PDF {indice}/{len(pendentes)}. {url}", flush=True)
                        sleep(pausa)
                        total_paginas = baixar_pdf(sessao, url, arquivo, tempo_espera)
                except KeyboardInterrupt:
                    print("Downloads interrompidos. Gravando o progresso.", file=sys.stderr)
                    interrompido = True
                    break
                except requests.HTTPError as erro:
                    print(f"Falha em {url}. {erro}", file=sys.stderr, flush=True)
                    resposta = erro.response
                    if resposta is not None and (resposta.status_code in {401, 403, 429} or resposta.ok):
                        break
                    continue
                except (requests.RequestException, ValueError, RuntimeError, OSError) as erro:
                    print(f"Falha em {url}. {erro}", file=sys.stderr, flush=True)
                    continue
                arquivos[url] = arquivo
                paginas[url] = total_paginas
                dados[url] = {
                    "nm_cidade": CIDADE,
                    "nm_tipo": tipo,
                    "nm_url": url,
                    "ds_texto_completo": "",
                    "dh_data_extracao": datetime.now(fuso).isoformat(timespec="seconds"),
                }

            modelo_pronto = True
            if arquivos and ocr and tessdata is not None and not interrompido:
                try:
                    preparar_modelo_ocr(sessao, tessdata, tempo_espera)
                except (requests.RequestException, ValueError, OSError) as erro:
                    print(f"Modelo de OCR indisponível. {erro}", file=sys.stderr)
                    modelo_pronto = False

        fn_extracoes.salvar_coleta(saida, dados.values(), inventario, CHAVE_INVENTARIO)
        if somente_baixar or interrompido or not modelo_pronto:
            print(f"{len(arquivos)} PDFs disponíveis para leitura local em {pasta_pdfs}.", flush=True)
            return int(interrompido or not modelo_pronto or len(arquivos) != len(pendentes))
        if not arquivos:
            return verificar(saida)

        print("Sessão HTTP encerrada. Lendo os PDFs locais.", flush=True)
        for indice, (url, arquivo) in enumerate(arquivos.items(), start=1):
            print(f"Extraindo texto {indice}/{len(arquivos)}. {url}", flush=True)
            try:
                texto, paginas[url] = fn_extracoes.extrair_texto_pdf(
                    arquivo.read_bytes(), ocr, dpi_ocr, str(tessdata) if tessdata is not None else None,
                    ocr_colunas=True,
                )
            except KeyboardInterrupt:
                print("Leitura local interrompida. Gravando o progresso.", file=sys.stderr)
                break
            except (ValueError, RuntimeError, OSError) as erro:
                print(f"Falha ao ler {arquivo}. {erro}", file=sys.stderr, flush=True)
                continue
            dados[url]["ds_texto_completo"] = texto
            dados[url]["dh_data_extracao"] = datetime.now(fuso).isoformat(timespec="seconds")
            if indice % 5 == 0:
                fn_extracoes.salvar_coleta(saida, dados.values(), inventario, CHAVE_INVENTARIO)

        fn_extracoes.salvar_coleta(saida, dados.values(), inventario, CHAVE_INVENTARIO)
        return verificar(saida)
    except (
        requests.RequestException, OSError, ValueError, RuntimeError, KeyError, IndexError,
        TypeError, AttributeError, OverflowError, pa.ArrowException,
    ) as erro:
        print(f"Coleta interrompida. {erro}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
