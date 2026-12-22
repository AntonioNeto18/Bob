import inspect
from collections.abc import Callable
from typing import Any

from agents import FunctionTool, RunContextWrapper, function_tool


def pingo_tool(func: Callable[..., Any]) -> FunctionTool:
    """Transforma uma função em ferramenta do agente, no formato que o Groq aceita."""
    # O Groq rejeita schema estrito com "properties" vazio: ferramentas sem parâmetros usam o não estrito
    has_params: bool = bool(inspect.signature(func).parameters)
    return function_tool(func, strict_mode=has_params, failure_error_function=_tool_error)


def _tool_error(ctx: RunContextWrapper[Any], error: Exception) -> str:
    """Decide o que o modelo recebe quando uma ferramenta falha."""
    if isinstance(error, ValueError):
        return f"Erro: {error}"
    # Outros erros podem conter detalhes internos: o modelo recebe só um aviso genérico
    return "Ocorreu um erro inesperado ao executar a ferramenta."
