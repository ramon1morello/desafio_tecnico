import base64
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pymupdf
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from verificar_fortaleza import (
    CHAVE_INVENTARIO,
    CIDADE,
    COLUNAS,
    PORTAL,
    hash_texto,
    ler_coleta,
    meses_no_intervalo,
    problema_texto,
    validar_inventario,
    verificar,
)

LER_PDF = """
const [url, concluir] = arguments;
fetch(url, {cache: 'no-store', signal: AbortSignal.timeout(90000)})
    .then(async resposta => {
        const tipo = resposta.headers.get('content-type') ?? '';
        const html = tipo.includes('text/html');
        if (!resposta.ok || html) {
            concluir({erro: `HTTP ${resposta.status} (${tipo})`, status: resposta.status, html});
            return;
        }
        const leitor = new FileReader();
        leitor.onload = () => concluir({base64: leitor.result.split(',')[1]});
        leitor.onerror = () => concluir({erro: 'Falha ao ler os bytes do PDF.'});
        leitor.readAsDataURL(await resposta.blob());
    })
    .catch(erro => concluir({erro: String(erro)}));
"""


def listar_mes(driver, espera, mes, pausa, tempo_captcha):
    ano, mes_numero = mes.split("-")
    print(f"Consultando o índice de {mes}.", flush=True)
    sleep(pausa)
    driver.get(PORTAL)
    espera.until(EC.presence_of_element_located((By.CSS_SELECTOR, f'#ano option[value="{ano}"]')))
    Select(driver.find_element(By.ID, "ano")).select_by_value(ano)
    espera.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#mes option[value]:not([value=''])")))
    seletor_mes = Select(espera.until(EC.element_to_be_clickable((By.ID, "mes"))))
    opcoes = {opcao.get_attribute("value") for opcao in seletor_mes.options}
    opcao = mes_numero if mes_numero in opcoes else str(int(mes_numero))
    if opcao not in opcoes:
        return {"mes": mes, "total": 0, "edicoes": []}
    seletor_mes.select_by_value(opcao)

    edicoes = []
    pagina = paginas = 1
    total = 0
    painel = (By.CSS_SELECTOR, "#resultado:not(.resultado-hidden)")
    legenda = (By.CSS_SELECTOR, "#resultado .pagination-info")
    captcha = (By.ID, "captcha-input")
    falha = (By.CSS_SELECTOR, "#resultado .message.error, #resultado .message.empty")
    while pagina <= paginas:
        sleep(pausa)
        seletor = "#form-pesquisa button[type='submit']" if pagina == 1 else ".pagination-bar button:last-child"
        espera.until(EC.element_to_be_clickable((By.CSS_SELECTOR, seletor))).click()
        resultado = (EC.visibility_of_element_located(painel) if pagina == 1 else
                     EC.text_to_be_present_in_element(legenda, f"Página {pagina} de {paginas}"))
        espera.until(EC.any_of(EC.visibility_of_element_located(captcha), EC.visibility_of_element_located(falha), resultado))
        if driver.find_elements(*captcha):
            if pagina > 1 or not tempo_captcha:
                raise RuntimeError(f"O portal exigiu CAPTCHA em {mes}, página {pagina}.")
            print(f"Digite o CAPTCHA de {mes} no navegador e clique em Listar / Pesquisar.", flush=True)
            WebDriverWait(driver, tempo_captcha).until(EC.invisibility_of_element_located(captcha))
            espera.until(resultado)

        avisos = driver.find_elements(By.CSS_SELECTOR, "#resultado .message.error, #resultado .fallback-notice")
        contador = re.fullmatch(r"([1-9]\d*) resultado\(s\)", driver.find_element(By.ID, "results-count").text)
        if avisos or not contador:
            detalhe = avisos[0].text if avisos else "O portal exibiu uma listagem vazia para o mês selecionado."
            raise RuntimeError(f"Busca inválida em {mes}, página {pagina}. {detalhe}")
        numeros = driver.find_elements(*legenda)
        paginas_visiveis = numeros[0].text if numeros else "Página 1 de 1"
        paginacao = re.fullmatch(r"Página (\d+) de (\d+)", paginas_visiveis)
        if not paginacao or int(paginacao[1]) != pagina:
            raise RuntimeError(f"Paginação inválida em {mes}, página {pagina}.")
        contagem = int(contador[1]), int(paginacao[2])
        if pagina == 1:
            total, paginas = contagem
        elif contagem != (total, paginas):
            raise RuntimeError(f"O total de resultados de {mes} mudou durante a paginação.")

        for item in driver.find_elements(By.CSS_SELECTOR, "#resultado .result-item"):
            numero, publicado, titulo = [campo.text for campo in item.find_elements(By.CSS_SELECTOR, ".result-dl dd")]
            data = datetime.strptime(publicado, "%d/%m/%Y").date().isoformat()
            url = item.find_element(By.CSS_SELECTOR, '.result-actions a[target="_blank"]').get_attribute("href")
            nome = parse_qs(urlsplit(url).query).get("name", [""])[0]
            descricao = f"{titulo} {nome}".casefold().replace("_", " ")
            tipo = "normal"
            if re.search(r"\bsuplement", descricao):
                tipo = "suplemento"
            elif re.search(r"\bextra(?:s?\b|ordin)", descricao):
                tipo = "extra"
            elif re.fullmatch(r"[\d.]+\s*s", numero, re.IGNORECASE):
                tipo = "suplemento"
            elif re.fullmatch(r"[\d.]+\s*e", numero, re.IGNORECASE):
                tipo = "extra"
            edicoes.append({"numero": numero, "data": data, "url": url, "tipo": tipo})
        pagina += 1

    if len(edicoes) != total:
        raise RuntimeError(f"A busca de {mes} mostrou {total} resultados, mas foram lidas {len(edicoes)} edições.")
    print(f"{mes} registrou {len(edicoes)} de {total} edições.", flush=True)
    return {"mes": mes, "total": total, "edicoes": edicoes}


def extrair_texto(base64_pdf, ocr):
    conteudo = base64.b64decode(base64_pdf)
    if b"%PDF-" not in conteudo[:1024]:
        raise ValueError("A resposta do link não contém um PDF.")
    paginas = []
    with pymupdf.open(stream=conteudo, filetype="pdf") as documento:
        if documento.needs_pass or not documento.page_count:
            raise ValueError("PDF protegido por senha ou sem páginas.")
        for pagina in documento:
            texto = pagina.get_text(sort=True)
            if ocr and problema_texto(texto):
                camada_ocr = pagina.get_textpage_ocr(language="por", dpi=300, full=True)
                texto = pagina.get_text(textpage=camada_ocr, sort=True)
            paginas.append(texto.replace("\f", "\n").strip())
    return "\f".join(paginas), len(paginas)


def salvar_coleta(saida, dados, inventario):
    unicos, textos = {}, {}
    duplicadas = inventario.setdefault("duplicadas", {})
    for registro in dados:
        url = registro["nm_url"]
        if url in unicos or url in duplicadas:
            print(f"Linha repetida removida. {url}")
            continue
        texto = registro["ds_texto_completo"]
        if texto and texto.strip():
            resumo = hash_texto(texto)
            mantida = textos.setdefault(resumo, url)
            if mantida != url:
                duplicadas[url] = {"url_mantida": mantida, "sha256": resumo}
                print(f"Cópia removida. {url}\n  URL mantida. {mantida}")
                continue
        unicos[url] = registro

    dataframe = pd.DataFrame(unicos.values(), columns=COLUNAS, dtype="string")
    tabela = pa.Table.from_pandas(dataframe, preserve_index=False, nthreads=1)
    metadados = {**(tabela.schema.metadata or {}), CHAVE_INVENTARIO: json.dumps(inventario).encode("utf-8")}
    saida.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=saida.parent) as pasta:
        temporario = Path(pasta) / saida.name
        pq.write_table(tabela.replace_schema_metadata(metadados), temporario, compression="zstd")
        temporario.replace(saida)
    print(f"{saida} gravado com {len(unicos)} registro(s).", flush=True)


def main():
    # Configuração da execução.
    dias = 60
    inicio_fixo = None  # Exemplo: "2026-09-30"
    fim_fixo = None     # Exemplo: "2026-11-28"
    saida = Path(__file__).resolve().parents[1] / "output" / "fortaleza.parquet"
    navegador = "edge"  # "edge" ou "chrome"
    retomar = False
    headless = False
    ocr = False
    pausa = 2.5
    tempo_espera = 45
    tempo_captcha = 0 if headless else 180

    try:
        if saida.suffix.lower() != ".parquet" or navegador not in {"edge", "chrome"}:
            raise ValueError("Configure uma saída .parquet e o navegador edge ou chrome.")

        fuso = ZoneInfo("America/Fortaleza")
        dados = []
        if retomar:
            dados, inventario = ler_coleta(saida)
            inicio, fim, pendentes, paginas = validar_inventario(inventario)
            urls = {registro["nm_url"] for registro in dados}
            removidas = inventario.get("duplicadas", {}).keys()
            if urls & removidas or (urls | removidas) != paginas.keys():
                raise ValueError("Os registros existentes divergem do inventário.")
            pendentes = {url: tipo for url, tipo in pendentes.items() if url not in paginas}
            if not pendentes:
                salvar_coleta(saida, dados, inventario)
                return verificar(saida)
        else:
            if dias < 1 or bool(inicio_fixo) != bool(fim_fixo):
                raise ValueError("Configure dias positivos ou preencha as duas datas fixas.")
            fim = date.fromisoformat(fim_fixo) if fim_fixo else datetime.now(fuso).date()
            inicio = date.fromisoformat(inicio_fixo) if inicio_fixo else fim - timedelta(days=dias - 1)
            if inicio > fim:
                raise ValueError("A data inicial precisa ser anterior ou igual à data final.")
            inventario = {"inicio": inicio.isoformat(), "fim": fim.isoformat(), "meses": [], "paginas_pdf": {}}

        print(f"Período de {inicio} a {fim}, inclusive.", flush=True)
        abrir = webdriver.Edge if navegador == "edge" else webdriver.Chrome
        opcoes = webdriver.EdgeOptions() if navegador == "edge" else webdriver.ChromeOptions()
        if headless:
            opcoes.add_argument("--headless=new")
        with abrir(options=opcoes) as driver:
            driver.set_page_load_timeout(tempo_espera)
            driver.set_script_timeout(100)
            if retomar:
                driver.get(PORTAL)
            else:
                espera = WebDriverWait(driver, tempo_espera)
                for mes in meses_no_intervalo(inicio, fim):
                    inventario["meses"].append(listar_mes(driver, espera, mes, pausa, tempo_captcha))
                _, _, pendentes, paginas = validar_inventario(inventario)

            for indice, (url, tipo) in enumerate(pendentes.items(), start=1):
                print(f"Lendo PDF {indice}/{len(pendentes)}. {url}", flush=True)
                sleep(pausa)
                try:
                    resposta = driver.execute_async_script(LER_PDF, url)
                    if resposta.get("erro"):
                        print(f"Falha em {url}. {resposta['erro']}", file=sys.stderr, flush=True)
                        status = resposta.get("status")
                        if status in {401, 403, 429} or (status == 200 and resposta.get("html")):
                            break
                        continue
                    texto, total_paginas = extrair_texto(resposta["base64"], ocr)
                except WebDriverException as erro:
                    print(f"O navegador interrompeu a leitura de {url}. {erro.msg}", file=sys.stderr)
                    break
                except (ValueError, RuntimeError, OSError) as erro:
                    print(f"Falha em {url}. {erro}", file=sys.stderr)
                    continue
                paginas[url] = total_paginas
                dados.append({
                    "nm_cidade": CIDADE,
                    "nm_tipo": tipo,
                    "nm_url": url,
                    "ds_texto_completo": texto,
                    "dh_data_extracao": datetime.now(fuso).isoformat(timespec="seconds"),
                })

        inventario["paginas_pdf"] = paginas
        salvar_coleta(saida, dados, inventario)
        return verificar(saida)
    except TimeoutException:
        print("Tempo esgotado esperando pelo portal ou pelo CAPTCHA.", file=sys.stderr)
        return 1
    except (
        OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError,
        OverflowError, WebDriverException, pa.ArrowException,
    ) as erro:
        print(f"Coleta interrompida. {erro}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
