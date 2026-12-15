"""Passo 2: gera os testes da E1 (zero-shot) e da E2 (contexto enriquecido).

A E3 não é gerada aqui: ela parte do teste da E2 da mesma repetição e é reparada
no passo 3. Assim a diferença entre E2 e E3 mede só o efeito do reparo.

Uso:
    python 02_gerar.py                      # tudo
    python 02_gerar.py --limite 5 --modelos falso   # piloto/teste seco
Pode ser interrompido e rodado de novo: pula o que já existe.
"""
import argparse

import config
from comum import (anexar_csv, arquivo_teste, chamar_modelo, codigo_da_funcao,
                   contexto_enriquecido, extrair_codigo, id_funcao, ler_csv, montar_prompt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelos", nargs="+", default=config.MODELOS_ATIVOS)
    ap.add_argument("--estrategias", nargs="+", default=["E1", "E2"], choices=["E1", "E2"])
    ap.add_argument("--repeticoes", type=int, default=config.REPETICOES)
    ap.add_argument("--limite", type=int, help="usa só as N primeiras funções (piloto)")
    a = ap.parse_args()

    funcoes = ler_csv(config.FUNCOES_CSV)[: a.limite]
    total = len(funcoes) * len(a.modelos) * len(a.estrategias) * a.repeticoes
    feito = 0
    for func in funcoes:
        codigo = codigo_da_funcao(func)
        contexto = contexto_enriquecido(func)
        for modelo in a.modelos:
            for est in a.estrategias:
                prompt = montar_prompt(est, modulo=func["modulo"], funcao=func["funcao"],
                                       codigo=codigo, contexto=contexto)
                for rep in range(1, a.repeticoes + 1):
                    feito += 1
                    destino = arquivo_teste(func, modelo, est, rep)
                    if destino.exists():
                        continue
                    print(f"[{feito}/{total}] {modelo} {est} rep{rep} {id_funcao(func)}", flush=True)
                    try:
                        texto, tin, tout, seg = chamar_modelo(modelo, prompt)
                    except Exception as e:  # rede, cota, modelo fora do ar...
                        print(f"   ERRO: {e}")
                        continue
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.with_suffix(".prompt.txt").write_text(prompt, encoding="utf-8")
                    destino.with_suffix(".resposta.txt").write_text(texto, encoding="utf-8")
                    destino.write_text(extrair_codigo(texto), encoding="utf-8")
                    anexar_csv(config.GERACOES_CSV, {
                        "id_funcao": id_funcao(func), "modelo": modelo, "estrategia": est,
                        "rep": rep, "rodada": 0, "tokens_entrada": tin, "tokens_saida": tout,
                        "segundos": seg, "arquivo": str(destino.relative_to(config.BASE)),
                    })


if __name__ == "__main__":
    main()
