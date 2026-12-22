# Conversa com o Bob pelo terminal. Uso (na raiz do projeto): python -m src.cli.main
import asyncio

from dotenv import load_dotenv

from src.agent.bob import Bob
from src.config import Config

EXIT_COMMANDS: set[str] = {"sair", "exit", "quit"}


async def main() -> None:
    """Conversa com o Bob no terminal até o usuário digitar "sair"."""
    load_dotenv()  # carrega a GROQ_API_KEY do .env
    bob: Bob = Bob(Config())

    print("Converse com o Bob! Digite 'sair' para encerrar.\n")

    while True:
        try:
            user_input: str = input("Você: ").strip()
        except (EOFError, KeyboardInterrupt):  # Ctrl+Z/Ctrl+D ou Ctrl+C
            print()
            break

        if not user_input:
            continue
        if user_input.lower() in EXIT_COMMANDS:
            break

        try:
            response: str = await bob.chat(user_input)
        except Exception as e:  # erro de rede, chave inválida etc.: avisa e continua a conversa
            print(f"[erro] {type(e).__name__}: {e}\n")
            continue

        print(f"Bob: {response}\n")

    print("Bob: Até logo! 👋")


if __name__ == "__main__":
    asyncio.run(main())
