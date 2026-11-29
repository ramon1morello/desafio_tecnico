# desafio_tecnico
Desafio técnico para vaga Engenheiro de Dados Jr, empresa SIGALEI

## Como executar e configurar os scripts

Abra o terminal na raiz do repositório com Python 3.12. A coleta de Fortaleza usa Edge por padrão.

```powershell
python -m pip install -r requirements.txt
python src/coletar_fortaleza.py
python src/verificar_fortaleza.py
```

- Edite a `main()` no fim de cada coletor. `dias = 60` cobre os **últimos 60 dias corridos**, incluindo hoje, fins de semana e feriados no fuso local. Para reproduzir o intervalo documentado, use `inicio_fixo = "2026-09-30"` e `fim_fixo = "2026-11-28"`.
- Para retomar a leitura dos PDFs, use `retomar = True`. Em Macapá, a retomada com OCR também reprocessa edições com texto vazio.
- As saídas são `output/fortaleza.parquet` e `output/macapa.parquet`. Se alterar `saida` em um coletor, ajuste `arquivo` na `main()` do verificador correspondente.
- Para diagnosticar os portais listados em `ALVOS`, rode `python src/diagnostico.py`.

## Coleta de Macapá

O HTML inicial traz a tabela do mês atual. Para os outros meses, `requests` usa as consultas públicas das abas do Livewire. O BeautifulSoup lê as linhas e links, e o coletor confere a contagem da tabela com a lista retornada. Mudanças nas abas ou na tabela afetam a coleta. [Diário Oficial de Macapá](https://macapa.ap.gov.br/diarios-oficiais/)

De **30/09/2026 a 28/11/2026**, o índice listou 39 edições, numeradas de 5385 a 5423. O Parquet contém as 39. Após aplicar OCR em 36 edições, o verificador aprovou o arquivo com código `0`.

Macapá usa OCR em português por padrão para páginas digitalizadas. Na raiz, prepare o modelo no cache do projeto e execute os scripts.

```powershell
New-Item -ItemType Directory -Path .cache/tessdata -Force
curl.exe -fL https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/por.traineddata -o .cache/tessdata/por.traineddata
python src/coletar_macapa.py
python src/verificar_macapa.py
```

Em `main()`, `tessdata` permite apontar para outro diretório com o modelo. Em Fortaleza, `ocr = True` usa o modelo `por` da instalação local do Tesseract. [Documentação de OCR do PyMuPDF](https://pymupdf.readthedocs.io/en/latest/ocr/tesseract-language-packs.html)

## Coleta de Fortaleza

O Selenium preenche os filtros e percorre a paginação, conferindo o total exibido. Use `navegador = "chrome"` para trocar de navegador. Se o portal pedir CAPTCHA na primeira página de um mês, digite o código e clique em **Listar / Pesquisar**.

Para executar sem intervenção humana, a alternativa é solicitar à Prefeitura uma exportação em lote ou um acesso autorizado para automação. A orientação oficial consultada aponta a busca no próprio portal. [Orientação da Prefeitura](https://transparencia-cdn.sefin.fortaleza.ce.gov.br/CMAI/DECISOES/Decis%C3%A3o%20n%C2%B0%2032%20CMAI.pdf) · [e-SIC de Fortaleza](https://acessoainformacao.fortaleza.ce.gov.br/)

De **30/09/2026 a 28/11/2026**, o portal listou 41 URLs. O Parquet contém 39 registros após remover uma cópia da edição 18.434 e outra da edição 18.438.

## Dados e verificação

Os coletores leem um PDF por vez em memória, com pausas entre as requisições. O Parquet comprime o texto e permite visualização em tabela. As colunas são `nm_cidade`, `nm_tipo`, `nm_url`, `ds_texto_completo` e `dh_data_extracao`, com data de extração em ISO 8601 e fuso `-03:00`.

Se dois PDFs têm o mesmo texto em cada página após normalizar espaços, o coletor guarda a primeira ocorrência e remove a cópia antes de salvar. Os metadados do Parquet registram as URLs esperadas, o número e a data das edições, as contagens de páginas e a correspondência entre cada URL removida e a mantida.

Cada verificador confere o inventário da fonte, as cópias removidas e a contagem de páginas. Retorna código `1` para edições ausentes, duplicatas, texto vazio ou sinais de ilegibilidade. A completude é relativa ao índice consultado e a legibilidade é avaliada por heurística.

## Mapeamento do Campo `tipo`

Os coletores classificam as edições pelo título e pelo nome do PDF.

| Tipo | Regra | Exemplo |
| :--- | :--- | :--- |
| **`normal`** | Edição sem marcador de tipo. | `Diario-Oficial-5423-27.11.2026.pdf` |
| **`extra`** | Palavra `extra` ou radical `extraordin`. | `Edição Extra` |
| **`suplemento`** | Radical `suplement`. | `Edição Suplementar` |

Em Fortaleza, os sufixos `E` e `S` no número também indicam extra e suplemento quando faltam marcadores no título e no nome do PDF.
