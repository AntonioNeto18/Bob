import calendar
from datetime import datetime, timedelta
from typing import Literal, TypeAlias

from src.agent.tools import pingo_tool

# As funções com @pingo_tool são as que o modelo enxerga: o docstring (com "Args") vira a
# descrição da ferramenta. A lógica fica nas funções com "_", que podem ser testadas direto.

WEEKDAYS: list[str] = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
                       "sexta-feira", "sábado", "domingo"]

MONTHS: list[str] = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
                     "agosto", "setembro", "outubro", "novembro", "dezembro"]

# Formatos aceitos nas datas que o modelo envia
DATE_FORMATS: list[str] = ["%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"]

DateField: TypeAlias = Literal["completo", "data", "hora", "hora_exata", "dia", "mes", "ano", "dia_da_semana"]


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
    base: datetime = _parse(from_date) if from_date else datetime.now()
    result: datetime = _shift(base, years, months, weeks, days, hours, minutes)
    return _describe(result, "completo")


@pingo_tool
def days_between(target_date: str, from_date: str = "") -> str:
    """Conta quantos dias faltam até uma data (ou quantos dias se passaram desde ela).

    Args:
        target_date: A data de interesse, no formato AAAA-MM-DD.
        from_date: Data de partida no formato AAAA-MM-DD. Vazio = hoje.
    """
    start: datetime = _parse(from_date) if from_date else datetime.now()
    target: datetime = _parse(target_date)
    diff: int = (target.date() - start.date()).days

    when: str = _describe(datetime.combine(target.date(), datetime.min.time()), "data_extenso")
    if diff > 0:
        return f"Faltam {diff} dia(s) para {when}."
    if diff < 0:
        return f"Já se passaram {-diff} dia(s) desde {when}."
    return f"{when} é hoje."


def _describe(moment: datetime, field: str) -> str:
    """Formata a data/hora em português conforme o campo pedido."""
    weekday: str = WEEKDAYS[moment.weekday()]
    month: str = MONTHS[moment.month - 1]
    by_field: dict[str, str] = {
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


def _shift(base: datetime, years: int = 0, months: int = 0, weeks: int = 0, days: int = 0,
           hours: int = 0, minutes: int = 0) -> datetime:
    """Soma anos e meses pelo calendário e o resto em tempo exato."""
    # 31/01 + 1 mês = 28 ou 29/02: o dia não passa do último dia do mês
    total_months: int = base.month - 1 + months + years * 12
    year: int = base.year + total_months // 12
    month: int = total_months % 12 + 1
    day: int = min(base.day, calendar.monthrange(year, month)[1])
    moved: datetime = base.replace(year=year, month=month, day=day)
    return moved + timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes)


def _parse(text: str) -> datetime:
    """Converte o texto de data enviado pelo modelo, testando os formatos aceitos."""
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    # A mensagem volta para o modelo, que pode tentar de novo no formato certo
    raise ValueError(f"Data inválida: {text!r}. Use AAAA-MM-DD ou AAAA-MM-DD HH:MM.")
