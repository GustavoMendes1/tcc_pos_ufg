"""Passo 5: consolida os dados e roda a análise estatística.

Saídas em resultados/analise/:
- dados_por_funcao.csv  uma linha por função × modelo × estratégia (agregado das repetições)
- descritiva.csv        média, mediana e desvio por modelo × estratégia
- friedman.csv          Friedman entre E1, E2 e E3, por modelo e métrica
- par_a_par.csv         Wilcoxon pareado + Holm + delta de Cliff entre estratégias
- modelos.csv           Wilcoxon pareado entre os modelos, por estratégia
- correlacao.csv        Spearman entre cobertura e mutation score
- boxplot_<métrica>.png

Uso:
    python 05_analise.py
"""
import warnings
from itertools import combinations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

import config

warnings.filterwarnings("ignore", category=RuntimeWarning)
SAIDA = config.RESULTADOS / "analise"
METRICAS = {
    "valido": "Testes válidos (proporção das repetições)",
    "taxa_aprovacao": "Testes que passam (%)",
    "cob_linhas": "Cobertura de linhas (%)",
    "cob_ramos": "Cobertura de ramos (%)",
    "mutation_score": "Mutation score (%)",
    "tokens_total": "Tokens (entrada + saída)",
    "segundos": "Tempo de geração (s)",
}


def cliff_delta(x, y):
    x, y = np.asarray(x), np.asarray(y)
    maior = (x[:, None] > y[None, :]).sum()
    menor = (x[:, None] < y[None, :]).sum()
    return (maior - menor) / (len(x) * len(y))


def magnitude(d):
    d = abs(d)  # limiares de Romano et al. (2006)
    return "desprezível" if d < 0.147 else "pequeno" if d < 0.33 else "médio" if d < 0.474 else "grande"


def wilcoxon_seguro(x, y):
    try:
        return stats.wilcoxon(x, y).pvalue
    except ValueError:  # todas as diferenças são zero
        return 1.0


def carregar():
    exe = pd.read_csv(config.EXECUCOES_CSV)
    ger = pd.read_csv(config.GERACOES_CSV)
    ger["tokens_total"] = ger["tokens_entrada"].fillna(0) + ger["tokens_saida"].fillna(0)
    chave = ["id_funcao", "modelo", "estrategia", "rep"]
    custo = ger.groupby(chave, as_index=False)[["tokens_total", "segundos"]].sum()
    # A E3 parte do teste da E2: o custo dela é o da E2 mais o das rodadas de reparo.
    e2 = custo[custo.estrategia == "E2"].drop(columns="estrategia")
    e3 = custo[custo.estrategia == "E3"].drop(columns="estrategia")
    e3 = e2.merge(e3, on=["id_funcao", "modelo", "rep"], how="left", suffixes=("", "_rep")).fillna(0)
    e3["tokens_total"] += e3.pop("tokens_total_rep")
    e3["segundos"] += e3.pop("segundos_rep")
    e3["estrategia"] = "E3"
    custo = pd.concat([custo[custo.estrategia != "E3"], e3], ignore_index=True)
    df = exe.merge(custo, on=chave, how="left")

    if config.MUTACAO_CSV.exists():
        mut = pd.read_csv(config.MUTACAO_CSV)[chave + ["mutation_score"]]
        df = df.merge(mut, on=chave, how="left")
    else:
        df["mutation_score"] = np.nan

    # agrega as repetições: proporção para "valido", mediana para o resto
    grupos = df.groupby(["id_funcao", "projeto", "modelo", "estrategia"])
    agg = grupos[[m for m in METRICAS if m != "valido"]].median()
    agg["valido"] = grupos["valido"].mean()
    agg["rodadas_reparo"] = grupos["rodadas_reparo"].mean()
    return df, agg.reset_index()


def main():
    SAIDA.mkdir(parents=True, exist_ok=True)
    df, agg = carregar()
    agg.to_csv(SAIDA / "dados_por_funcao.csv", index=False)

    desc = agg.groupby(["modelo", "estrategia"])[list(METRICAS)].agg(["mean", "median", "std"]).round(3)
    desc.to_csv(SAIDA / "descritiva.csv")
    print(agg.groupby(["modelo", "estrategia"])[list(METRICAS)].mean().round(2).to_string(), "\n")

    friedman, pares, modelos = [], [], []
    for modelo, sub in agg.groupby("modelo"):
        for m in METRICAS:
            tab = sub.pivot(index="id_funcao", columns="estrategia", values=m).dropna()
            ests = [e for e in config.ESTRATEGIAS if e in tab.columns]
            if len(ests) >= 3 and len(tab) >= 2:
                try:
                    r = stats.friedmanchisquare(*[tab[e] for e in ests])
                    friedman.append({"modelo": modelo, "metrica": m, "n": len(tab),
                                     "qui2": round(r.statistic, 4), "p": r.pvalue})
                except ValueError:
                    pass
            bloco = []
            for a, b in combinations(ests, 2):
                bloco.append({"modelo": modelo, "metrica": m, "comparacao": f"{a} x {b}", "n": len(tab),
                              "mediana_a": tab[a].median(), "mediana_b": tab[b].median(),
                              "p": wilcoxon_seguro(tab[a], tab[b]),
                              "cliff_delta": round(cliff_delta(tab[a], tab[b]), 3)})
            if bloco:
                ajust = multipletests([x["p"] for x in bloco], method="holm")[1]
                for x, p in zip(bloco, ajust):
                    x["p_holm"] = p
                    x["efeito"] = magnitude(x["cliff_delta"])
                pares += bloco

    nomes = sorted(agg.modelo.unique())
    if len(nomes) == 2:
        a, b = nomes
        for est, sub in agg.groupby("estrategia"):
            for m in METRICAS:
                tab = sub.pivot(index="id_funcao", columns="modelo", values=m).dropna()
                if len(tab) >= 2:
                    modelos.append({"estrategia": est, "metrica": m, "comparacao": f"{a} x {b}",
                                    "n": len(tab), "mediana_a": tab[a].median(), "mediana_b": tab[b].median(),
                                    "p": wilcoxon_seguro(tab[a], tab[b]),
                                    "cliff_delta": round(cliff_delta(tab[a], tab[b]), 3)})

    pd.DataFrame(friedman).to_csv(SAIDA / "friedman.csv", index=False)
    pd.DataFrame(pares).to_csv(SAIDA / "par_a_par.csv", index=False)
    pd.DataFrame(modelos).to_csv(SAIDA / "modelos.csv", index=False)

    # cobertura x mutation score (só a repetição com mutação)
    corr = []
    base = df[df.rep == config.REPETICAO_MUTACAO].dropna(subset=["mutation_score"])
    for modelo, sub in base.groupby("modelo"):
        for cob in ("cob_linhas", "cob_ramos"):
            s = sub.dropna(subset=[cob])
            if len(s) >= 3 and s[cob].nunique() > 1 and s["mutation_score"].nunique() > 1:
                r = stats.spearmanr(s[cob], s["mutation_score"])
                corr.append({"modelo": modelo, "cobertura": cob, "n": len(s),
                             "rho": round(r.statistic, 3), "p": r.pvalue})
    pd.DataFrame(corr).to_csv(SAIDA / "correlacao.csv", index=False)

    for m, titulo in METRICAS.items():
        fig, eixos = plt.subplots(1, len(nomes), figsize=(4.5 * len(nomes), 4), squeeze=False, sharey=True)
        for ax, modelo in zip(eixos[0], nomes):
            sub = agg[agg.modelo == modelo]
            dados = [sub.loc[sub.estrategia == e, m].dropna() for e in config.ESTRATEGIAS]
            ax.boxplot(dados, tick_labels=config.ESTRATEGIAS)
            ax.set_title(modelo)
            ax.grid(axis="y", alpha=0.3)
        eixos[0][0].set_ylabel(titulo)
        fig.tight_layout()
        fig.savefig(SAIDA / f"boxplot_{m}.png", dpi=150)
        plt.close(fig)

    print(f"Tabelas e gráficos em {SAIDA}")


if __name__ == "__main__":
    main()
