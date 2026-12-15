"""Passo 4: teste de mutação com mutmut, só na repetição config.REPETICAO_MUTACAO.

Para cada teste final do passo 3, monta uma pasta temporária com o pacote do
projeto e o teste gerado, e manda o mutmut mutar só a função-alvo.
Testes que falham no código original são desmarcados (--deselect); se não
sobra nenhum teste que passa, o mutation score é 0.

Mutation score = (mortos + timeout) / (mortos + timeout + sobreviventes + sem teste)

Uso:
    python 04_mutacao.py [--modelos falso] [--limite 5]
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import config
from comum import anexar_csv, ler_csv

DETECTADOS = {"killed", "timeout"}
NAO_DETECTADOS = {"survived", "no tests"}


def mutmut(cwd, *args, timeout=3600):
    return subprocess.run([sys.executable, "-m", "mutmut", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)


def rodar_mutacao(func, execucao):
    raiz = Path(func["raiz"]).resolve()
    topo = func["modulo"].split(".")[0]
    falhas = [f for f in execucao["falhas"].split(" | ") if f]
    if int(execucao["n_testes"]) - len(falhas) <= 0:
        return Counter(), "sem testes que passam"

    with tempfile.TemporaryDirectory(prefix="tcc_mut_") as tmp:
        tmp = Path(tmp)
        origem = raiz / topo
        if origem.is_dir():
            shutil.copytree(origem, tmp / topo, ignore=shutil.ignore_patterns("__pycache__"))
            fonte = topo
        else:  # módulo solto, sem pacote
            shutil.copy(raiz / f"{topo}.py", tmp / f"{topo}.py")
            fonte = f"{topo}.py"
        (tmp / "tests").mkdir()
        nome_teste = Path(execucao["arquivo_final"]).name
        shutil.copy(config.BASE / execucao["arquivo_final"], tmp / "tests" / nome_teste)

        args_pytest = ["-p", "no:cacheprovider", f"--timeout={config.TIMEOUT_TESTE_S}"]
        for f in falhas:
            args_pytest += ["--deselect", f"tests/{f}"]
        (tmp / "setup.cfg").write_text(
            "[mutmut]\n"
            f"source_paths={fonte}\n"
            f"only_mutate={func['arquivo']}\n"
            "pytest_add_cli_args=\n    " + "\n    ".join(args_pytest) + "\n",
            encoding="utf-8")

        padrao = f"{func['modulo']}.x_{func['funcao']}__mutmut_*"
        run = mutmut(tmp, "run", padrao)
        res = mutmut(tmp, "results", "--all", "true")
        alvo = f"{func['modulo']}.x_{func['funcao']}__mutmut_"
        status = Counter(linha.split(": ", 1)[1].strip()
                         for linha in res.stdout.splitlines()
                         if linha.strip().startswith(alvo) and ": " in linha)
        if "could not find any test case" in run.stdout + run.stderr:
            # nenhum teste chama a função: todos os mutantes sobrevivem
            status = Counter({"no tests": sum(status.values())})
        obs = "" if status else ("mutmut falhou: " + (run.stdout + run.stderr)[-500:].replace("\n", " "))
        return status, obs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelos", nargs="+", default=config.MODELOS_ATIVOS)
    ap.add_argument("--limite", type=int)
    a = ap.parse_args()

    funcoes = {f'{f["projeto"]}.{f["modulo"]}.{f["funcao"]}': f
               for f in ler_csv(config.FUNCOES_CSV)[: a.limite]}
    feitos = {(r["id_funcao"], r["modelo"], r["estrategia"]) for r in ler_csv(config.MUTACAO_CSV)}
    alvos = [e for e in ler_csv(config.EXECUCOES_CSV)
             if e["rep"] == str(config.REPETICAO_MUTACAO) and e["modelo"] in a.modelos
             and e["id_funcao"] in funcoes and (e["id_funcao"], e["modelo"], e["estrategia"]) not in feitos]

    for i, e in enumerate(alvos, 1):
        print(f"[{i}/{len(alvos)}] {e['modelo']} {e['estrategia']} {e['id_funcao']}", flush=True)
        try:
            status, obs = rodar_mutacao(funcoes[e["id_funcao"]], e)
        except subprocess.TimeoutExpired:
            status, obs = Counter(), "timeout do mutmut"
        det = sum(status[s] for s in DETECTADOS)
        nao = sum(status[s] for s in NAO_DETECTADOS)
        if obs == "sem testes que passam":
            score = 0.0
        else:
            score = round(100 * det / (det + nao), 2) if det + nao else None
        anexar_csv(config.MUTACAO_CSV, {
            "id_funcao": e["id_funcao"], "modelo": e["modelo"], "estrategia": e["estrategia"],
            "rep": e["rep"], "mutantes": sum(status.values()),
            "mortos": status["killed"], "timeout": status["timeout"],
            "sobreviventes": status["survived"], "sem_teste": status["no tests"],
            "outros": sum(v for k, v in status.items() if k not in DETECTADOS | NAO_DETECTADOS),
            "mutation_score": score, "obs": obs,
        })


if __name__ == "__main__":
    main()
