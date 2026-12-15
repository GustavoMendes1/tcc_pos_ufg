"""Configuração do experimento. Ajuste aqui antes de rodar."""
from pathlib import Path

BASE = Path(__file__).resolve().parent
RESULTADOS = BASE / "resultados"
PROMPTS = BASE / "prompts"
FUNCOES_CSV = RESULTADOS / "funcoes.csv"
GERACOES_CSV = RESULTADOS / "geracoes.csv"      # uma linha por chamada ao modelo
EXECUCOES_CSV = RESULTADOS / "execucoes.csv"    # uma linha por teste final executado
MUTACAO_CSV = RESULTADOS / "mutacao.csv"        # uma linha por teste que passou pela mutação

# Desenho experimental (versão reduzida da proposta)
ESTRATEGIAS = ["E1", "E2", "E3"]   # E3 = teste da E2 + reparo iterativo
REPETICOES = 3
RODADAS_REPARO = 2
REPETICAO_MUTACAO = 1               # mutação só nesta repetição

# Execução
TIMEOUT_TESTE_S = 60                # por arquivo de teste
LIMITE_CONTEXTO_CHARS = 6000        # tamanho máximo do contexto extra na E2
LIMITE_ERRO_CHARS = 3000            # quanto da saída do pytest volta ao modelo na E3

# Modelos. Os dois usam a API compatível com OpenAI:
# - Ollama expõe http://localhost:11434/v1 (a chave pode ser qualquer texto).
# - O modelo comercial: use o base_url compatível com OpenAI do fornecedor
#   (ou troque a função chamar_modelo em comum.py pelo SDK dele).
# "falso" é um modelo de mentira para testar a pipeline sem gastar tokens.
MODELOS = {
    "comercial": {
        "tipo": "openai",
        "base_url": None,                   # None = api.openai.com; troque se usar outro fornecedor
        "api_key_env": "API_KEY_COMERCIAL", # nome da variável de ambiente com a chave
        "modelo": "COLOQUE_O_NOME_DO_MODELO",
    },
    "aberto": {
        "tipo": "openai",
        "base_url": "http://localhost:11434/v1",
        "api_key_env": None,
        "modelo": "qwen2.5-coder:7b",
    },
    "falso": {"tipo": "falso"},
}
MODELOS_ATIVOS = ["comercial", "aberto"]  # use ["falso"] para um teste seco
TEMPERATURA = 0.2
MAX_TOKENS_SAIDA = 2048
