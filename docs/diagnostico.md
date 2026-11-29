# Análise de Viabilidade de Scraping (Fortaleza-CE e Macapá-AP)

## 1. Objetivo
Avaliar a viabilidade técnica de extração automatizada dos Diários Oficiais dos municípios de **Fortaleza (CE)** e **Macapá (AP)**, identificando a presença de APIs públicas, mecanismos de proteção anti-bot (WAF/CAPTCHA).

---

## 2. Metodologia e Verificações Executadas

Para classificar cada portal foi aplicado um pipeline de triagem em quatro etapas:

1. **Verificação de APIs Públicas e Documentação Oficial:** Busca por documentação Swagger/OpenAPI, portais de Dados Abertos municipais e integração com agregadores públicos.
2. **Inspeção de Tráfego de Rede (DevTools / Fetch & XHR):** Monitoramento das requisições assíncronas disparadas ao aplicar filtros de busca nos portais.
3. **Teste de Requisição HTTP Direta (`requests`):** Envio de requisições `GET` e `POST` simulando cabeçalhos e assinaturas TLS de navegadores reais para testar a aceitação de tráfego externo.
4. **Análise de Renderização (Servidor vs. Cliente):** Comparação entre o HTML bruto retornado pela requisição HTTP inicial e o a página renderizada após execução de JavaScript.

---

## 3. Diagnóstico: Fortaleza (CE) — Código IBGE `2304400`

* **URL Alvo:** `https://diariooficial.fortaleza.ce.gov.br/`
* **Disponibilidade de Documentação de API:** **Inexistente.** O portal não disponibiliza documentação pública de API nem conjunto de dados aberto dedicado no Portal de Dados Abertos de Fortaleza (`dados.fortaleza.ce.gov.br`).
* **Verificação de Fetch/XHR e Tentativa de Consumo Direto:**
  * Ao inspecionar a aba *Network* (Fetch/XHR), identificou-se que o front-end consome um endpoint interno (`POST /api/search`) enviando um payload JSON (`ano`, `mes`, `nrDom`, `conteudo`, `captcha`, `page`, `pageSize`).
  * Contudo, **não há uma API de busca aberta utilizável externamente**: tentativas de requisição direta via `requests` resultaram em *Soft Block* (retorno de HTML institucional genérico com status `200 OK` ou corpo vazio com erro de decodificação JSON).
  * A análise dos cookies de sessão (`TSPD_101`, `TSPD_101_DID`, `TSb51f6721077`) confirmou a presença do Web Application firewall.
* **Decisão Arquitetural:** Adoção de **Selenium** (automação via navegador real) para acionar o download direto dos arquivos `.pdf` na sessão autenticada.

---

## 4. Diagnóstico: Macapá (AP) — Código IBGE `1600303`

* **URL Alvo:** `https://macapa.ap.gov.br/diarios-oficiais/`
* **Disponibilidade de Documentação de API:** **Inexistente.** A Prefeitura de Macapá não oferece documentação de API pública nem endpoints REST dedicados para consulta estruturada dos diários oficiais.
* **Teste de Requisição HTTP Direta (`requests` + `BeautifulSoup`):**
  * O HTML inicial traz a tabela do mês corrente com links diretos para os PDFs.
  * As abas de ano e mês enviam consultas Livewire e recebem o HTML da tabela atualizada. A consulta com `requests.Session` funcionou usando a sessão e o estado fornecidos pelo formulário público.
* **Decisão Arquitetural:** Extração via **`requests` + `BeautifulSoup`**, com conferência entre a lista do componente e as linhas da tabela.

---

## 5. Quadro Resumo das Decisões Técnicas

| Critério | Fortaleza (CE) | Macapá (AP) |
| :--- | :--- | :--- |
| **Documentação Pública de API** | Não possui | Não possui |
| **Proteção Anti-Bot / WAF** | SIM | NÃO |
| **Robots.txt** | NÃO | NÃO |
| **Acesso via API Interna (`Fetch/XHR`)** | Bloqueado para requisições externas | Consultas públicas por ano e mês via Livewire |
| **Ferramenta Definida para Extração** | **Selenium** | **`requests` + `BeautifulSoup`** |
