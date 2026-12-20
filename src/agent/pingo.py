import os

from agents import Agent, OpenAIChatCompletionsModel, Runner, SessionSettings, SQLiteSession, set_tracing_disabled
from openai import AsyncOpenAI

from src.agent.tools.clock import calculate_datetime, days_between, get_datetime
from src.agent.tools.volume import get_volume_level, set_volume_level
from src.agent.tools.system import check_battery_status, check_disk_space

set_tracing_disabled(True)


class Pingo:
    def __init__(self, config):
        self.config = config

        self.api_key = self._load_api_key()  # Chave da API do Groq

        self.name = config.get("assistant_name", "Pingo")  # Nome do agente
        self.instruction = self._load_instruction()  # Instrução atual do agente
        self.model = self.config.get("model", "openai/gpt-oss-20b")  # Modelo de linguagem usado pelo agente
        self.tools = self._load_tools()  # Ferramentas do agente

        self.client = self._load_client()  # Cliente do Groq (API compatível com a da OpenAI)

        self.agent = Agent(
            name=self.name,
            instructions=self.instruction,
            model=OpenAIChatCompletionsModel(model=self.model, openai_client=self.client),
            tools=self.tools,
        )

        self.session = SQLiteSession(
            "pingo_memory",
            self.config.path("memory_file"),  # caminho fixo na raiz do projeto, não na pasta de onde se rodou
            session_settings=SessionSettings(limit=self.config.get("memory_limit", 20)),
        )

    async def chat(self, message):
        result = await Runner.run(
            self.agent,
            message,
            session=self.session
        )

        return result.final_output

    def _load_api_key(self):
        """Carrega a chave da API do Groq a partir da variável de ambiente."""
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("A variável de ambiente 'GROQ_API_KEY' não está definida.")
        return api_key

    def _load_instruction(self):
        """Carrega a instrução do agente a partir do arquivo de configuração."""
        instruction_file = self.config.path("instruction_file")
        try:
            with open(instruction_file, "r", encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            raise FileNotFoundError(f"Arquivo de instrução do agente não encontrado: {instruction_file}")

    def _load_tools(self):
        """Carrega as ferramentas do agente (se houver)."""
        return [
            get_datetime, calculate_datetime, days_between,
            get_volume_level, set_volume_level,
            check_battery_status, check_disk_space,
        ]

    def _load_client(self):
        """Cria o cliente do Groq."""
        return AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.config.get("groq_base_url", "https://api.groq.com/openai/v1"),
        )
