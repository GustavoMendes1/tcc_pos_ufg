"""Funções compartilhadas pelos scripts da pipeline."""
import ast
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from string import Template

import config


# ---------------------------------------------------------------- CSV

def ler_csv(caminho):
    if not Path(caminho).exists():
        return []
    with open(caminho, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def anexar_csv(caminho, linha: dict):
    """Acrescenta uma linha; cria o arquivo com cabeçalho se não existir."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    novo = not caminho.exists()
    with open(caminho, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linha.keys()))
        if novo:
            w.writeheader()
        w.writerow(linha)


# ---------------------------------------------------------------- código-fonte

def caminho_modulo(func):
    return Path(func["raiz"]) / func["arquivo"]


def _segmento(fonte, no):
    return ast.get_source_segment(fonte, no) or ""


def codigo_da_funcao(func):
    fonte = caminho_modulo(func).read_text(encoding="utf-8")
    linhas = fonte.splitlines()
    return "\n".join(linhas[int(func["lineno"]) - 1:int(func["end_lineno"])])


def contexto_enriquecido(func):
    """Contexto da E2: imports, constantes, funções chamadas (código completo)
    e assinatura + docstring das demais funções e classes do módulo."""
    fonte = caminho_modulo(func).read_text(encoding="utf-8")
    arvore = ast.parse(fonte)
    alvo = next(n for n in arvore.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == func["funcao"])
    chamadas = {n.func.id for n in ast.walk(alvo)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}

    partes = []
    doc_modulo = ast.get_docstring(arvore)
    if doc_modulo:
        partes.append(f'"""{doc_modulo}"""')
    imports = [_segmento(fonte, n) for n in arvore.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    if imports:
        partes.append("# imports do módulo\n" + "\n".join(imports))
    consts = [_segmento(fonte, n) for n in arvore.body if isinstance(n, (ast.Assign, ast.AnnAssign))]
    if consts:
        partes.append("# constantes do módulo\n" + "\n".join(consts))

    chamadas_src, outras = [], []
    for n in arvore.body:
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) or n is alvo:
            continue
        if n.name in chamadas:
            chamadas_src.append(_segmento(fonte, n))
        else:
            if isinstance(n, ast.ClassDef):
                assinatura = f"class {n.name}:"
            else:
                assinatura = f"def {n.name}({ast.unparse(n.args)}):"
            doc = ast.get_docstring(n)
            outras.append(assinatura + (f'\n    """{doc}"""' if doc else "") + "\n    ...")
    if chamadas_src:
        partes.append("# funções do módulo chamadas pela função-alvo\n" + "\n\n".join(chamadas_src))
    if outras:
        partes.append("# outras definições do módulo (só assinatura)\n" + "\n".join(outras))

    texto = "\n\n".join(partes)
    if len(texto) > config.LIMITE_CONTEXTO_CHARS:
        texto = texto[:config.LIMITE_CONTEXTO_CHARS] + "\n# ... (contexto truncado)"
    return texto


# ---------------------------------------------------------------- prompts

def montar_prompt(nome_template, **valores):
    t = Template((config.PROMPTS / f"{nome_template}.txt").read_text(encoding="utf-8"))
    return t.substitute(**valores)


def extrair_codigo(resposta: str) -> str:
    """Pega o primeiro bloco ```python ...``` da resposta (ou o texto todo)."""
    blocos = re.findall(r"```(?:python|py)?\s*\n(.*?)```", resposta, flags=re.S)
    return (max(blocos, key=len) if blocos else resposta).strip() + "\n"


# ---------------------------------------------------------------- modelos

_clientes = {}


def chamar_modelo(nome_modelo, prompt):
    """Retorna (texto, tokens_entrada, tokens_saida, segundos)."""
    cfg = config.MODELOS[nome_modelo]
    inicio = time.perf_counter()
    if cfg["tipo"] == "falso":
        texto, tin, tout = _modelo_falso(prompt)
    else:
        from openai import OpenAI
        if nome_modelo not in _clientes:
            chave = os.environ.get(cfg["api_key_env"]) if cfg.get("api_key_env") else "ollama"
            _clientes[nome_modelo] = OpenAI(base_url=cfg.get("base_url"), api_key=chave)
        resp = _clientes[nome_modelo].chat.completions.create(
            model=cfg["modelo"],
            messages=[{"role": "user", "content": prompt}],
            temperature=config.TEMPERATURA,
            max_tokens=config.MAX_TOKENS_SAIDA,
        )
        texto = resp.choices[0].message.content or ""
        u = resp.usage
        tin, tout = (u.prompt_tokens, u.completion_tokens) if u else (None, None)
    return texto, tin, tout, round(time.perf_counter() - inicio, 3)


def _modelo_falso(prompt):
    """Modelo de mentira, só para testar a pipeline. Gera um teste trivial;
    no prompt da E2 erra de propósito para exercitar o reparo da E3."""
    mod = re.search(r"MÓDULO: (\S+)", prompt).group(1)
    fn = re.search(r"FUNÇÃO: (\S+)", prompt).group(1)
    quebrado = "CONTEXTO DO MÓDULO" in prompt and "ERRO AO EXECUTAR" not in prompt
    corpo = "    assert False, 'erro proposital'\n" if quebrado else f"    assert callable({fn})\n"
    texto = f"```python\nfrom {mod} import {fn}\n\n\ndef test_{fn}_existe():\n{corpo}```"
    return texto, len(prompt) // 4, len(texto) // 4


# ---------------------------------------------------------------- execução

_INI_VAZIO = "[pytest]\n"


def executar_teste(func, arquivo_teste):
    """Roda um arquivo de teste isolado, com cobertura de ramos.
    Retorna um dicionário com status, contagens, cobertura da função e saída."""
    modulo = caminho_modulo(func).resolve()
    with tempfile.TemporaryDirectory(prefix="tcc_") as tmp:
        tmp = Path(tmp)
        destino = tmp / Path(arquivo_teste).name
        shutil.copy(arquivo_teste, destino)
        (tmp / "pytest.ini").write_text(_INI_VAZIO)
        dados, junit, covjson = tmp / ".coverage", tmp / "junit.xml", tmp / "cov.json"
        env = {**os.environ, "PYTHONPATH": str(Path(func["raiz"]).resolve()), "PYTHONDONTWRITEBYTECODE": "1"}
        cmd = [sys.executable, "-m", "coverage", "run", "--branch", f"--data-file={dados}",
               f"--include={modulo}", "-m", "pytest", destino.name, "-q", "-p", "no:cacheprovider",
               "-c", "pytest.ini", f"--timeout={config.TIMEOUT_TESTE_S}", f"--junitxml={junit}"]
        try:
            proc = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, text=True,
                                  timeout=config.TIMEOUT_TESTE_S * 2)
            rc, saida = proc.returncode, proc.stdout + proc.stderr
        except subprocess.TimeoutExpired:
            rc, saida = -1, "TIMEOUT"

        res = {"rc": rc, "n_testes": 0, "n_passou": 0, "falhas": [],
               "cob_linhas": None, "cob_ramos": None}
        if junit.exists():
            res.update(_ler_junit(junit, destino.name))
        if dados.exists():
            subprocess.run([sys.executable, "-m", "coverage", "json", f"--data-file={dados}",
                            "-o", str(covjson), "-q"], cwd=tmp, env=env, capture_output=True)
            if covjson.exists():
                res.update(_cobertura_da_funcao(covjson, modulo, func))
    res["valido"] = int(res["rc"] == 0 and res["n_testes"] > 0)
    res["saida"] = saida
    return res


def _ler_junit(junit, nome_arquivo):
    raiz = ET.parse(junit).getroot()
    casos = raiz.iter("testcase")
    n, falhas = 0, []
    for c in casos:
        n += 1
        if c.find("failure") is not None or c.find("error") is not None or c.find("skipped") is not None:
            classes = c.get("classname", "").split(".")[1:]  # 1º item é o módulo de teste
            falhas.append("::".join([nome_arquivo, *classes, c.get("name")]))
    return {"n_testes": n, "n_passou": n - len(falhas), "falhas": falhas}


def _cobertura_da_funcao(covjson, modulo, func):
    dados = json.loads(Path(covjson).read_text())
    arq = next((v for k, v in dados["files"].items() if Path(k).resolve() == modulo), None)
    if arq is None:
        return {"cob_linhas": 0.0, "cob_ramos": 0.0}
    ini, fim = int(func["corpo_inicio"]), int(func["end_lineno"])
    dentro = lambda linha: ini <= linha <= fim
    exe = [x for x in arq["executed_lines"] if dentro(x)]
    fal = [x for x in arq["missing_lines"] if dentro(x)]
    rexe = [b for b in arq.get("executed_branches", []) if dentro(b[0])]
    rfal = [b for b in arq.get("missing_branches", []) if dentro(b[0])]
    pct = lambda a, b: round(100 * len(a) / (len(a) + len(b)), 2) if (a or b) else None
    return {"cob_linhas": pct(exe, fal), "cob_ramos": pct(rexe, rfal)}


# ---------------------------------------------------------------- caminhos dos testes

def id_funcao(func):
    return f'{func["projeto"]}.{func["modulo"]}.{func["funcao"]}'


def arquivo_teste(func, modelo, estrategia, rep, rodada=0):
    nome = id_funcao(func).replace(".", "_")
    sufixo = f"_r{rodada}" if rodada else ""
    return config.RESULTADOS / "testes" / modelo / estrategia / f"rep{rep}" / f"test_{nome}{sufixo}.py"
