# AGENTS.md

Instruções para quem (pessoa ou agente de IA) for mexer no código do **Bob**. Para conhecer o projeto como usuário, leia o [README.md](README.md); para entender o código arquivo por arquivo, leia o [explain.md](explain.md).

## O projeto

O Bob é um assistente de área de trabalho para **Windows**: um personagem animado, sem moldura e sempre por cima das outras janelas. Ele:
- responde em balões de fala e num chat estilo WhatsApp;
- conversa por voz, com interrupção, filtro de eco e palavras de ativação;
- usa um agente de IA com ferramentas: hora, volume, bateria, disco, abrir e fechar apps, clima.

Tudo em português do Brasil. O repositório é [AntonioNeto18/Bob](https://github.com/AntonioNeto18/Bob). O projeto já se chamou **Pingo**; o endereço antigo do GitHub redireciona para o novo.

## Stack

| Parte | Tecnologia |
|---|---|
| Linguagem | Python **3.13+** (usa genéricos do PEP 695 e `audioop-lts`) |
| Interface | PySide6 (Qt 6), animações em WebP animado |
| Agente | OpenAI Agents SDK com modelos do **Groq** (API compatível com a da OpenAI), memória em SQLite |
| Fala | RealtimeTTS com motores próprios: Kokoro no PC (`kokoro-onnx`, modelo int8 na CPU) e edge-tts (vozes da Microsoft, MP3 decodificado pelo miniaudio) como alternativa |
| Escuta | RealtimeSTT + faster-whisper no PC (GPU via `nvidia-cublas-cu12`/`nvidia-cudnn-cu12`), Google pelo SpeechRecognition como alternativa |
| Windows | pycaw (volume), psutil (processos, bateria, disco), PowerShell `Get-StartApps` (Menu Iniciar) |
| Clima | Open-Meteo e localização por IP, com aiohttp e o certificado do `certifi` |

## Arquitetura: as regras que não podem quebrar

```
main.py → src/desktop (só exibe, PySide6) → src/assistant (decide, sem Qt) → src/agent, src/voice (sem Qt)
                                                                 src/config.py (sem Qt)
```

- **PySide6 só dentro de `src/desktop/`.** `src/assistant`, `src/agent`, `src/voice` e `src/config.py` não importam Qt, para poderem ser usados no CLI ([src/cli/main.py](src/cli/main.py)) ou em outra interface.
- **A interface só exibe.** Toda decisão fica no `AssistantService` ([src/assistant/service.py](src/assistant/service.py)): o que fazer com o que foi ouvido, eco, interrupção, estados, sono. A UI chama a API pública do serviço e reage aos avisos.
- **Uma thread para as decisões.** O serviço roda tudo num loop asyncio na thread `assistant`. Qualquer coisa que venha de outra thread (microfone, fala, timers) entra com `self._call(func, *args)`, nunca mexendo no estado direto.
- **Avisos por listener, tela por sinais.** O serviço avisa pelo `AssistantListener`. O `ServiceBridge` ([src/desktop/service_bridge.py](src/desktop/service_bridge.py)) transforma cada aviso num `Signal`, que chega na thread do Qt. Aviso novo = método no `AssistantListener` + sinal e `on_...` no `ServiceBridge` + conexão em `Interface.load_connections`.
- **Configuração num lugar só.** `DEFAULTS` em [src/config.py](src/config.py); o `settings.json` do usuário (fora do Git) só guarda o que mudou. Posições de janela ficam em `WINDOW_STATE_KEYS` e sobrevivem ao "Restaurar padrão".
- **Motores trocáveis por `Protocol`.**
  - A escuta segue `SpeechToText` ([src/voice/speech_to_text.py](src/voice/speech_to_text.py)); motor novo entra em `AssistantService._make_stt`.
  - A fala segue `TextToSpeech` ([src/voice/text_to_speech.py](src/voice/text_to_speech.py)). Uma voz nova costuma ser só um motor do RealtimeTTS em [src/voice/tts_engines.py](src/voice/tts_engines.py) que entrega PCM 16 bits; ele entra em `AssistantService._make_tts`.

## Comandos

Tudo a partir da raiz do projeto, no PowerShell, com o ambiente virtual ativo (`.\venv\Scripts\Activate.ps1`).

| Para quê | Comando |
|---|---|
| Instalar o app | `pip install -r requirements.txt` |
| Instalar o app + ferramentas de desenvolvimento | `pip install -r requirements-dev.txt` |
| Rodar o app | `python main.py` |
| Conversar pelo terminal (só texto) | `python -m src.cli.main` |
| Conferir o padrão do código | `python scripts/check_style.py` |
| Conferir os tipos | `python -m mypy --ignore-missing-imports src main.py scripts` |
| Atualizar o `requirements.txt` depois de instalar algo | `pip freeze > requirements.txt` (confira o `git diff` antes de commitar) |

Os dois verificadores precisam terminar sem nenhum problema antes de qualquer commit de código. O `--ignore-missing-imports` é necessário porque `speech_recognition`, `miniaudio`, `pyaudio`, `pycaw` e `psutil` não têm stubs de tipo.

## Padrões de código

Conferidos pelo [scripts/check_style.py](scripts/check_style.py) e pelo mypy:

- **Tipo em tudo.** Todo parâmetro e todo retorno (`-> None` inclusive). Toda variável, atributo `self.x` e atributo de classe é anotado **na primeira atribuição**, até constantes e `Signal`s (`clicked: Signal = Signal()`).
  - Desempacotar uma tupla exige declarar antes: `width: int` e `height: int` numa linha cada, depois `width, height = ...`.
  - Ficam de fora: variáveis de `for`, `with`, `except` e `:=`, e os membros de `Enum`.
  - Genéricos no estilo PEP 695 (`def _with_speakers[T](...)`), `TypeAlias` para apelidos de tipo e `Literal` para opções fechadas.
- **Docstring de uma linha em toda função e classe.** A exceção são as ferramentas do agente (`@bob_tool`): docstring completa com seção `Args:`, porque o modelo lê essa descrição para decidir quando e como chamar.
- **Nada de docstring no topo do arquivo.** Se precisar explicar o arquivo, use um comentário `#`.
- **Idiomas:** nomes de código em inglês. Docstrings, comentários, textos da tela, mensagens de commit e documentação em português do Brasil.
- **Enums do Qt sempre com o nome completo**, como `Qt.AlignmentFlag.AlignTop`, porque o mypy não reconhece os curtos.
- **Comentários explicam o porquê**, não o óbvio. Siga o tom dos que já existem.
- **Logs com `print` e uma etiqueta:** `[voz]`, `[bob]`, `[config]`, `[escuta]`, `[configurações]`. Mensagem para o usuário vai por `on_notice` (vira balão), curta e amigável, pode ter emoji.
- **Erros esperados não derrubam o app.**
  - Falha de rede, microfone ou modelo: o código avisa e segue.
  - Numa ferramenta do agente, levante `ValueError` com uma mensagem clara: o modelo a recebe e repassa ao usuário. Qualquer outro erro chega ao modelo só como um aviso genérico ([src/agent/tools/\_\_init\_\_.py](src/agent/tools/__init__.py)).
- **Visual da UI centralizado** em [src/desktop/ui/style.py](src/desktop/ui/style.py) (cores, fonte, `paint_panel`, `header_button`). Não repita cores soltas.

## Receitas

**Nova configuração**
1. Acrescente a chave e o valor padrão, com um comentário curto, em `DEFAULTS` ([src/config.py](src/config.py)).
2. Acrescente um `_Field` na seção (aba) certa de `SECTIONS` ([src/desktop/ui/settings_window.py](src/desktop/ui/settings_window.py)). Escolha o `FieldKind` adequado; use `select` para valores com nome amigável.
3. Se a mudança precisa recriar algo (voz, escuta, agente), trate em `AssistantService._reload_settings`. O que é lido a cada uso não precisa de nada.
4. Acrescente uma linha na tabela do `settings.json` no README.

**Nova ferramenta do agente**
1. Escreva a função em `src/agent/tools/` com `@bob_tool`, tipos em tudo e docstring completa com `Args:`.
2. Registre em `Bob._load_tools` ([src/agent/bob.py](src/agent/bob.py)).
3. Se o comportamento do Bob precisar mudar, ajuste [src/agent/instructions.md](src/agent/instructions.md). Ele sempre responde com frases, nunca com listas.

**Nova animação do personagem**
1. Acrescente o estado em `CharacterState` ([src/desktop/ui/character_state.py](src/desktop/ui/character_state.py)).
2. Ponha o arquivo `assets/character/<estado>.webp`; o nome do arquivo vem do nome do estado.
3. Use **WebP animado**, não GIF, porque o GIF deixa a borda serrilhada.

## Como testar

O repositório ainda não tem uma pasta de testes. Teste cada mudança com scripts avulsos numa pasta temporária, fora do projeto, rodando a partir da raiz. Combine estas técnicas:

- **Interface sem abrir janela:** rode com `QT_QPA_PLATFORM=offscreen`, `QT_QPA_FONTDIR=C:/Windows/Fonts` e `PYTHONIOENCODING=utf-8`.
  - Crie a `Interface` ou a janela, clique nos botões (`button.click()`, `QTest.qWait(...)`) e confira o estado e o `settings.json`.
  - Para ver o resultado, salve `widget.grab()` como PNG.
  - A tela virtual do offscreen tem só 800 × 800: janelas grandes encolhem nela.
- **Config isolada:** use `Config(<arquivo temporário>)` ou troque o padrão com `cfg.Config.__init__.__defaults__ = (TMP,)`. Nunca use o `settings.json` real.
- **Serviço sem hardware:** troque as dependências no módulo antes de criar o serviço:
  - `svc.Bob` por um agente falso (`async def chat`);
  - `svc.RealtimeTextToSpeech` por uma voz falsa (recebe o motor; tem `name`, `load`, `speak`, `stop`, `shutdown`) que chama `on_start`/`on_level`;
  - `svc.kokoro_model_ready` por uma função que devolve `True`, para não aparecer o aviso de download;
  - `svc.GoogleSpeechToText` e `svc.RealtimeSpeechToText` por motores falsos;
  - `svc.find_microphone` por uma função que devolve um índice.
  - Depois chame os callbacks à mão e espere os efeitos com um laço de espera curto, porque tudo passa pela thread do serviço.
- **Escuta real sem microfone:**
  - gere um WAV com `RealtimeTextToSpeech(KokoroEngine()).synthesize(texto)`, que não toca nada;
  - crie `RealtimeSpeechToText(use_microphone=False)`, chame `start(...)` e entregue o áudio (24 kHz) com `feed_audio(pcm, 24000)` no ritmo real;
  - isso testa o VAD, o texto parcial e a frase final de verdade, na GPU.
- **Fala sem tocar nada:**
  - para testar o `RealtimeTextToSpeech` (boca, cancelamento, erros), use um motor falso: um `BaseEngine` que põe uma senoide na `self.queue` em pedaços, no ritmo real;
  - force o RealtimeTTS a ficar mudo trocando `TextToAudioStream.__init__` por um que passa `muted=True`. Mudo, ele não abre o alto-falante e não segura o ritmo, por isso o motor falso precisa entregar no ritmo real;
  - `synthesize(texto)` gera o áudio de verdade, com o Kokoro ou o Edge, e também não toca nada.
- **O que conferir sempre:** os dois verificadores, o caminho feliz, os erros (sem internet, sem microfone, modelo que não carrega) e as condições de corrida (ligar e desligar no meio de uma carga, eco que chega atrasado).

## Segurança e privacidade

- **Nunca leia nem mostre o `.env`.** Ele tem a `GROQ_API_KEY` do usuário. Use o [.env.example](.env.example).
- **Não faça chamadas reais ao Groq** com a chave do usuário sem perguntar. Nos testes, use um agente falso.
- **Não toque áudio nem grave o microfone** sem o usuário autorizar; use os falsos e o `feed_audio`.
- **Não abra nem feche aplicativos de verdade** no PC do usuário sem autorização.
- **Não mostre a localização do usuário:** num teste da ferramenta de clima, confira só que um lugar foi encontrado.
- **Não desligue a verificação de SSL.** A ferramenta de clima usa o pacote de certificados do `certifi` justamente para não precisar.
- **Não commite** `settings.json`, `.env`, `*.db` (memória das conversas) nem o `venv/`; todos estão no `.gitignore`.

## Git: commits e pull requests

- **Ao terminar uma tarefa, faça os commits na hora**, separados por mudança lógica. Exemplos de commits separados: dependências, motor novo, serviço, interface, documentação. Cada commit deve deixar o projeto funcionando.
- **Mensagem de uma linha só**, no formato `tipo(escopo): descrição`, em português e no imperativo do presente ("adiciona", "corrige"), sem ponto final.
  - **Sem** corpo.
  - **Sem** `Co-Authored-By`.
  - **Sem** nenhuma outra linha.
  - Exemplo: `feat(voice): motor de escuta RealtimeSTT com Whisper local`.
- **Tipos:** `feat`, `fix`, `refactor`, `docs`, `build` (dependências), `chore`, `style`, `merge`.
- **Escopos usados:** `desktop`, `ui`, `assistant`, `voice`, `agent`, `config`, `assets`, `readme`.
- **Push só quando o usuário pedir.**
  - Se o GitHub recusar por ter commits novos lá, faça `git fetch`, veja o que é e junte com `merge`.
  - Nunca use `push --force` nem reescreva commits já publicados.
- **Pull request só quando o usuário pedir.**
  1. Trabalhe numa branch `tipo/descricao` (ex.: `feat/realtime-stt`), criada a partir do `main`.
  2. Envie a branch e abra o PR em português, com o resumo do que mudou e de como foi testado.
  3. O `gh` não está instalado nesta máquina. Sem ele, envie a branch e passe o link `https://github.com/AntonioNeto18/Bob/compare/<branch>` para o usuário abrir o PR.
  4. Nunca faça o merge do PR.

## Documentação

Na mesma tarefa da mudança, atualize:
- o [README.md](README.md), escrito para quem usa e roda o projeto: funcionalidades, chaves do `settings.json` e uso;
- o [explain.md](explain.md), escrito para quem lê o código: cada classe e função relevante.

Se a tela mudou, gere de novo as capturas em [docs/telas/](docs/telas). Confira se os links e as imagens do README continuam válidos.
