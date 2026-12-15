"""Passo 1: sorteia as funções-alvo de um projeto e grava em resultados/funcoes.csv.

Uso:
    python 01_selecionar.py --projeto exemplo --raiz projetos/exemplo/src --n 25 --seed 42

--raiz é a pasta de onde os módulos são importados (a que contém o pacote).
Critérios: função de nível de módulo, pública, com pelo menos 3 linhas de corpo
e pelo menos um desvio (if, for, while, try, match, and/or, if ternário).
"""
import argparse
import ast
import random
from pathlib import Path

import config
from comum import anexar_csv, ler_csv

RAMOS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.IfExp, ast.BoolOp, ast.Match)
IGNORAR = ("test", "tests", "docs", "examples", "build", "venv", ".venv")


def candidatas(projeto, raiz: Path):
    for arq in sorted(raiz.rglob("*.py")):
        rel = arq.relative_to(raiz)
        if any(p in IGNORAR or p.startswith("test_") for p in rel.parts):
            continue
        try:
            arvore = ast.parse(arq.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        modulo = ".".join(rel.with_suffix("").parts).removesuffix(".__init__")
        for no in arvore.body:
            if not isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) or no.name.startswith("_"):
                continue
            corpo = no.body[1:] if ast.get_docstring(no) else no.body
            if not corpo or no.end_lineno - corpo[0].lineno + 1 < 3:
                continue
            tem_ramo = any(isinstance(n, RAMOS) for n in ast.walk(no))
            if not tem_ramo:
                continue
            yield {
                "projeto": projeto,
                "raiz": str(raiz),
                "arquivo": str(rel),
                "modulo": modulo,
                "funcao": no.name,
                "lineno": no.lineno,
                "corpo_inicio": corpo[0].lineno,
                "end_lineno": no.end_lineno,
                "assincrona": int(isinstance(no, ast.AsyncFunctionDef)),
            }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--projeto", required=True)
    ap.add_argument("--raiz", required=True)
    ap.add_argument("--n", type=int, default=25)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    if any(f["projeto"] == a.projeto for f in ler_csv(config.FUNCOES_CSV)):
        raise SystemExit(f"O projeto {a.projeto} já está em {config.FUNCOES_CSV}. Apague as linhas dele para sortear de novo.")

    raiz = Path(a.raiz)
    todas = [c for c in candidatas(a.projeto, raiz) if not c["assincrona"]]
    print(f"{len(todas)} funções candidatas em {raiz}")
    escolhidas = random.Random(a.seed).sample(todas, min(a.n, len(todas)))
    for f in sorted(escolhidas, key=lambda f: (f["modulo"], f["lineno"])):
        anexar_csv(config.FUNCOES_CSV, f)
        print(f"  {f['modulo']}.{f['funcao']}")
    print(f"{len(escolhidas)} funções gravadas em {config.FUNCOES_CSV}")


if __name__ == "__main__":
    main()
