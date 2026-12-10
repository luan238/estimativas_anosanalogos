"""Configuração: regiões, culturas, máscaras NASA GLAM e fontes de produtividade.

Cada linha = uma série (país/região/cultura).
- glam_ids: IDs de região da NASA GLAM (ADM). Vários IDs = média ponderada pela área de lavoura.
- mask: máscara de cultura da NASA GLAM (só pixels daquela cultura).
- inicio_mes / n_meses: janela da safra (plantio -> colheita).
- rend: fonte da produtividade oficial usada para calibrar o modelo.
    ("sidra", tabela, codigo_produto, codigo_territorio)  -> IBGE (Brasil)
    ("psd", codigo_commodity, codigo_pais, desloc_ano)    -> USDA PSD (ano-safra = ano_colheita + desloc_ano)
- base: confiabilidade intrínseca da cultura para estimativa por satélite (0-100).
"""

SOJA_SA = "UMD-GLAD-SouthAmerica_2019-2023_soybean-50pp"
MILHO2_SA = "GDA-CropID-SouthAmerica_2025_Corn-2nd-harvest"
MILHO1_SA = "GDA-CropID-SouthAmerica_2025_Corn-1st-harvest"
ALGODAO_SA = "GDA-CropID-SouthAmerica_2025_Cotton"

UF = {  # nome: (id GLAM, código IBGE)
    "Brasil": (28430, "1"), "MT": (4876, "51"), "PR": (4881, "41"), "RS": (4885, "43"),
    "GO": (4874, "52"), "MS": (4877, "50"), "BA": (4871, "29"), "MG": (4878, "31"),
}

BASE = {"Soja": 90, "Milho 2ª safra": 80, "Milho 1ª safra": 70, "Milho": 75, "Algodão": 80,
        "Trigo": 70, "Canola": 75, "Girassol": 70}

SERIES = []


def add(pais, regiao, cultura, glam_ids, mask, inicio_mes, n_meses, rend, nivel_pais="Ótimo"):
    SERIES.append(dict(pais=pais, regiao=regiao, cultura=cultura, glam_ids=glam_ids, mask=mask,
                       inicio_mes=inicio_mes, n_meses=n_meses, rend=rend, nivel_pais=nivel_pais))


# ---------------- Brasil (IBGE/PAM por UF) ----------------
for uf in ["Brasil", "MT", "PR", "RS", "GO", "MS", "BA", "MG"]:
    add("Brasil", uf, "Soja", [UF[uf][0]], SOJA_SA, 9, 8, ("sidra", "1612", "2713", UF[uf][1]))
for uf in ["Brasil", "MT", "PR", "GO", "MS"]:
    add("Brasil", uf, "Milho 2ª safra", [UF[uf][0]], MILHO2_SA, 1, 7, ("sidra", "839", "114254", UF[uf][1]))
for uf in ["Brasil", "RS", "PR"]:
    add("Brasil", uf, "Milho 1ª safra", [UF[uf][0]], MILHO1_SA, 9, 8, ("sidra", "839", "114253", UF[uf][1]))
for uf in ["Brasil", "MT", "BA"]:
    add("Brasil", uf, "Algodão", [UF[uf][0]], ALGODAO_SA, 12, 8, ("sidra", "1612", "2689", UF[uf][1]))

# ---------------- EUA (USDA PSD, nacional) ----------------
add("EUA", "EUA", "Soja", [27258], "USDA-NASS-CDL_2018-2023_soybean-50pp", 4, 7, ("psd", "2222000", "US", 0))
add("EUA", "EUA", "Milho", [27258], "USDA-NASS-CDL_2018-2023_corn-50pp", 4, 7, ("psd", "0440000", "US", 0))
add("EUA", "EUA", "Trigo", [27258], "USDA-NASS-CDL_2018-2023_winterwheat-50pp", 9, 11, ("psd", "0410000", "US", 0))
add("EUA", "EUA", "Algodão", [27258], "USDA-NASS-CDL_2018-2023_cotton-50pp", 4, 8, ("psd", "2631000", "US", 0))

# ---------------- Argentina ----------------
add("Argentina", "Argentina", "Soja", [28428], SOJA_SA, 11, 7, ("psd", "2222000", "AR", -1), "Bom")
add("Argentina", "Argentina", "Milho", [28428], "GDA-CropID-SouthAmerica_2025_Corn", 9, 9, ("psd", "0440000", "AR", -1), "Bom")
add("Argentina", "Argentina", "Trigo", [28428], "GDA-CropID-Argentina_2020_WinterGrains", 5, 8, ("psd", "0410000", "AR", 0), "Bom")

# ---------------- Canadá ----------------
add("Canadá", "Canadá", "Canola", [28437], "AAFC-STB_2019-2023_rapeseed-50pp", 4, 7, ("psd", "2226000", "CA", 0), "Bom")
add("Canadá", "Canadá", "Trigo", [28437], "AAFC-STB_2019-2023_springwheat-50pp", 4, 6, ("psd", "0410000", "CA", 0), "Bom")
add("Canadá", "Canadá", "Soja", [28437], "AAFC-STB_2019-2023_soybean-50pp", 5, 6, ("psd", "2222000", "CA", 0), "Bom")
add("Canadá", "Canadá", "Milho", [28437], "AAFC-STB_2019-2023_corn-50pp", 4, 7, ("psd", "0440000", "CA", 0), "Bom")

# ---------------- Paraguai / Uruguai ----------------
add("Paraguai", "Paraguai", "Soja", [28433], SOJA_SA, 9, 7, ("psd", "2222000", "PA", -1), "Médio")
add("Paraguai", "Paraguai", "Milho", [28433], "USDA-ASRC-Paraguay_2021-2022_corn", 1, 7, ("psd", "0440000", "PA", -1), "Médio")
add("Uruguai", "Uruguai", "Soja", [28435], SOJA_SA, 11, 7, ("psd", "2222000", "UY", -1), "Médio")

# ---------------- União Europeia (França, Alemanha, Romênia, Polônia) ----------------
UE = [28548, 28549, 28560, 28543]
add("União Europeia", "UE (FR+DE+RO+PL)", "Trigo", UE, "EC-JRC-EU-CropMap_2018_wheat", 10, 10, ("psd", "0410000", "E4", 0), "Médio")
add("União Europeia", "UE (FR+DE+RO+PL)", "Milho", UE, "EC-JRC-EU-CropMap_2018_corn", 4, 7, ("psd", "0440000", "E4", 0), "Médio")
add("União Europeia", "UE (FR+DE+RO+PL)", "Canola", UE, "EC-JRC-EU-CropMap_2018_rapeseed", 9, 11, ("psd", "2226000", "E4", 0), "Médio")

# ---------------- Ucrânia ----------------
add("Ucrânia", "Ucrânia", "Milho", [28561], "USDA-ASRC-Ukraine_2020_corn", 4, 7, ("psd", "0440000", "UP", 0), "Médio")
add("Ucrânia", "Ucrânia", "Trigo", [28561], "GDA-CropID-Ukraine_2022_SmallGrainsWinter", 9, 11, ("psd", "0410000", "UP", 0), "Médio")
add("Ucrânia", "Ucrânia", "Girassol", [28561], "GDA-CropID-Ukraine_2022_Sunflower", 4, 7, ("psd", "2224000", "UP", 0), "Médio")
add("Ucrânia", "Ucrânia", "Soja", [28561], "USDA-ASRC-Ukraine_2017_soybean", 5, 6, ("psd", "2222000", "UP", 0), "Médio")

# ---------------- Austrália ----------------
add("Austrália", "Austrália", "Trigo", [28633], "ESA-WorldCover_2020_crops", 5, 8, ("psd", "0410000", "AS", 0), "Médio")
add("Austrália", "Austrália", "Canola", [28633], "GDA-CropID-Australia_2025_Rapeseed", 5, 7, ("psd", "2226000", "AS", 0), "Médio")
add("Austrália", "Austrália", "Algodão", [28633], "GDA-CropID-Australia_2023_Cotton", 10, 7, ("psd", "2631000", "AS", -1), "Médio")
