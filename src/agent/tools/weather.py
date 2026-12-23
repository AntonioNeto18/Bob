import ssl
import time
from dataclasses import dataclass
from datetime import date
from typing import Any

import aiohttp
import certifi

from src.agent.tools import bob_tool
from src.agent.tools.clock import WEEKDAYS
from src.config import Config
from src.voice.interruption import normalize

GEOCODING_URL: str = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL: str = "https://api.open-meteo.com/v1/forecast"
IP_LOCATION_URLS: list[str] = ["https://ipinfo.io/json", "https://ipapi.co/json/"]
TIMEOUT: aiohttp.ClientTimeout = aiohttp.ClientTimeout(total=10)
SSL_CONTEXT: ssl.SSLContext = ssl.create_default_context(cafile=certifi.where())
IP_CACHE_S: float = 3600.0  # o computador não muda de cidade toda hora
MAX_DAYS: int = 6

# Códigos de tempo da OMS (WMO) usados pelo Open-Meteo
WEATHER_CODES: dict[int, str] = {
    0: "céu limpo", 1: "quase sem nuvens", 2: "parcialmente nublado", 3: "nublado",
    45: "neblina", 48: "neblina com geada",
    51: "garoa fraca", 53: "garoa", 55: "garoa forte", 56: "garoa congelante", 57: "garoa congelante forte",
    61: "chuva fraca", 63: "chuva", 65: "chuva forte", 66: "chuva congelante", 67: "chuva congelante forte",
    71: "neve fraca", 73: "neve", 75: "neve forte", 77: "grãos de neve",
    80: "pancadas de chuva fracas", 81: "pancadas de chuva", 82: "pancadas de chuva fortes",
    85: "pancadas de neve", 86: "pancadas de neve fortes",
    95: "trovoadas", 96: "trovoadas com granizo", 99: "trovoadas com granizo forte",
}


@dataclass(frozen=True)
class _Place:
    """Um lugar com nome para mostrar e coordenadas."""

    name: str
    latitude: float
    longitude: float


class _IpLocation:
    """Guarda o lugar descoberto pelo IP, para não perguntar de novo a cada consulta."""

    def __init__(self) -> None:
        """Começa sem lugar; ele é descoberto no primeiro uso."""
        self.place: _Place | None = None
        self.found_at: float = 0.0


_ip_location: _IpLocation = _IpLocation()


@bob_tool
async def get_weather(location: str = "", days: int = 0) -> str:
    """Consulta o clima agora e a previsão do tempo de qualquer lugar do mundo.

    Args:
        location: Cidade, como "Recife" ou "Paris, França". Vazio = onde o computador do usuário está.
        days: Quantos dias de previsão além de hoje, de 0 a 6. 0 = só agora e hoje; 1 = inclui amanhã.
    """
    if not 0 <= days <= MAX_DAYS:
        raise ValueError(f"days deve ficar entre 0 e {MAX_DAYS}.")
    connector: aiohttp.TCPConnector = aiohttp.TCPConnector(ssl=SSL_CONTEXT)
    async with aiohttp.ClientSession(timeout=TIMEOUT, connector=connector) as session:
        place: _Place = await _resolve_place(session, location.strip())
        data: dict[str, Any] = await _forecast(session, place, days)
    return _describe(place, data)


async def _resolve_place(session: aiohttp.ClientSession, location: str) -> _Place:
    """Acha o lugar pedido, ou o padrão (config ou IP) quando nada foi pedido."""
    if location:
        return await _geocode(session, location)
    configured: str = Config().get("weather_location", "")
    if configured:
        return await _geocode(session, configured)
    return await _place_from_ip(session)


async def _geocode(session: aiohttp.ClientSession, location: str) -> _Place:
    """Transforma o nome de um lugar em coordenadas, usando o resto após a vírgula para desempatar."""
    city: str = location.split(",")[0].strip()
    hint: str = normalize(location.split(",", 1)[1]) if "," in location else ""
    params: dict[str, str] = {"name": city, "count": "10", "language": "pt", "format": "json"}
    data: dict[str, Any] = await _get_json(session, GEOCODING_URL, params)
    results: list[dict[str, Any]] = data.get("results") or []
    if hint:  # "Paris, França" ou "Cabo, PE": prefere o resultado desse país ou estado
        matching: list[dict[str, Any]] = [r for r in results if hint in _region_text(r)]
        results = matching or results
    if not results:
        raise ValueError(f"Não encontrei o lugar {location!r}. Tente o nome da cidade, como 'Recife' ou 'Paris, França'.")
    best: dict[str, Any] = results[0]
    parts: list[str] = [best["name"], best.get("admin1", ""), best.get("country", "")]
    name: str = ", ".join(dict.fromkeys(part for part in parts if part))  # sem repetir ("Singapura, Singapura")
    return _Place(name=name, latitude=best["latitude"], longitude=best["longitude"])


def _region_text(result: dict[str, Any]) -> str:
    """Junta estado, país e código do país de um resultado, normalizados, para comparar com a dica."""
    fields: list[str] = [result.get("admin1", ""), result.get("country", ""), result.get("country_code", "")]
    return normalize(" ".join(field for field in fields if field))


async def _place_from_ip(session: aiohttp.ClientSession) -> _Place:
    """Descobre onde o computador está pelo IP, guardando a resposta por um tempo."""
    if _ip_location.place is not None and time.monotonic() - _ip_location.found_at < IP_CACHE_S:
        return _ip_location.place
    for url in IP_LOCATION_URLS:  # se um serviço falhar, tenta o próximo
        try:
            data: dict[str, Any] = await _get_json(session, url, {})
        except ValueError:
            continue
        place: _Place | None = _place_from_ip_data(data)
        if place is not None:
            _ip_location.place = place
            _ip_location.found_at = time.monotonic()
            return place
    raise ValueError("Não consegui descobrir onde o computador está. Pergunte ao usuário qual é a cidade.")


def _place_from_ip_data(data: dict[str, Any]) -> _Place | None:
    """Lê cidade e coordenadas da resposta do ipinfo.io ou do ipapi.co."""
    latitude: float
    longitude: float
    if "loc" in data:  # ipinfo.io: "loc": "-8.05,-34.88"
        latitude, longitude = (float(value) for value in data["loc"].split(","))
    elif "latitude" in data and "longitude" in data:  # ipapi.co
        latitude, longitude = float(data["latitude"]), float(data["longitude"])
    else:
        return None
    parts: list[str] = [data.get("city", ""), data.get("region", ""), data.get("country_name", "")]
    name: str = ", ".join(part for part in parts if part) or "onde você está"
    return _Place(name=name, latitude=latitude, longitude=longitude)


async def _forecast(session: aiohttp.ClientSession, place: _Place, days: int) -> dict[str, Any]:
    """Busca o clima atual e a previsão diária do lugar."""
    params: dict[str, str] = {
        "latitude": str(place.latitude),
        "longitude": str(place.longitude),
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto",  # os dias seguem o fuso do lugar, não o do computador
        "forecast_days": str(days + 1),
    }
    return await _get_json(session, FORECAST_URL, params)


async def _get_json(session: aiohttp.ClientSession, url: str, params: dict[str, str]) -> dict[str, Any]:
    """Faz um GET e devolve o JSON, transformando falhas de rede em ValueError."""
    try:
        async with session.get(url, params=params) as response:
            response.raise_for_status()
            data: dict[str, Any] = await response.json(content_type=None)
            return data
    except (aiohttp.ClientError, TimeoutError, ValueError) as e:
        raise ValueError("O serviço de clima não respondeu. Tente de novo daqui a pouco.") from e


def _describe(place: _Place, data: dict[str, Any]) -> str:
    """Monta as frases com o clima de agora e de cada dia pedido."""
    current: dict[str, Any] = data["current"]
    daily: dict[str, Any] = data["daily"]
    text: str = (f"Agora em {place.name}: {round(current['temperature_2m'])} °C "
                 f"(sensação de {round(current['apparent_temperature'])} °C), "
                 f"{_condition(current['weather_code'])}, umidade de {current['relative_humidity_2m']}% "
                 f"e vento de {round(current['wind_speed_10m'])} km/h.")
    for i, day in enumerate(daily["time"]):
        text += " " + _describe_day(_day_name(i, day), daily, i)
    return text


def _describe_day(label: str, daily: dict[str, Any], i: int) -> str:
    """Monta a frase de um dia: tempo, mínima, máxima e chance de chuva."""
    rain: int | None = daily["precipitation_probability_max"][i]
    rain_text: str = f", com {rain}% de chance de chuva" if rain is not None else ""
    return (f"{label}: {_condition(daily['weather_code'][i])}, mínima de {round(daily['temperature_2m_min'][i])} °C "
            f"e máxima de {round(daily['temperature_2m_max'][i])} °C{rain_text}.")


def _day_name(index: int, iso_day: str) -> str:
    """Chama o dia de "Hoje", "Amanhã" ou pelo dia da semana com a data."""
    if index == 0:
        return "Hoje"
    if index == 1:
        return "Amanhã"
    day: date = date.fromisoformat(iso_day)
    return f"{WEEKDAYS[day.weekday()].capitalize()} ({day.day:02d}/{day.month:02d})"


def _condition(code: int) -> str:
    """Traduz o código de tempo da OMS para português."""
    return WEATHER_CODES.get(code, "tempo indefinido")
