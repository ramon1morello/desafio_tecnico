# desafio_tecnico
Desafio técnico para vaga Engenheiro de Dados Jr, empresa SIGALEI

## Como executar e configurar os scripts

Abra o terminal na raiz do repositório com Python 3.12 e Edge instalados.

```powershell
python -m pip install -r requirements.txt
python src/coletar_fortaleza.py
python src/verificar_fortaleza.py
```

- [src/coletar_fortaleza.py](src/coletar_fortaleza.py) grava a coleta em `output/fortaleza.parquet`. Edite as opções no início de `main()`, no fim do arquivo. O padrão de `dias = 60` cobre os **últimos 60 dias corridos**, incluindo hoje, fins de semana e feriados no fuso de Fortaleza. Para reproduzir a coleta entregue, use `inicio_fixo = "2026-09-30"` e `fim_fixo = "2026-11-28"`.
- [src/verificar_fortaleza.py](src/verificar_fortaleza.py) valida o Parquet já gravado. Se mudar `saida` no coletor, ajuste `arquivo` em `main()` do verificador para apontar para o mesmo caminho.
- [src/diagnostico.py](src/diagnostico.py) consulta os portais listados em `ALVOS`. Para executar apenas o diagnóstico, rode `python src/diagnostico.py`.

Na `main()` do coletor, use `navegador = "chrome"` para usar Chrome. Se a leitura dos PDFs for interrompida, `retomar = True` aproveita o inventário e os textos já gravados. Para páginas digitalizadas, `ocr = True` usa Tesseract com o idioma `por` instalado.

## Coleta de Fortaleza

Se o portal pedir CAPTCHA na primeira página de um mês, digite o código na janela do navegador e clique em **Listar / Pesquisar**.

Para executar sem intervenção humana, a alternativa é solicitar à Prefeitura uma exportação em lote ou um acesso autorizado para automação. A orientação oficial consultada aponta a busca no próprio portal. [Orientação da Prefeitura](https://transparencia-cdn.sefin.fortaleza.ce.gov.br/CMAI/DECISOES/Decis%C3%A3o%20n%C2%B0%2032%20CMAI.pdf) · [e-SIC de Fortaleza](https://acessoainformacao.fortaleza.ce.gov.br/)

O Selenium seleciona ano e mês no portal, lê os resultados exibidos e confere o total da paginação. Lê um PDF por vez em memória, com pausas entre as requisições. O [Parquet](output/fortaleza.parquet) comprime o texto e oferece visualização em tabela, com as colunas `nm_cidade`, `nm_tipo`, `nm_url`, `ds_texto_completo` e `dh_data_extracao`. A data de extração segue ISO 8601 com o deslocamento `-03:00`.

Se dois PDFs têm o mesmo texto em cada página após normalizar espaços, o coletor guarda a primeira ocorrência e remove a cópia antes de salvar. Os metadados do Parquet registram as URLs esperadas, o número e a data das edições, as contagens de páginas e a correspondência entre cada URL removida e a mantida.

O verificador confere o inventário, as correspondências das cópias removidas e a contagem de páginas. Retorna código `1` para edições ausentes, duplicatas no Parquet ou texto vazio ou possivelmente ilegível. A completude é relativa ao índice do portal e a legibilidade é avaliada por heurística. Se o site mudar, os seletores dos filtros e da paginação são os pontos mais sensíveis.

De **30/09/2026 a 28/11/2026**, o portal listou 41 URLs. O Parquet contém 39 registros após remover uma cópia da edição 18.434 e outra da edição 18.438.

## Mapeamento do Campo `tipo`

O esquema unificado do projeto padroniza as edições dos diários oficiais em três categorias: `normal`, `extra` e `suplemento`. Como os portais de origem não fornecem um campo estruturado com essa taxonomia, a classificação é feita por análise léxica sobre o título da edição e o nome do arquivo PDF:

| Tipo Padronizado | Regra de Mapeamento | Exemplos nas Fontes Originais |
| :--- | :--- | :--- |
| **`normal`** | Edições ordinárias identificadas apenas pelo número sequencial e data, sem termos qualificadores. | • Fortaleza: `DOM nº 18.450`<br>• Macapá: `Diario-Oficial-5423-27.11.2026.pdf` |
| **`extra`** | Registros que contêm os radicais `extra` ou `extraordinária` no título da publicação ou na URL do arquivo. | • Fortaleza: `Edição Extra - DOM nº 18.450`<br>• Macapá: `Diário Oficial nº 5410 - Edição Extra` |
| **`suplemento`** | Registros que contêm o radical `suplement` (`Suplemento`, `Edição Suplementar`) no título ou na URL do arquivo. | • Fortaleza: `Suplemento ao DOM nº 18.450`<br>• Macapá: `Suplemento - Diário Oficial nº 5410` |

Em Fortaleza, o coletor procura `extra` como palavra ou no começo de `extraordinária`. Quando o título e o nome do PDF não indicam o tipo, os sufixos `E` e `S` no número do Diário correspondem a extra e suplemento.
