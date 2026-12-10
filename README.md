# estimativas_anosanalogos

Estimativa de produtividade por satélite e **anos análogos**, atualizada toda semana pelo GitHub Actions.
O repositório **só gera tabelas** (CSV). Os painéis são montados no Gaio.

## Como funciona
1. **NDVI da NASA GLAM** (VIIRS, composições de 8 dias desde 2018), já recortado só nos pixels de cada cultura (máscaras oficiais USDA/NASA/JRC/AAFC).
2. **Produtividade oficial** para calibrar o modelo: IBGE/PAM por UF (Brasil) e USDA PSD (demais países).
3. Para a safra atual, a curva de NDVI até hoje é comparada com a de cada safra passada **na mesma janela do ciclo**:
   - **Regressão**: vigor médio × razão produtividade/tendência, validada deixando um ano de fora (gera o erro histórico).
   - **Anos análogos**: as 3 safras com a curva mais parecida (menor RMSE), ponderadas pela semelhança.
   - **Estimativa final** = média das duas. Antes de 20% do ciclo, usa a tendência histórica.
4. **Confiança** (0–100 e Alta/Média/Baixa) com o motivo escrito: fase do ciclo, nuvens, erro histórico, nº de safras, vigor fora do histórico, região agregada e cultura.

Cobertura: Brasil (BR, MT, PR, RS, GO, MS, BA, MG), EUA, Argentina, Canadá, Paraguai, Uruguai, União Europeia (FR+DE+RO+PL), Ucrânia e Austrália.
Culturas: soja, milho (1ª e 2ª safra no Brasil), algodão, trigo, canola e girassol, conforme o país.

## Tabelas para o Gaio
Endereço base: `https://raw.githubusercontent.com/luan238/estimativas_anosanalogos/main/dados/`

| Arquivo | Uma linha por | Uso no painel |
|---|---|---|
| `estimativas.csv` | país × região × cultura (safra atual) | Cards: estimativa, variação, semáforo e motivo |
| `estimativas_historico.csv` | idem × data de referência | Evolução da estimativa semana a semana |
| `anos_analogos.csv` | série × safra passada (ordenada por semelhança) | Ranking dos anos análogos |
| `ndvi_series.csv` | série × safra × dia do ciclo | Gráfico safra atual × análogos × média |
| `rendimento_historico.csv` | série × ano de colheita | Série histórica oficial |
| `status.json` | — | Data da última atualização e séries com erro |

Todas são CSV UTF-8, separador vírgula, ponto decimal, datas `AAAA-MM-DD`, produtividade em **t/ha**.
As chaves de ligação entre as tabelas são `pais`, `regiao`, `cultura` e `safra`.

### Importar no Gaio (Python)
```python
import pandas as pd
BASE = "https://raw.githubusercontent.com/luan238/estimativas_anosanalogos/main/dados/"
tabelas = {n: pd.read_csv(BASE + n + ".csv") for n in
           ["estimativas", "estimativas_historico", "anos_analogos", "ndvi_series", "rendimento_historico"]}
```

## Colunas principais de `estimativas.csv`
`safra`, `ano_colheita`, `safra_encerrada`, `data_ref`, `pct_ciclo`, `ndvi_atual`, `anomalia_vs_media`,
`rend_tendencia`, `rend_est_regressao`, `rend_est_analogos`, `rend_estimado`, `var_vs_tendencia_pct`,
`rend_safra_anterior`, `var_vs_safra_anterior_pct`, `rend_referencia_oficial` (IBGE quando já publicado; nos demais países é o número atual do USDA, que pode ser projeção),
`erro_historico_pct`, `n_safras_calibracao`, `confianca_score`, `confianca`, `motivo_confianca`, `analogo_1`.

## Configuração
- Regiões, culturas e máscaras: `src/config.py`.
- Secret opcional `USDA_API_KEY` (gratuita em https://api.data.gov/signup/). Sem ela, usa a `DEMO_KEY`, que tem limite baixo.
- Rodar manualmente: aba **Actions → Atualizar estimativas → Run workflow**.

## Limitações
- O satélite VIIRS começa em 2018, então são poucas safras para calibrar (6 a 8). A confiança reflete isso.
- Estados dos EUA e províncias da Argentina ficam para uma próxima fase (exigem a chave do NASS e os dados do MAGyP).
