import os
from pathlib import Path

from agents import Agent, OpenAIChatCompletionsModel, Runner, SessionSettings, SQLiteSession, Tool, set_tracing_disabled
from agents.result import RunResult
from openai import AsyncOpenAI

from src.agent.tools.application import close_application, is_application_running, open_application
from src.agent.tools.clock import calculate_datetime, days_between, get_datetime
from src.agent.tools.weather import get_weather
from src.agent.tools.volume import get_volume_level, set_volume_level
from src.agent.tools.system import check_battery_status, check_disk_space
from src.config import Config

set_tracing_disabled(True)


class Bob:
    """O agente: modelo do Groq, personalidade, ferramentas e memória da conversa. Sem Qt."""

    def __init__(self, config: Config) -> None:
        """Monta o agente a partir da configuração (precisa da GROQ_API_KEY)."""
        self.config: Config = config

        self.api_key: str = self._load_api_key()  # Chave da API do Groq

        self.name: str = config.get("assistant_name", "Bob")  # Nome do agente
        self.instruction: str = self._load_instruction()  # Instrução atual do agente
        self.model: str = self.config.get("model", "openai/gpt-oss-20b")  # Modelo de linguagem usado pelo agente
        self.tools: list[Tool] = self._load_tools()  # Ferramentas do agente

        self.client: AsyncOpenAI = self._load_client()  # Cliente do Groq (API compatível com a da OpenAI)

        self.agent: Agent[None] = Agent(
            name=self.name,
            instructions=self.instruction,
            model=OpenAIChatCompletionsModel(model=self.model, openai_client=self.client),
            tools=self.tools,
        )

        # Caminho fixo na raiz do projeto, não na pasta de onde se rodou; sem arquivo, a memória fica só na RAM
        memory_file: Path | str = self.config.path("memory_file") or ":memory:"
        self.session: SQLiteSession = SQLiteSession(
            "bob_memory",
            memory_file,
            session_settings=SessionSettings(limit=self.config.get("memory_limit", 20)),
        )

    async def chat(self, message: str) -> str:
        """Manda a mensagem ao agente (com o histórico) e devolve a resposta final."""
        result: RunResult = await Runner.run(
            self.agent,
            message,
            session=self.session
        )

        return str(result.final_output)

    def _load_api_key(self) -> str:
        """Lê a chave da API do Groq da variável de ambiente GROQ_API_KEY."""
        api_key: str | None = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("A variável de ambiente 'GROQ_API_KEY' não está definida.")
        return api_key

    def _load_instruction(self) -> str:
        """Lê a instrução (personalidade) do agente do arquivo configurado."""
        instruction_file: Path | None = self.config.path("instruction_file")
        if instruction_file is None or not instruction_file.exists():
            raise FileNotFoundError(f"Arquivo de instrução do agente não encontrado: {instruction_file}")
        return instruction_file.read_text(encoding="utf-8")

    def _load_tools(self) -> list[Tool]:
        """Lista as ferramentas que o modelo pode chamar."""
        return [
            get_datetime, calculate_datetime, days_between,
            get_volume_level, set_volume_level,
            check_battery_status, check_disk_space,
            open_application, close_application, is_application_running,
            get_weather,
        ]

    def _load_client(self) -> AsyncOpenAI:
        """Cria o cliente do Groq."""
        return AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.config.get("groq_base_url", "https://api.groq.com/openai/v1"),
        )
