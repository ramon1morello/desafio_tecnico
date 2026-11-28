# Análise de Viabilidade de Scraping (Fortaleza-CE e Macapá-AP)

## 1. Objetivo
Avaliar a viabilidade técnica de extração automatizada dos Diários Oficiais dos municípios de **Fortaleza (CE)** e **Macapá (AP)**, identificando a presença de APIs públicas, mecanismos de proteção anti-bot (WAF/CAPTCHA).

---

## 2. Metodologia e Verificações Executadas

Para classificar cada portal foi aplicado um pipeline de triagem em quatro etapas:

1. **Verificação de APIs Públicas e Documentação Oficial:** Busca por documentação Swagger/OpenAPI, portais de Dados Abertos municipais e integração com agregadores públicos.
2. **Inspeção de Tráfego de Rede (DevTools / Fetch & XHR):** Monitoramento das requisições assíncronas disparadas ao aplicar filtros de busca nos portais.
3. **Teste de Requisição HTTP Direta (`requests`):** Envio de requisições `GET` e `POST` simulando cabeçalhos e assinaturas TLS de navegadores reais para testar a aceitação de tráfego externo.
4. **Análise de Renderização (SSR vs. CSR):** Comparação entre o HTML bruto retornado pela requisição HTTP inicial e o DOM renderizado após execução de JavaScript.

---

## 3. Diagnóstico: Fortaleza (CE) — Código IBGE `2304400`

* **URL Alvo:** `https://diariooficial.fortaleza.ce.gov.br/`
* **Disponibilidade de Documentação de API:** **Inexistente.** O portal não disponibiliza documentação pública de API (Swagger/OpenAPI) nem conjunto de dados aberto dedicado no Portal de Dados Abertos de Fortaleza (`dados.fortaleza.ce.gov.br`).
* **Verificação de Fetch/XHR e Tentativa de Consumo Direto:**
  * Ao inspecionar a aba *Network* (Fetch/XHR), identificou-se que o front-end consome um endpoint interno (`POST /api/search`) enviando um payload JSON (`ano`, `mes`, `nrDom`, `conteudo`, `captcha`, `page`, `pageSize`).
  * Contudo, **não há uma API de busca aberta utilizável externamente**: tentativas de requisição direta via `requests` e `curl_cffi` resultaram em *Soft Block* (retorno de HTML institucional genérico com status `200 OK` ou corpo vazio com erro de decodificação JSON).
  * A análise dos cookies de sessão (`TSPD_101`, `TSPD_101_DID`, `TSb51f6721077`) confirmou a presença do firewall **F5 BIG-IP ASM**, que exige a execução de um desafio JavaScript invisível no navegador para vincular a sessão criptografada antes de liberar o acesso aos dados.
* **Verificação no Agregador "Querido Diário" (Open Knowledge Brasil):**
  * Foi consultada a documentação e a API pública do projeto **Querido Diário** (`docs.queridodiario.ok.org.br` / `api.queridodiario.ok.org.br`).
  * Constatou-se que **Fortaleza não possui cobertura de dados ativos** na base do agregador. Conforme documentado nas issues oficiais do repositório (`okfn-brasil/querido-diario`), a extração automatizada via raspadores HTTP tradicionais (Scrapy) tornou-se inviável para Fortaleza devido à implementação de CAPTCHA e bloqueios anti-bot no portal da Prefeitura.
* **Decisão Arquitetural:** Adoção obrigatória de **Selenium** (automação via navegador real) para resolver o desafio inicial do F5 BIG-IP e acionar o download direto dos arquivos `.pdf` na sessão autenticada.

---

## 4. Diagnóstico: Macapá (AP) — Código IBGE `1600303`

* **URL Alvo:** `https://macapa.ap.gov.br/diarios-oficiais/`
* **Disponibilidade de Documentação de API:** **Inexistente.** A Prefeitura de Macapá não oferece documentação de API pública nem endpoints REST dedicados para consulta estruturada dos diários oficiais (embora o portal utilize WordPress, não há documentação ou feed aberto oficial para os diários).
* **Verificação no Agregador "Querido Diário":**
  * Embora exista um raspador histórico mapeado no projeto (`ap_macapa`), o acervo público indexado está desatualizado (parado em janeiro de 2025), sem cobertura para as edições de 2026.
* **Teste de Requisição HTTP Direta (`requests` + `BeautifulSoup`):**
  * Ao contrário de Fortaleza, o portal de Macapá opera em arquitetura WordPress com renderização no lado do servidor (SSR) e **sem bloqueio WAF/F5 ou desafio JavaScript**.
  * A requisição `GET` simples retornou `Status HTTP: 200` com `242.623` caracteres de HTML bruto, expondo **19 links diretos** para arquivos `.pdf` logo na primeira página (padrão: `https://macapa.ap.gov.br/portal/wp-content/uploads/AAAA/MM/Diario-Oficial-XXXX-DD.MM.AAAA.pdf`).
* **Decisão Arquitetural:** Extração leve e direta via **`requests` + `BeautifulSoup`**, dispensando o uso de Selenium ou Playwright.

---

## 5. Quadro Resumo das Decisões Técnicas

| Critério | Fortaleza (CE) | Macapá (AP) |
| :--- | :--- | :--- |
| **Documentação Pública de API** | Não possui | Não possui |
| **Cobertura Atualizada no Querido Diário** | Não (inviabilizado por CAPTCHA/WAF) | Não (acervo parado em jan/2025) |
| **Proteção Anti-Bot / WAF** | F5 BIG-IP (`TSPD_101`) + desafio JS | Nenhuma (acesso HTTP direto) |
| **Acesso via API Interna (`Fetch/XHR`)** | Bloqueado para requisições externas | Não aplicável (links diretos no HTML) |
| **Ferramenta Definida para Extração** | **Selenium** | **`requests` + `BeautifulSoup`** |