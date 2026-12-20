"""Conversa com o Pingo pelo terminal.

Uso (na raiz do projeto):
    python -m src.cli.main
"""
import asyncio

from dotenv import load_dotenv

from src.agent.pingo import Pingo
from src.config import Config

EXIT_COMMANDS = {"sair", "exit", "quit"}


async def main():
    load_dotenv()  # carrega a GROQ_API_KEY do .env
    pingo = Pingo(Config())

    print("Converse com o Pingo! Digite 'sair' para encerrar.\n")

    while True:
        try:
            user_input = input("Você: ").strip()
        except (EOFError, KeyboardInterrupt):  # Ctrl+Z/Ctrl+D ou Ctrl+C
            print()
            break

        if not user_input:
            continue
        if user_input.lower() in EXIT_COMMANDS:
            break

        try:
            response = await pingo.chat(user_input)
        except Exception as e:  # erro de rede, chave inválida etc.: avisa e continua a conversa
            print(f"[erro] {type(e).__name__}: {e}\n")
            continue

        print(f"Pingo: {response}\n")

    print("Pingo: Até logo! 👋")


if __name__ == "__main__":
    asyncio.run(main())
