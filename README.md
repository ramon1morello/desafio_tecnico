# desafio_tecnico
Desafio técnico para vaga Engenheiro de Dados Jr, empresa SIGALEI

## Coletores

### Coletor de Macapá

- O HTML inicial traz a tabela do mês atual e para os outros meses, `requests` simula os cliques nas abas fazendo chamadas diretas ao servidor para buscar os dados. 
- O BeautifulSoup lê as linhas e links, e o coletor confere a contagem da tabela com a lista retornada.
- Mudanças nas abas ou na tabela afetam a coleta, e será necessário ajustar o script.
- Para coletar o texto dos diários é necessário usar OCR para páginas digitalizadas.


### Coletor de Fortaleza

- O Selenium preenche os filtros e percorre a paginação, conferindo o total exibido.
- Use `navegador = "chrome"` se deseja trocar de navegador, atualmente está definido o `edge`.
- Se o portal pedir CAPTCHA na primeira página de um mês, é necessário que o usuário digite o código e clique em **Listar / Pesquisar**.
- Para executar sem intervenção humana, a alternativa é solicitar à Prefeitura um acesso autorizado para automação. 


### Dados e verificação

- Os coletores leem um PDF por vez em memória, com pausas entre as requisições, o Parquet comprime o texto e permite visualização em tabela.
- As colunas são `nm_cidade`, `nm_tipo`, `nm_url`, `ds_texto_completo` e `dh_data_extracao`, com data de extração em ISO 8601.
- Se dois PDFs têm o mesmo texto em cada página após normalizar espaços, o coletor guarda a primeira ocorrência e remove a cópia antes de salvar.
- Os metadados do Parquet registram as URLs esperadas, o número e a data das edições, as contagens de páginas e a correspondência entre cada URL removida e a mantida.


### Mapeamento do Campo `nm_tipo`

Os coletores classificam as edições pelo título e pelo nome do PDF.

- Fortaleza classifica como **`Normal (ou Padrão)`** ou **`Suplemento`**, os suplemento estão identificados com um **`s`** à direita do **NÚMERO DO DIÁRIO**
- Macapá classifica como **`Normal (ou Ordinária)`** ou **`Extraordinária (ou Extra)`**, os extra estão identificados com uma letra redigida em ordem alfabética (A: para o primeiro extra do dia, B: para o segundo extra do dia, e assim sucessivamente), à direita do **NÚMERO DO DIÁRIO**

## Configuração e execução

### Definição do período a ser extraído
- Edite o trecho `main()` no fim de cada coletor. 
    - `dias = 60` cobre os últimos 60 dias corridos, incluindo hoje, fins de semana e feriados no fuso local.
    - Para período específico, use `inicio_fixo = "2026-09-30"` e `fim_fixo = "2026-11-28"`.

### Recuperação de processamento
- Para retomar a leitura dos PDFs, use `retomar = True`. Em Macapá, a retomada com OCR também reprocessa edições com texto vazio.

### Arquivos de saída
- As saídas são `output/fortaleza.parquet` e `output/macapa.parquet`. 
- Se alterar `saida` em um coletor, ajuste `arquivo` na `main()` do verificador correspondente.
- Para diagnosticar os portais listados em `ALVOS`, rode `python src/diagnostico.py`.

### Ambiente virtual e execução
- Crie um ambiente virtual e instale os requisitos
```python
python -m venv .venv
```
```python
.\.venv\Scripts\Activate
```
```python
pip install -r requirements.txt
```

- Para extrair os diários oficiais de Fortaleza, utilize:
```python
python src/coletar_fortaleza.py
```
- Para extrair os diários oficiais de Macapá, utilize:
```python
python src/coletar_macapa.py
```
