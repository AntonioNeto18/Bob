import inspect

from agents import function_tool


def pingo_tool(func):
    has_params = bool(inspect.signature(func).parameters)
    return function_tool(func, strict_mode=has_params, failure_error_function=_tool_error)


def _tool_error(ctx, error):
    if isinstance(error, ValueError):
        return f"Erro: {error}"
    # Outros erros podem conter detalhes internos: o modelo recebe só um aviso genérico
    return "Ocorreu um erro inesperado ao executar a ferramenta."
