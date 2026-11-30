import requests
from bs4 import BeautifulSoup

# Define os portais que serao consultados durante o diagnostico.
ALVOS = {
    "Macapá (AP)": {
        "url": "https://macapa.ap.gov.br/diarios-oficiais/"
    },
    "Fortaleza (CE)": {
        "url": "https://diariooficial.fortaleza.ce.gov.br/"
    }
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9"
}


def diagnosticar_portal(nome: str, url: str) -> None:
    # Busca links de PDFs no HTML e detecta cookies associados a WAF.
    print(f"DIAGNÓSTICO: {nome}")
    print(f"URL: {url}")

    try:
        # Requisição GET, salve os cookies, verifique se há bloqueio de bot (WAF)
        resp = requests.get(url, headers=HEADERS, timeout=30)
        cookies_recebidos = list(resp.cookies.get_dict().keys())
        waf = any(c.startswith(("TSPD_", "TS")) for c in cookies_recebidos)

        # Análise o conteúdo HTML retornado e extrai os links de PDF.
        soup = BeautifulSoup(resp.text, "html.parser")
        links_pdf = [
            a["href"] for a in soup.find_all("a", href=True)
            if ".pdf" in a["href"].lower()
        ]

        return links_pdf, waf

    except Exception as e:
        print(f"Erro de conexão/bloqueio ao testar {nome}: {e}")


# Percorre os portais configurados e executa o diagnostico de cada um.
for municipio, info in ALVOS.items():
    print("=" * 65)
    links = []
    waf = []
    links, waf = diagnosticar_portal(municipio, info["url"])

    # Verifica se ha links PDF para exibir uma pequena amostra.
    if links:
        print("Amostra de links diretos:")
        for link in links:
            print(f"  -> {link}")

    # Análise automática do método
    if len(links) > 0 and not waf:
        veredito = "VIÁVEL VIA REQUESTS + BEAUTIFULSOUP (HTML Estático/SSR)"
    elif waf or len(links) == 0:
        veredito = "REQUER SELENIUM / PLAYWRIGHT (Site dinâmico ou bloqueio WAF/JS)"
    else:
        veredito = "ANÁLISE MANUAL NECESSÁRIA"

    print(f"\n>>> RESULTADO: {veredito}")


