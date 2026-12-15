"""Passo 3: executa os testes gerados, mede cobertura e faz o reparo da E3.

Para cada função, modelo e repetição:
- E1 e E2: roda o teste gerado no passo 2.
- E3: parte do teste da E2; se não for válido, devolve o erro ao modelo
  (até config.RODADAS_REPARO vezes) e roda a nova versão.
Grava uma linha por teste final em resultados/execucoes.csv.

Uso:
    python 03_executar.py [--modelos falso] [--limite 5]
"""
import argparse
import shutil

import config
from comum import (anexar_csv, arquivo_teste, chamar_modelo, codigo_da_funcao,
                   contexto_enriquecido, executar_teste, extrair_codigo, id_funcao,
                   ler_csv, montar_prompt)


def registrar(func, modelo, est, rep, arquivo, res, rodadas):
    arquivo.with_suffix(".saida.txt").write_text(res["saida"], encoding="utf-8")
    anexar_csv(config.EXECUCOES_CSV, {
        "id_funcao": id_funcao(func), "projeto": func["projeto"], "modelo": modelo,
        "estrategia": est, "rep": rep, "rodadas_reparo": rodadas,
        "arquivo_final": str(arquivo.relative_to(config.BASE)),
        "rc": res["rc"], "valido": res["valido"], "n_testes": res["n_testes"],
        "n_passou": res["n_passou"],
        "taxa_aprovacao": round(100 * res["n_passou"] / res["n_testes"], 2) if res["n_testes"] else 0.0,
        "cob_linhas": res["cob_linhas"], "cob_ramos": res["cob_ramos"],
        "falhas": " | ".join(res["falhas"]),
    })


def reparar(func, modelo, rep, res_e2):
    """Roda o reparo iterativo a partir do teste da E2. Retorna (arquivo, resultado, rodadas)."""
    origem = arquivo_teste(func, modelo, "E2", rep)
    atual = arquivo_teste(func, modelo, "E3", rep)
    atual.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(origem, atual)
    res, rodada = res_e2, 0
    codigo, contexto = codigo_da_funcao(func), contexto_enriquecido(func)
    while not res["valido"] and rodada < config.RODADAS_REPARO:
        rodada += 1
        erro = res["saida"][-config.LIMITE_ERRO_CHARS:]
        prompt = montar_prompt("reparo", modulo=func["modulo"], funcao=func["funcao"],
                               codigo=codigo, contexto=contexto,
                               teste=atual.read_text(encoding="utf-8"), erro=erro)
        try:
            texto, tin, tout, seg = chamar_modelo(modelo, prompt)
        except Exception as e:
            print(f"   ERRO no reparo: {e}")
            break
        novo = arquivo_teste(func, modelo, "E3", rep, rodada)
        novo.with_suffix(".prompt.txt").write_text(prompt, encoding="utf-8")
        novo.with_suffix(".resposta.txt").write_text(texto, encoding="utf-8")
        novo.write_text(extrair_codigo(texto), encoding="utf-8")
        anexar_csv(config.GERACOES_CSV, {
            "id_funcao": id_funcao(func), "modelo": modelo, "estrategia": "E3",
            "rep": rep, "rodada": rodada, "tokens_entrada": tin, "tokens_saida": tout,
            "segundos": seg, "arquivo": str(novo.relative_to(config.BASE)),
        })
        atual = novo
        res = executar_teste(func, atual)
    return atual, res, rodada


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelos", nargs="+", default=config.MODELOS_ATIVOS)
    ap.add_argument("--repeticoes", type=int, default=config.REPETICOES)
    ap.add_argument("--limite", type=int)
    a = ap.parse_args()

    feitos = {(r["id_funcao"], r["modelo"], r["estrategia"], r["rep"]) for r in ler_csv(config.EXECUCOES_CSV)}
    for func in ler_csv(config.FUNCOES_CSV)[: a.limite]:
        fid = id_funcao(func)
        for modelo in a.modelos:
            for rep in range(1, a.repeticoes + 1):
                res_e2 = None
                for est in ("E1", "E2"):
                    arq = arquivo_teste(func, modelo, est, rep)
                    if not arq.exists():
                        print(f"   falta o teste {arq.name} ({modelo} {est} rep{rep}); rode o passo 2")
                        continue
                    precisa_e2_para_e3 = est == "E2" and (fid, modelo, "E3", str(rep)) not in feitos
                    if (fid, modelo, est, str(rep)) in feitos and not precisa_e2_para_e3:
                        continue
                    print(f"{modelo} {est} rep{rep} {fid}", flush=True)
                    res = executar_teste(func, arq)
                    if (fid, modelo, est, str(rep)) not in feitos:
                        registrar(func, modelo, est, rep, arq, res, 0)
                    if est == "E2":
                        res_e2 = res
                if res_e2 is not None and (fid, modelo, "E3", str(rep)) not in feitos:
                    print(f"{modelo} E3 rep{rep} {fid}", flush=True)
                    arq, res, rodadas = reparar(func, modelo, rep, res_e2)
                    registrar(func, modelo, "E3", rep, arq, res, rodadas)


if __name__ == "__main__":
    main()
