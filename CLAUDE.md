# CLAUDE.md

As instruções do projeto estão no [AGENTS.md](AGENTS.md), compartilhado com outros agentes de IA. O Claude Code o carrega por esta importação:

@AGENTS.md

## Lembretes para o Claude Code

- Converse com o usuário em português, informal e direto.
- Ao terminar uma tarefa, rode `python scripts/check_style.py` e `python -m mypy --ignore-missing-imports src main.py scripts`. Teste o que mudou (veja "Como testar" no AGENTS.md) e só então faça os commits separados.
- Para push, pull request, áudio, microfone, chamadas reais ao Groq ou abrir e fechar apps, peça autorização antes. Escreva o pedido numa frase sozinha no fim da mensagem.
- Scripts de teste e capturas temporárias vão para a pasta temporária da sessão, nunca para o repositório.
