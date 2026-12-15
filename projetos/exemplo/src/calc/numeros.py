"""Funções numéricas de exemplo para testar a pipeline."""
import math

LIMITE = 100


def _validar(n):
    if not isinstance(n, int):
        raise TypeError("n deve ser inteiro")
    return n


def classificar(n):
    """Classifica um inteiro como negativo, zero, pequeno ou grande."""
    _validar(n)
    if n < 0:
        return "negativo"
    if n == 0:
        return "zero"
    if n < LIMITE:
        return "pequeno"
    return "grande"


def eh_primo(n):
    """Retorna True se n for primo."""
    if n < 2:
        return False
    for d in range(2, int(math.isqrt(n)) + 1):
        if n % d == 0:
            return False
    return True


def media(valores):
    """Média aritmética; lista vazia gera ValueError."""
    if not valores:
        raise ValueError("lista vazia")
    return sum(valores) / len(valores)
