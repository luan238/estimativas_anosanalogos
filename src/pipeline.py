"""Gera as tabelas de estimativa de safra por satélite e anos análogos (para o Gaio).

Fontes: NASA GLAM (NDVI VIIRS 8 dias só nas lavouras), IBGE SIDRA (Brasil) e USDA PSD (demais países).
Saída: CSVs em dados/ (ver README).
"""
import io, json, os, sys, time, urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone

import warnings
import numpy as np
warnings.filterwarnings("ignore", category=RuntimeWarning)
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from config import SERIES, BASE  # noqa: E402

RAIZ = os.path.join(os.path.dirname(__file__), "..")
DADOS = os.path.join(RAIZ, "dados")
CACHE = os.path.join(RAIZ, "cache")
GLAM = "https://glam1.gsfc.nasa.gov/api/gettbl/v4"
PSD = "https://api.fas.usda.gov/api/psd/commodity/{c}/country/all/year/{y}"
USDA_KEY = os.environ.get("USDA_API_KEY") or "DEMO_KEY"
PASSO = 8          # dias entre composições VIIRS
HOJE = date.today()


def get(url, tentativas=3, espera=5):
    for i in range(tentativas):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "estimativas-anosanalogos"}), timeout=120) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            if i == tentativas - 1:
                raise
            print(f"  tentativa {i + 1} falhou ({e}); repetindo", flush=True)
            time.sleep(espera * (i + 1))


# ---------------------------------------------------------------- NDVI (NASA GLAM)
def glam(id_, mask):
    q = urllib.parse.urlencode(dict(sat="VJ1", version="v17.1", layer="NDVI", mask=mask, shape="ADM", ids=id_,
                                    ts_type="seasonal", start_month=1, num_months=12, format="csv"))
    txt = get(f"{GLAM}?{q}")
    linhas = txt.splitlines()
    if not any(l.startswith("ORDINAL DATE") for l in linhas):
        raise RuntimeError(f"GLAM sem dados ({mask}, {id_}): {txt[:150]}")
    maxc = next(float(l.split(",")[1]) for l in linhas if l.startswith("MAX SAMPLE COUNT"))
    ini = next(i for i, l in enumerate(linhas) if l.startswith("ORDINAL DATE"))
    df = pd.read_csv(io.StringIO("\n".join(linhas[ini:])))
    df = pd.DataFrame({"data": pd.to_datetime(df["START DATE"]),
                       "ndvi": pd.to_numeric(df["SAMPLE VALUE"], errors="coerce"),
                       "n": pd.to_numeric(df["SAMPLE COUNT"], errors="coerce").fillna(0)})
    df["max"] = maxc
    return df


def ndvi_serie(s):
    """NDVI da série (média ponderada pela área quando há várias regiões)."""
    partes = []
    for id_ in s["glam_ids"]:
        d = glam(id_, s["mask"])
        d["peso"] = d["max"]
        partes.append(d)
    d = pd.concat(partes)
    d["nd_p"] = d["ndvi"] * d["peso"]
    d.loc[d["ndvi"].isna(), "nd_p"] = np.nan
    d["peso_ok"] = np.where(d["ndvi"].notna(), d["peso"], 0)
    g = d.groupby("data").agg(nd_p=("nd_p", "sum"), peso_ok=("peso_ok", "sum"), n=("n", "sum"), mx=("max", "sum"))
    g["ndvi"] = g["nd_p"] / g["peso_ok"].replace(0, np.nan)
    g["valido"] = (g["n"] / g["mx"]).clip(0, 1)  # fração da lavoura vista sem nuvem
    return g[["ndvi", "valido"]].reset_index()


def add_meses(d, m):
    y, mm = divmod(d.month - 1 + m, 12)
    return date(d.year + y, mm + 1, 1)


def safras(s, nd):
    """Recorta o NDVI por safra e interpola numa grade de 8 em 8 dias desde o início do plantio."""
    out = {}
    anos = range(nd["data"].dt.year.min() - 1, HOJE.year + 1)
    ultimo = nd.loc[nd["ndvi"].notna(), "data"].max().date()
    for y in anos:
        ini = date(y, s["inicio_mes"], 1)
        fim = add_meses(ini, s["n_meses"])
        if ini > ultimo:
            continue
        sub = nd[(nd["data"].dt.date >= ini) & (nd["data"].dt.date < fim) & nd["ndvi"].notna()]
        if len(sub) < 3:
            continue
        dia = np.array([(x.date() - ini).days for x in sub["data"]])
        dur = (fim - ini).days
        dmax = min(dia.max(), dur)
        grade = np.arange(0, dmax + 1, PASSO)
        grade = grade[grade >= dia.min()]
        if len(grade) < 3:
            continue
        completa = fim <= ultimo + timedelta(days=PASSO)
        ano_col = (fim - timedelta(days=1)).year
        rot = f"{y}/{str(ano_col)[2:]}" if ano_col != y else str(y)
        out[y] = dict(safra=rot, ano_colheita=ano_col, inicio=ini, dur=dur, completa=completa,
                      dia=grade, ndvi=np.interp(grade, dia, sub["ndvi"].values),
                      valido=np.interp(grade, dia, sub["valido"].values), cobertura=len(sub) / max(1, dur / PASSO))
    return out


# ---------------------------------------------------------------- Produtividade oficial
_SIDRA = {}
_PSD = None


def sidra(tab, prod, terr):
    chave = (tab, prod)
    if chave not in _SIDRA:
        url = (f"https://apisidra.ibge.gov.br/values/t/{tab}/n1/all/n3/all/v/112/p/all/c81/{prod}")
        js = json.loads(get(url))[1:]
        _SIDRA[chave] = pd.DataFrame([dict(terr=x["D1C"], ano=int(x["D3C"]),
                                           v=pd.to_numeric(x["V"], errors="coerce")) for x in js])
    d = _SIDRA[chave]
    d = d[(d["terr"] == terr) & d["v"].notna() & (d["v"] > 0)]
    return {int(a): v / 1000 for a, v in zip(d["ano"], d["v"])}  # kg/ha -> t/ha


def psd_carregar(comms, anos):
    """Cache em cache/cache_psd.csv; só baixa anos que faltam ou os 3 últimos (podem ser revisados)."""
    global _PSD
    os.makedirs(CACHE, exist_ok=True)
    arq = os.path.join(CACHE, "cache_psd.csv")
    cache = pd.read_csv(arq, dtype={"commodity": str, "pais": str}) if os.path.exists(arq) else \
        pd.DataFrame(columns=["commodity", "pais", "ano", "rend"])
    novos = []
    for c in comms:
        tem = set(cache.loc[cache["commodity"] == c, "ano"].astype(int))
        for y in anos:
            if y in tem and y < HOJE.year - 2:
                continue
            try:
                js = json.loads(get(PSD.format(c=c, y=y) + f"?api_key={USDA_KEY}", tentativas=2))
            except Exception as e:  # noqa: BLE001
                print(f"  PSD {c} {y} falhou: {e}", flush=True)
                if "429" in str(e):
                    print("  limite da API USDA atingido; usando o cache existente", flush=True)
                    break
                continue
            for x in js:
                if x.get("attributeId") == 184 and x.get("value"):
                    novos.append(dict(commodity=c, pais=x["countryCode"], ano=int(x["marketYear"]), rend=x["value"]))
            time.sleep(0.3)
    if novos:
        n = pd.DataFrame(novos)
        cache = pd.concat([cache[~cache.set_index(["commodity", "ano"]).index.isin(
            n.set_index(["commodity", "ano"]).index)], n])
        cache.to_csv(arq, index=False)
    cache["ano"] = cache["ano"].astype(int)
    _PSD = cache


def rendimentos(s):
    r = s["rend"]
    if r[0] == "sidra":
        return sidra(r[1], r[2], r[3]), "IBGE/PAM"
    _, c, pais, desl = r
    d = _PSD[(_PSD["commodity"] == c) & (_PSD["pais"] == pais)]
    # ano_colheita = ano-safra PSD - deslocamento
    return {int(a) - desl: float(v) for a, v in zip(d["ano"], d["rend"]) if v and v > 0}, "USDA/PSD"


# ---------------------------------------------------------------- Modelo
def tendencia(rend, ano_alvo):
    anos = sorted(a for a in rend if a < ano_alvo)[-15:]
    if len(anos) < 4:
        return None
    b, a = np.polyfit(anos, [rend[x] for x in anos], 1)
    return lambda ano: a + b * ano


def analisar(s):
    nd = ndvi_serie(s)
    sf = safras(s, nd)
    if not sf:
        raise RuntimeError("sem safras com NDVI")
    atual_y = max(sf)
    at = sf[atual_y]
    d_lim = at["dia"].max()
    rend_all, fonte = rendimentos(s)
    rend_off = {a: v for a, v in rend_all.items() if a != at["ano_colheita"]}
    tend = tendencia(rend_off, at["ano_colheita"])

    # média histórica da curva (safras completas anteriores)
    hist = [v for y, v in sf.items() if y != atual_y and v["completa"]]
    grade_tot = np.arange(0, at["dur"] + 1, PASSO)
    media = np.nanmean([np.interp(grade_tot, v["dia"], v["ndvi"], left=np.nan, right=np.nan) for v in hist], axis=0) \
        if hist else np.full(len(grade_tot), np.nan)

    # curvas na mesma janela da safra atual (até o dia já observado)
    janela = at["dia"]
    cur = at["ndvi"]
    cand = []
    for y, v in sf.items():
        if y == atual_y or not v["completa"]:
            continue
        c = np.interp(janela, v["dia"], v["ndvi"], left=np.nan, right=np.nan)
        if np.isnan(c).mean() > 0.3:
            continue
        ok = ~np.isnan(c)
        rmse = float(np.sqrt(np.mean((c[ok] - cur[ok]) ** 2)))
        feat = float(np.nanmean(c))
        yld = rend_off.get(v["ano_colheita"])
        razao = yld / tend(v["ano_colheita"]) if (yld and tend) else None
        cand.append(dict(y=y, safra=v["safra"], ano_colheita=v["ano_colheita"], rmse=rmse, feat=feat, rend=yld, razao=razao))
    feat_cur = float(np.mean(cur))

    # regressão razão-à-tendência ~ vigor médio (com validação deixando um ano de fora)
    tr = [c for c in cand if c["razao"] is not None]
    est_reg, erro = None, None
    if len(tr) >= 4 and tend:
        x = np.array([c["feat"] for c in tr]); yv = np.array([c["razao"] for c in tr])
        b, a = np.polyfit(x, yv, 1)
        est_reg = (a + b * feat_cur) * tend(at["ano_colheita"])
        errs = []
        for i in range(len(tr)):
            m = np.ones(len(tr), bool); m[i] = False
            bb, aa = np.polyfit(x[m], yv[m], 1)
            errs.append(abs((aa + bb * x[i]) - yv[i]) / yv[i])
        erro = float(np.mean(errs) * 100)

    # anos análogos (curva mais parecida)
    cand.sort(key=lambda c: c["rmse"])
    top = cand[:3]
    est_an = None
    com = [c for c in top if c["razao"] is not None]
    if com and tend:
        w = np.array([1 / (c["rmse"] ** 2 + 1e-6) for c in com])
        est_an = float(np.sum(w * [c["razao"] for c in com]) / w.sum()) * tend(at["ano_colheita"])
    ests = [e for e in (est_reg, est_an) if e is not None]
    est = float(np.mean(ests)) if ests else None
    cedo = d_lim / at["dur"] < 0.2
    if cedo and tend:  # pouco sinal no início do ciclo: assume a tendência
        est = tend(at["ano_colheita"])

    # confiança
    prog = min(1.0, d_lim / at["dur"])
    vis = float(np.mean(at["valido"][-3:]))
    fs = [c["feat"] for c in tr]
    fora = bool(fs) and (feat_cur < min(fs) - 0.01 or feat_cur > max(fs) + 0.01)
    fat = {"ciclo": 0.4 + 0.6 * min(1, prog / 0.75), "nuvem": 0.6 + 0.4 * vis,
           "erro": max(0.3, 1 - (erro or 15) / 20), "anos": min(1.0, 0.6 + 0.05 * len(tr)),
           "fora": 0.75 if fora else 1.0, "agregado": 0.85 if len(s["glam_ids"]) > 1 else 1.0}
    score = BASE.get(s["cultura"], 70) * float(np.prod(list(fat.values())))
    nivel = "Alta" if score >= 65 else ("Média" if score >= 40 else "Baixa")
    motivos = []
    if cedo: motivos.append("cedo demais: estimativa = tendência histórica")
    if prog < 0.5: motivos.append(f"safra no início ({prog:.0%} do ciclo)")
    elif prog < 0.75: motivos.append(f"safra em andamento ({prog:.0%} do ciclo)")
    else: motivos.append(f"{prog:.0%} do ciclo observado")
    if vis < 0.6: motivos.append(f"nuvens: só {vis:.0%} da lavoura visível nas últimas 3 semanas")
    if erro is not None: motivos.append(f"erro histórico ±{erro:.1f}%")
    else: motivos.append("histórico insuficiente para calibrar regressão")
    if len(tr) < 6: motivos.append(f"só {len(tr)} safras para calibrar (satélite desde 2018)")
    if fora: motivos.append("vigor atual fora da faixa já observada (seca/excesso atípico)")
    if len(s["glam_ids"]) > 1: motivos.append("região agregada de vários países")
    if BASE.get(s["cultura"], 70) < 80: motivos.append(f"{s['cultura'].lower()} tem sinal de satélite menos preciso")

    chave = dict(pais=s["pais"], regiao=s["regiao"], cultura=s["cultura"])
    ant = rend_off.get(at["ano_colheita"] - 1)
    r_t = tend(at["ano_colheita"]) if tend else None
    est_row = dict(**chave, nivel_pais=s["nivel_pais"], safra=at["safra"], ano_colheita=at["ano_colheita"],
                   safra_encerrada=at["completa"], data_ref=(at["inicio"] + timedelta(days=int(d_lim))).isoformat(),
                   pct_ciclo=round(prog * 100, 1), ndvi_atual=round(float(cur[-1]), 3),
                   ndvi_medio_janela=round(feat_cur, 3),
                   anomalia_vs_media=round(feat_cur - float(np.nanmean(media[:len(cur)])), 3) if hist else None,
                   rend_tendencia=r(r_t), rend_est_regressao=r(est_reg), rend_est_analogos=r(est_an), rend_estimado=r(est),
                   var_vs_tendencia_pct=r((est / r_t - 1) * 100 if est and r_t else None, 1),
                   rend_safra_anterior=r(ant), var_vs_safra_anterior_pct=r((est / ant - 1) * 100 if est and ant else None, 1),
                   rend_referencia_oficial=r(rend_all.get(at["ano_colheita"])),
                   unidade="t/ha", fonte_rendimento=fonte, n_safras_calibracao=len(tr), erro_historico_pct=r(erro, 1),
                   confianca_score=round(score), confianca=nivel, motivo_confianca="; ".join(motivos),
                   analogo_1=top[0]["safra"] if top else None, mascara=s["mask"])
    an_rows = [dict(**chave, safra_atual=at["safra"], rank=i + 1, safra_analoga=c["safra"],
                    rmse_ndvi=round(c["rmse"], 4), similaridade_pct=round(max(0, 1 - c["rmse"] / 0.1) * 100, 1),
                    rend_analogo=r(c["rend"]), razao_vs_tendencia=r(c["razao"], 3)) for i, c in enumerate(cand)]
    nd_rows = []
    for y, v in sf.items():
        for k, dd in enumerate(v["dia"]):
            j = int(dd // PASSO)
            nd_rows.append(dict(**chave, safra=v["safra"], ano_colheita=v["ano_colheita"], safra_atual=(y == atual_y),
                                dia_safra=int(dd), data=(v["inicio"] + timedelta(days=int(dd))).isoformat(),
                                ndvi=round(float(v["ndvi"][k]), 4),
                                ndvi_media_hist=r(float(media[j]) if j < len(media) and not np.isnan(media[j]) else None, 4),
                                fracao_visivel=round(float(v["valido"][k]), 3)))
    rd_rows = [dict(**chave, ano_colheita=a, rendimento=round(v, 3), unidade="t/ha", fonte=fonte)
               for a, v in sorted(rend_all.items()) if a >= 2005]
    return est_row, an_rows, nd_rows, rd_rows


def r(v, n=3):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else round(float(v), n)


def main():
    os.makedirs(DADOS, exist_ok=True)
    comms = sorted({s["rend"][1] for s in SERIES if s["rend"][0] == "psd"})
    print("USDA PSD...", flush=True)
    psd_carregar(comms, range(2008, HOJE.year + 2))
    E, A, N, R, erros = [], [], [], [], []
    for s in SERIES:
        nome = f"{s['pais']}/{s['regiao']}/{s['cultura']}"
        print("->", nome, flush=True)
        try:
            e, a, n, rr = analisar(s)
            E.append(e); A += a; N += n; R += rr
        except Exception as ex:  # noqa: BLE001
            print("   ERRO:", ex, flush=True)
            erros.append(dict(serie=nome, erro=str(ex)[:300]))
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    est = pd.DataFrame(E); est.insert(0, "atualizado_em", agora)
    est.to_csv(os.path.join(DADOS, "estimativas.csv"), index=False)
    pd.DataFrame(A).to_csv(os.path.join(DADOS, "anos_analogos.csv"), index=False)
    pd.DataFrame(N).to_csv(os.path.join(DADOS, "ndvi_series.csv"), index=False)
    pd.DataFrame(R).to_csv(os.path.join(DADOS, "rendimento_historico.csv"), index=False)
    # histórico das estimativas (acompanha a evolução semana a semana)
    hp = os.path.join(DADOS, "estimativas_historico.csv")
    h = pd.concat([pd.read_csv(hp), est]) if os.path.exists(hp) else est
    h.drop_duplicates(["pais", "regiao", "cultura", "safra", "data_ref"], keep="last").to_csv(hp, index=False)
    json.dump(dict(atualizado_em=agora, series_ok=len(E), series_erro=erros), open(os.path.join(DADOS, "status.json"), "w"),
              ensure_ascii=False, indent=1)
    print(f"OK: {len(E)} séries, {len(erros)} erros", flush=True)


if __name__ == "__main__":
    main()
