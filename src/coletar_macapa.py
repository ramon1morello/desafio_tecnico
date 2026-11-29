import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from time import sleep
from urllib.parse import unquote, urljoin, urlsplit
from zoneinfo import ZoneInfo

import pyarrow as pa
import requests
from bs4 import BeautifulSoup

import fn_extracoes
from verificar_macapa import CHAVE_INVENTARIO, CIDADE, PORTAL, id_documento, verificar


def listar_periodo(sessao, inicio, fim, pausa, tempo_espera):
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
            numero, data_publicacao, titulo = [celula.get_text(" ", strip=True) for celula in celulas[:3]]
            publicado = datetime.strptime(data_publicacao, "%d/%m/%Y").date()
            url = urljoin(PORTAL, link["href"])
            nome = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
            descricao = f"{titulo} {nome}".casefold().replace("_", " ")
            if re.search(r"\bsuplement", descricao):
                tipo = "suplemento"
            elif re.search(r"\bextra(?:s?\b|ordin)", descricao):
                tipo = "extra"
            else:
                tipo = "normal"
            edicoes.append({"numero": numero, "data": publicado.isoformat(), "url": url, "tipo": tipo})

        if len(edicoes) != total:
            raise ValueError(f"O portal informou {total} edições em {mes}, mas foram lidas {len(edicoes)}.")
        print(f"{mes} registrou {total} edições no índice.", flush=True)
        meses.append({"mes": mes, "total": total, "edicoes": edicoes})
    return meses[::-1]


def main():
    # Configuração da execução.
    raiz = Path(__file__).resolve().parents[1]
    dias = 60
    inicio_fixo = None  # Exemplo: "2026-09-30"
    fim_fixo = None     # Exemplo: "2026-11-28"
    saida = raiz / "output" / "macapa.parquet"
    retomar = False
    ocr = True
    dpi_ocr = 200
    tessdata = raiz / ".cache" / "tessdata"
    pausa = 2.5
    tempo_espera = 45

    try:
        if saida.suffix.lower() != ".parquet":
            raise ValueError("Configure uma saída .parquet.")
        if ocr and tessdata is not None and not (tessdata / "por.traineddata").is_file():
            raise ValueError(f"Modelo português de OCR ausente em {tessdata}. Consulte o README.")
        fuso = ZoneInfo("America/Belem")
        with requests.Session() as sessao:
            dados = {}
            if retomar:
                registros, inventario = fn_extracoes.ler_coleta(saida, CHAVE_INVENTARIO)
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

            _, _, esperadas, paginas = fn_extracoes.validar_inventario(inventario, id_documento)
            pendentes = {url: tipo for url, tipo in esperadas.items() if url not in paginas}
            if retomar and ocr:
                for url, registro in dados.items():
                    if not (registro["ds_texto_completo"] or "").strip():
                        pendentes[url] = esperadas[url]
            if retomar and not pendentes:
                return verificar(saida)

            for indice, (url, tipo) in enumerate(pendentes.items(), start=1):
                print(f"Lendo PDF {indice}/{len(pendentes)}. {url}", flush=True)
                sleep(pausa)
                try:
                    resposta = sessao.get(url, timeout=tempo_espera)
                    html = "text/html" in resposta.headers.get("Content-Type", "").lower()
                    if resposta.status_code in {401, 403, 429} or (resposta.ok and html):
                        print(f"Leitura interrompida em {url}. Resposta HTTP {resposta.status_code}.", file=sys.stderr)
                        break
                    resposta.raise_for_status()
                    texto, total_paginas = fn_extracoes.extrair_texto_pdf(
                        resposta.content, ocr, dpi_ocr, str(tessdata) if tessdata is not None else None,
                    )
                except KeyboardInterrupt:
                    print("Leitura interrompida. Gravando as edições já processadas.", file=sys.stderr)
                    break
                except (requests.RequestException, ValueError, RuntimeError, OSError) as erro:
                    print(f"Falha em {url}. {erro}", file=sys.stderr, flush=True)
                    continue
                paginas[url] = total_paginas
                dados[url] = {
                    "nm_cidade": CIDADE,
                    "nm_tipo": tipo,
                    "nm_url": url,
                    "ds_texto_completo": texto,
                    "dh_data_extracao": datetime.now(fuso).isoformat(timespec="seconds"),
                }
                if ocr and indice % 5 == 0:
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
