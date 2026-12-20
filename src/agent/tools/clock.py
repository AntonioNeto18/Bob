"""Ferramentas de data e hora do Pingo.

As funções com @pingo_tool são as que o modelo enxerga: os docstrings e a seção
"Args" viram a descrição da ferramenta e de cada parâmetro no schema enviado ao modelo.
A lógica fica nas funções com "_" (sem decorador), que podem ser testadas diretamente.
"""
import calendar
from datetime import datetime, timedelta
from typing import Literal

from src.agent.tools import pingo_tool

WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
            "sexta-feira", "sábado", "domingo"]

MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
          "agosto", "setembro", "outubro", "novembro", "dezembro"]

# Formatos aceitos nas datas que o modelo envia
DATE_FORMATS = ["%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"]

DateField = Literal["completo", "data", "hora", "hora_exata", "dia", "mes", "ano", "dia_da_semana"]

@pingo_tool
def get_datetime(field: DateField = "completo") -> str:
    """Informa a data e/ou a hora atuais do computador do usuário.

    Args:
        field: O que retornar. "completo" (data, dia da semana e hora), "data" (DD/MM/AAAA),
            "hora" (HH:MM), "hora_exata" (HH:MM:SS), "dia", "mes" (nome do mês),
            "ano" ou "dia_da_semana".
    """
    return _describe(datetime.now(), field)


@pingo_tool
def calculate_datetime(years: int = 0, months: int = 0, weeks: int = 0, days: int = 0,
                       hours: int = 0, minutes: int = 0, from_date: str = "") -> str:
    """Calcula uma data/hora somando ou subtraindo tempo. Use valores negativos para o passado.

    Args:
        years: Anos a somar (negativo para subtrair).
        months: Meses a somar (negativo para subtrair).
        weeks: Semanas a somar (negativo para subtrair).
        days: Dias a somar (negativo para subtrair).
        hours: Horas a somar (negativo para subtrair).
        minutes: Minutos a somar (negativo para subtrair).
        from_date: Data de partida no formato AAAA-MM-DD ou AAAA-MM-DD HH:MM. Vazio = agora.
    """
    base = _parse(from_date) if from_date else datetime.now()
    result = _shift(base, years, months, weeks, days, hours, minutes)
    return _describe(result, "completo")


@pingo_tool
def days_between(target_date: str, from_date: str = "") -> str:
    """Conta quantos dias faltam até uma data (ou quantos dias se passaram desde ela).

    Args:
        target_date: A data de interesse, no formato AAAA-MM-DD.
        from_date: Data de partida no formato AAAA-MM-DD. Vazio = hoje.
    """
    start = (_parse(from_date) if from_date else datetime.now()).date()
    target = _parse(target_date).date()
    diff = (target - start).days

    when = _describe(datetime.combine(target, datetime.min.time()), "data_extenso")
    if diff > 0:
        return f"Faltam {diff} dia(s) para {when}."
    if diff < 0:
        return f"Já se passaram {-diff} dia(s) desde {when}."
    return f"{when} é hoje."

def _describe(moment: datetime, field: str) -> str:
    weekday = WEEKDAYS[moment.weekday()]
    month = MONTHS[moment.month - 1]
    by_field = {
        "completo": f"{weekday}, {moment.day} de {month} de {moment.year}, {moment:%H:%M}",
        "data_extenso": f"{weekday}, {moment.day} de {month} de {moment.year}",
        "data": f"{moment:%d/%m/%Y}",
        "hora": f"{moment:%H:%M}",
        "hora_exata": f"{moment:%H:%M:%S}",
        "dia": str(moment.day),
        "mes": month,
        "ano": str(moment.year),
        "dia_da_semana": weekday,
    }
    if field not in by_field:
        raise ValueError(f"Campo inválido: {field!r}. Use um de: {', '.join(by_field)}.")
    return by_field[field]


def _shift(base: datetime, years=0, months=0, weeks=0, days=0, hours=0, minutes=0) -> datetime:
    """Soma anos e meses pelo calendário (31/01 + 1 mês = 28 ou 29/02) e o resto em tempo exato."""
    total_months = base.month - 1 + months + years * 12
    year, month = base.year + total_months // 12, total_months % 12 + 1
    day = min(base.day, calendar.monthrange(year, month)[1])  # não passa do último dia do mês
    moved = base.replace(year=year, month=month, day=day)
    return moved + timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes)


def _parse(text: str) -> datetime:
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    # A mensagem volta para o modelo, que pode tentar de novo no formato certo
    raise ValueError(f"Data inválida: {text!r}. Use AAAA-MM-DD ou AAAA-MM-DD HH:MM.")
