# Como o Bob funciona por dentro

Guia de estudo do código: o que cada arquivo, classe e função faz, como as peças conversam e o que dá para reaproveitar fora da interface (no CLI, por exemplo).

---

## 1. Visão geral: as camadas

```
            main.py (desktop)                 src/cli/main.py (terminal)
                  │                                     │
                  ▼                                     │
  ┌──────────────────────────────┐                      │
  │ src/desktop  (PySide6)       │  só EXIBE            │
  │  Interface, ServiceBridge,   │                      │
  │  ui/ (Character, Dialog...)  │                      │
  └──────────────┬───────────────┘                      │
                 │ chama métodos / recebe avisos         │
                 ▼                                       │
  ┌──────────────────────────────┐                      │
  │ src/assistant  (sem Qt)      │  DECIDE              │
  │  AssistantService            │                      │
  └───────┬──────────────┬───────┘                      │
          ▼              ▼                               ▼
  ┌──────────────┐ ┌──────────────────┐        ┌──────────────┐
  │ src/agent    │ │ src/voice        │        │ src/agent    │
  │ Bob + tools│ │ STT, TTS, eco,   │        │ Bob        │
  │ (sem Qt)     │ │ boca (sem Qt)    │        └──────────────┘
  └──────────────┘ └──────────────────┘
          ▲              ▲
          └────────────── src/config.py (Config) ──────────────┘
```

A regra principal: **só `src/desktop` importa PySide6**. Tudo que é decisão (quando falar, quando mostrar a resposta, o que fazer com o que o microfone ouviu) mora no `AssistantService`, que não sabe que existe uma janela.

| Pacote | Depende de Qt? | Pode ser usado no CLI? |
|---|---|---|
| `src/config.py` | não | sim (já é) |
| `src/agent/` | não | sim (o CLI usa o `Bob` direto) |
| `src/voice/` | não | sim (STT e TTS funcionam sozinhos) |
| `src/assistant/` | não | sim, ver a [seção 6](#6-reaproveitando-no-cli) |
| `src/desktop/` | **sim** | não |

---

## 2. Pontos de entrada

### Desktop: [main.py](main.py)

```python
load_dotenv()                      # lê o .env e coloca GROQ_API_KEY nas variáveis de ambiente
app = QApplication(sys.argv)       # o "motor" do Qt: precisa existir antes de qualquer janela
window = Interface()               # monta tudo (config, personagem, serviço...)
window.show()
sys.exit(app.exec())               # entra no loop de eventos do Qt até o usuário clicar em "Sair"
```

`load_dotenv()` roda no nível do módulo (antes do `if __name__`), então a chave já está carregada quando o `Bob` é criado.

### Terminal: [src/cli/main.py](src/cli/main.py)

Rodado com `python -m src.cli.main` (o `-m` faz o Python tratar a raiz do projeto como base dos imports `src.…`).

- `main()` é `async`: cria um `Bob(Config())` e fica num loop `input()` → `await bob.chat(...)` → `print`.
- `EXIT_COMMANDS`: "sair", "exit", "quit" encerram.
- `except (EOFError, KeyboardInterrupt)`: Ctrl+C ou Ctrl+Z também saem sem traceback.
- `except Exception` em volta do `chat`: erro de rede ou de chave não derruba a conversa, só avisa.
- `asyncio.run(main())`: cria o loop asyncio, roda a conversa e fecha o loop no fim.

---

## 3. O fluxo da aplicação

### 3.1 Inicialização (desktop)

1. `Interface.__init__` cria **um** `Config` e passa para todo mundo (personagem, balões, serviço). Assim todos leem e gravam no mesmo `config.json`.
2. Cria `Character`, `DialogStack` e `Chat` (as peças visuais). O chat já é posicionado no canto inferior esquerdo, mas começa escondido.
3. Cria o `ServiceBridge` e o `AssistantService(config, bridge)`. O serviço vai avisar a ponte, e a ponte vira sinais do Qt.
4. Liga `aboutToQuit` → `service.shutdown`, para as threads pararem ao fechar.
5. Configura a janela (sem moldura, transparente, sempre por cima, fora da barra de tarefas), monta o layout, conecta os sinais e posiciona no canto.
6. `service.start()`: sobe a thread do serviço e, se "Ouvir" estava marcado da última vez, liga o microfone.

### 3.2 As threads

| Thread | Quem cria | O que roda |
|---|---|---|
| principal (Qt) | `QApplication` | toda a interface: desenhar, mouse, balões |
| `assistant` | `AssistantService` | o loop asyncio: **todas as decisões** e o agente (`await bob.chat`) |
| `speech` | `AssistantService` (`ThreadPoolExecutor` de 1) | primeiro carrega a voz (`load`, o Kokoro leva alguns segundos); depois `speak`, que bloqueia enquanto toca. O RealtimeTTS cria por dentro uma thread que gera as frases e outra que toca |
| `tts-cancel` | `RealtimeTextToSpeech` | uma por fala: confere a cada 50 ms se a fala foi cancelada e para o RealtimeTTS |
| `listen` | `RealtimeSpeechToText` | o laço `recorder.text()`: espera cada frase e entrega o texto. O RealtimeSTT cria por dentro mais threads (VAD, texto parcial) e um **processo** que lê o microfone |
| escuta (Google) | `SpeechRecognition` (`listen_in_background`) | só com `stt_engine = "google"`: captura do microfone e envio ao Google |
| `listen-start` | `AssistantService` | liga a escuta: carrega e aquece o Whisper (~10 s) ou calibra o microfone do Google (~0,5 s), depois some |
| `listen-stop` | `RealtimeSpeechToText` | fecha o RealtimeSTT sem travar quem desligou. **Não é daemon**: ao sair do app, o Python espera ela fechar o processo do microfone |
| `asyncio.to_thread` | o SDK do agente | ferramentas síncronas do agente |

Por que tudo de decisão numa thread só? Porque o estado (`_state`, `_speech_pending`, `_playing`...) é alterado por eventos que chegam de várias threads (microfone, fala, agente). Em vez de usar travas (locks), cada evento é **agendado** na thread `assistant` com `_call(...)`, e lá eles rodam um de cada vez.

### 3.3 Pergunta digitada, com voz ligada

```
Chat (Enter ou ➤)
  └─ submitted(str) ──► service.send(text)                         [thread Qt]
                          └─ _call(_on_user_message)  ──►           [thread assistant]
                               ├─ listener.on_user_message ──► bridge ──► Interface.show_user_message (mensagem azul no chat, sem balão)
                               ├─ _set_state(THINKING)     ──► bridge ──► Interface.on_state_changed ("..." em cima do Bob, "digitando..." no chat, animação pensando)
                               └─ create_task(_ask(text))
                                    └─ await bob.chat(text)   (Groq + ferramentas)
                                    └─ voz ligada: guarda em _speech_pending e manda _speak para a thread speech
_speak (thread speech)
  └─ RealtimeTextToSpeech.speak(...)
       ├─ o Kokoro gera a primeira frase (~1,5 s) e o RealtimeTTS já toca enquanto gera as outras
       ├─ on_start ─► _call(_on_speech_started) ─► estado SPEAKING + on_answer ─► Interface: tira "...", mostra resposta, liga a boca
       ├─ on_level (a cada ~43 ms) ─► MouthFollower ─► listener.on_mouth ─► Character.set_mouth
       └─ fim ─► _call(_on_speech_finished) ─► estado IDLE ─► Interface: boca desligada, animação parada
```

Com a voz desligada, `_ask` chama direto `_show_answer(answer, IDLE)`: o "..." sai e a resposta aparece na hora.

### 3.4 Pergunta falada

O motor de escuta chama `on_text` na thread dele → `_call(_on_heard, text, stt)` → na thread do serviço, `_on_heard` ignora texto de uma escuta que já foi trocada (`stt is not self._stt`), apaga o texto parcial e decide:

Ele escuta tudo, sem precisar de palavra de ativação. As palavras de ativação (`wake_words` no config: "Bob", "Ei Bob", "Ok Bob"...) só servem para furar o filtro de eco: `_wake_command(text)` devolve o pedido que vem depois delas, ou `None` se a frase não começa com uma.

1. Se ele está falando, esperando o áudio ficar pronto, ou falou há menos de 3 s:
   - comando de parar ("para", "Bob, chega", "Ei Bob, para") → `_stop_speech()` e fim;
   - sem palavra de ativação e parecido com a própria voz → é eco, ignora;
   - senão é você interrompendo → `_stop_speech()` e segue. Se você disse só "Bob", ele para e espera o pedido.
2. Se ainda está pensando na pergunta anterior → ignora.
3. Senão → `_on_user_message(text)`, igual à pergunta digitada.

Enquanto você fala, o RealtimeSTT manda o texto parcial (`on_partial`) → `_call(_on_partial, text, stt)`. Ele só vai para a tela (`on_partial_text`) se `stt_partial` estiver ligado, se não estiver pensando, e se não for hora de eco (falando ou até 3 s depois), a menos que comece com uma palavra de ativação. Assim o eco do Bob não aparece como se fosse você falando.

### 3.5 Clique no Bob

`Interface.on_character_clicked` balança o personagem e pergunta `service.interrupt()`:
- devolveu `True`: havia fala (ou voz sendo gerada) e ela foi interrompida, então para por aí;
- devolveu `False`: abre ou fecha a janela de chat.

O chat também fecha pelo X do cabeçalho.

### 3.6 Encerramento

"Sair" → `QApplication.quit` → sinal `aboutToQuit` → `service.shutdown()`: para o microfone, cancela a fala, libera a voz (o que cancela um download do Kokoro em andamento), espera a thread de fala, espera até 5 s uma resposta do agente em andamento, para o loop e o fecha.

---

## 4. Arquivo por arquivo

### 4.1 [src/config.py](src/config.py): configuração (sem Qt, reaproveitável)

- `BASE_DIR`: raiz do projeto. Se o app estiver empacotado (PyInstaller, `sys.frozen`), é a pasta do `.exe`; senão, dois níveis acima deste arquivo. Por isso os caminhos funcionam de qualquer pasta de onde você rode.
- `DEFAULTS`: todas as opções com o valor padrão. Só tipos que o JSON aceita (caminhos ficam como texto).

**Classe `Config`**
- `__init__(config_file)`: guarda o caminho e já carrega os dados.
- `WINDOW_STATE_KEYS`: as posições das janelas (`position`, `chat_position`). Não são preferências, então "Restaurar padrão" as mantém.
- `load_config()`: `copy.deepcopy(DEFAULTS)` faz uma **cópia** completa (alterar `data`, inclusive listas e dicionários como `wake_words` e `apps`, não altera `DEFAULTS`); depois `data.update(json...)` sobrepõe com o que estiver salvo. JSON quebrado não derruba o app: avisa e usa os padrões.
- `save_config()`: grava tudo. `ensure_ascii=False` mantém acentos legíveis no arquivo.
- `get(key, default)` / `set(key, value)`: `set` salva no disco na hora.
- `update(values)`: muda várias chaves e salva uma vez só. Usado pelo **Aplicar** das configurações.
- `restore_defaults()`: volta tudo para `DEFAULTS`, mantendo `WINDOW_STATE_KEYS`. Usado pelo **Restaurar padrão**.
- `unset(key)`: apaga a chave (volta ao padrão, se houver). Usado no "Voltar para o canto".
- `path(key)`: transforma um caminho relativo salvo na config em caminho absoluto a partir do `BASE_DIR`.

### 4.2 [src/agent/](src/agent/): o agente (sem Qt, reaproveitável)

#### [bob.py](src/agent/bob.py): classe `Bob`

- `set_tracing_disabled(True)`: o SDK tentaria mandar rastros para a OpenAI; não usamos.
- `__init__(config)`:
  - `_load_api_key()`: lê `GROQ_API_KEY`; sem ela, levanta `ValueError` (o serviço transforma isso em "Ops, não consegui pensar").
  - `_load_instruction()`: lê [instructions.md](src/agent/instructions.md) (a personalidade).
  - `_load_tools()`: a lista de ferramentas que o modelo pode chamar.
  - `_load_client()`: `AsyncOpenAI` apontando para o Groq (a API do Groq imita a da OpenAI).
  - `Agent(..., model=OpenAIChatCompletionsModel(model, openai_client))`: **essa linha é a que faz usar o Groq**. Se `model` fosse só um texto, o SDK mandaria para a OpenAI.
  - `SQLiteSession(...)`: memória da conversa em `bob_memory.db`; `SessionSettings(limit=20)` manda só as últimas 20 mensagens para o modelo.
- `async chat(message)`: `Runner.run` faz o ciclo completo (modelo → chama ferramenta → modelo de novo...) e devolve `final_output`, o texto final.

Atenção: o cliente `AsyncOpenAI` fica preso ao loop asyncio em que foi usado pela primeira vez. Por isso o serviço cria o `Bob` **dentro** do seu loop e usa sempre o mesmo loop.

#### [tools/\_\_init\_\_.py](src/agent/tools/__init__.py)

- `bob_tool(func)`: decorador que transforma uma função Python em ferramenta do agente.
  - `strict_mode=has_params`: ferramenta **sem** parâmetros usa schema não estrito. O Groq rejeita schema estrito com `properties` vazio (foi o erro 400 "required present but properties missing").
  - `failure_error_function=_tool_error`: decide o que o modelo recebe quando a ferramenta falha.
- `_tool_error(ctx, error)`: `ValueError` é erro "nosso" (ex.: "Volume inválido") e a mensagem vai para o modelo, que pode corrigir e tentar de novo; outros erros viram um aviso genérico, para não vazar detalhes internos.

#### [tools/clock.py](src/agent/tools/clock.py): data e hora

As funções com `@bob_tool` são as que o modelo vê; os docstrings (com a seção `Args:`) viram a descrição que o modelo lê. A lógica fica nas funções `_privadas`.
- `get_datetime(field)`: `field` é um `Literal`, então o modelo só pode escolher valores válidos ("completo", "hora", "dia_da_semana"...).
- `calculate_datetime(years, months, weeks, days, hours, minutes, from_date)`: soma ou subtrai tempo; negativos vão para o passado.
- `days_between(target_date, from_date)`: "faltam N dias" / "já se passaram N dias" / "é hoje".
- `_describe(moment, field)`: formata em português usando `WEEKDAYS` e `MONTHS` (sem depender do idioma do Windows).
- `_shift(...)`: anos e meses pelo calendário. `min(base.day, monthrange(...)[1])` evita data impossível (31/01 + 1 mês = 28/02 ou 29/02). Semanas, dias, horas e minutos são somados com `timedelta`.
- `_parse(text)`: tenta cada formato de `DATE_FORMATS`; se nenhum servir, `ValueError` com o formato certo (o modelo lê e tenta de novo).

#### [tools/volume.py](src/agent/tools/volume.py): volume do Windows

- `get_volume_level()` / `set_volume_level(level)`: ler e ajustar. `set` valida 0–100 com `ValueError`.
- `_with_speakers(action)`: `comtypes.CoInitialize()` / `CoUninitialize()`. O SDK roda ferramentas síncronas em outra thread (`asyncio.to_thread`), e o COM do Windows precisa ser iniciado em **cada** thread que o usa.
- `_call(action)`: `AudioUtilities.GetSpeakers().EndpointVolume` (API nova do pycaw).
- `_read(speakers)`: converte para valores Python comuns (`round(... * 100)`, `bool(...)`), para nenhum objeto COM sair da thread.
- `_describe(level, muted)`: monta a frase.

#### [tools/system.py](src/agent/tools/system.py): bateria e disco

- `check_battery_status()`: `psutil.sensors_battery()` é `None` em desktop sem bateria. `secsleft` pode ser "desconhecido" ou "ilimitado" (na tomada); só mostra o tempo quando é um número de verdade.
- `check_disk_space(drive)`: sem `drive`, lista todos; com `drive`, valida e mostra as unidades disponíveis se não existir.
- `_list_drives()`: `if p.fstype` ignora unidades sem sistema de arquivos (leitor de CD vazio).
- `_normalize_drive(drive)`: aceita "c", "C:", "c:\\" ou "C:/" e devolve "C:\\".
- `_describe_drive`, `_format_size` (GB/TB), `_format_duration` (ex.: "1h05min").

#### [tools/application.py](src/agent/tools/application.py): abrir, fechar e ver se um app está aberto

- `open_application(name)`, `close_application(name, force)` e `is_application_running(name)`: as ferramentas. São `async` e rodam a parte lenta com `asyncio.to_thread`, para não travar o loop do serviço.
- De onde vêm os apps: o Menu Iniciar do Windows. `START_APPS_SCRIPT` roda no PowerShell e devolve `Get-StartApps` (nome e AppID de todo app, inclusive os da Microsoft Store) e o alvo de cada atalho `.lnk`, que diz o executável dos programas comuns.
- `_StartMenu`: guarda essa lista, porque lê-la leva 1–5 s. Ela é lida em segundo plano assim que o módulo é importado (`_preload`) e relida se um app não for encontrado e a lista tiver mais de `REFRESH_AFTER_S`.
- `_find_app(name)`: primeiro troca o nome pelo apelido do config (`"apps"`, ex.: "calculadora" → "Calculator", útil porque o Windows pode estar em inglês); depois procura no Menu Iniciar; por fim aceita um apelido que aponte para um `.exe`. Se não achar, o erro sugere nomes parecidos (`difflib`).
- `_match(query, apps)`: o app precisa ter todas as palavras pedidas; ganha o que tem menos palavras sobrando ("chrome" escolhe "Google Chrome", não "Chrome Remote Desktop"). Empate vira erro pedindo para o modelo perguntar qual.
- `_make_app(...)`: abrir é sempre `os.startfile("shell:AppsFolder\\<AppID>")`, como clicar no Menu Iniciar. Para achar o processo, guarda o executável (programas comuns) ou a família do pacote (apps da Store).
- `_processes(app)` / `_belongs(...)`: acham os processos do app pelo nome do executável ou, nos apps da Store, pela pasta `WindowsApps\<pacote>_..._<publicador>`. O próprio Bob nunca entra na lista.
- `_close(name, force)`: `taskkill` **sem** `/F` pede para fechar, como clicar no X (o app pode perguntar se quer salvar); com `force` mata o processo. Espera até `CLOSE_TIMEOUT_S`. Processos em `PROTECTED` (explorer.exe, svchost.exe...) nunca são fechados.

#### [tools/weather.py](src/agent/tools/weather.py): clima de qualquer lugar

- `get_weather(location, days)`: clima de agora e previsão de hoje até 6 dias à frente, pelo Open-Meteo (grátis e sem chave). `async`, com `aiohttp`, então não trava o loop do serviço.
- `_resolve_place(...)`: lugar pedido → `weather_location` do config → localização pelo IP (`_place_from_ip`). O IP às vezes cai na cidade do provedor; nesse caso, preencha `weather_location`.
- `_geocode(session, location)`: nome → coordenadas pela busca de cidades do Open-Meteo, em português. O que vem depois da vírgula ("Paris, França", "Cabo, PE") desempata entre cidades com o mesmo nome.
- `_place_from_ip(session)`: tenta ipinfo.io e, se falhar, ipapi.co. Guarda o resultado por `IP_CACHE_S` (`_IpLocation`).
- `_forecast(...)`: pede o clima atual e o diário com `timezone=auto`, para "hoje" e "amanhã" seguirem o fuso do lugar.
- `_get_json(...)`: qualquer falha de rede vira `ValueError` com uma mensagem simples, que o modelo pode repassar.
- `_describe`, `_describe_day`, `_day_name`, `_condition`: montam as frases; `WEATHER_CODES` traduz os códigos de tempo da OMS.

### 4.3 [src/voice/](src/voice/): ouvir e falar (sem Qt, reaproveitável)

#### [speech_to_text.py](src/voice/speech_to_text.py): `SpeechToText` e `GoogleSpeechToText`

**`SpeechToText`** é um `Protocol`: o que o serviço espera de qualquer motor de escuta. Tem `language`, `is_listening`, `start(on_text, on_error, on_partial)` e `stop()`. Os dois motores seguem esse formato sem herdar de nada.

**`GoogleSpeechToText`**: o motor antigo, pelo reconhecedor do Google. Não tem texto parcial: ignora `on_partial`.
- `__init__(language, pause_threshold, phrase_time_limit, device_index)`: `pause_threshold=0.8` = 0,8 s de silêncio encerra a frase. `dynamic_energy_threshold=True` se adapta ao barulho do ambiente. `device_index=None` usa o microfone padrão.
- `is_listening`: `True` enquanto a escuta contínua está ligada.
- `start(on_text, on_error, on_partial)`: calibra com o ruído de fundo (`adjust_for_ambient_noise`) e chama `listen_in_background`, que cria a thread de escuta. `on_text` é chamado **naquela thread**. Sem microfone, levanta `OSError`.
  - `on_audio` (função interna): cada frase captada vai para `_recognize`.
- `stop()`: para a escuta (`wait_for_stop=False` não trava quem chamou).
- `listen_once(timeout)`: escuta **uma** frase e devolve o texto (bloqueia). Bom para um CLI por voz.
- `transcribe_file(path)`: transcreve um WAV (usado nos testes de eco).
- `_recognize(audio, on_error)`: `recognize_google`. `UnknownValueError` (barulho, fala incompreensível) → `None`; `RequestError` (sem internet) → `on_error`, ou levanta se não houver `on_error`.
- `paused`: sobrou da versão antiga (pausava durante a fala). O serviço não usa mais, porque a escuta precisa continuar para dar para interromper.

#### [realtime_speech_to_text.py](src/voice/realtime_speech_to_text.py): classe `RealtimeSpeechToText`

O motor padrão: o [RealtimeSTT](https://github.com/KoljaB/RealtimeSTT) cuida do microfone, de saber quando você começa e para de falar (VAD) e do texto parcial; o Whisper (faster-whisper) transcreve **no próprio PC**.

- `register_cuda_libraries()`: o Whisper na GPU precisa do cuBLAS e do cuDNN do CUDA 12. Eles vêm pelos pacotes `nvidia-cublas-cu12` e `nvidia-cudnn-cu12` do pip, numa pasta que o Windows não procura. A função registra essas pastas com `os.add_dll_directory` e no `PATH`, porque o ctranslate2 carrega as DLLs só na primeira transcrição.
- `whisper_language(language)`: "pt-BR" vira "pt", o formato do Whisper.
- `__init__(language, model, device_index, pause_threshold, use_microphone)`: só guarda as opções. `use_microphone=False` faz o áudio chegar por `feed_audio` (usado nos testes, sem gravar nada).
- `start(on_text, on_error, on_partial)`: **bloqueia** ~10 s, por isso o serviço chama numa thread à parte.
  - `_load_models()` carrega os dois modelos;
  - `_create_recorder(...)` cria o `AudioToTextRecorder`;
  - por fim sobe a thread `listen`.
  - Se `stop()` for chamado durante a carga, `_generation` muda, e o `start` desiste sem ligar o microfone.
  - Erro de carga sobe como exceção (o serviço então tenta o Google).
- `stop()`: marca como parado e fecha o gravador na thread `listen-stop` (`abort()` + `shutdown()`). Essa thread **não é daemon**: o RealtimeSTT lê o microfone num processo filho que não é daemon no Windows, e se o app saísse sem fechá-lo, o Python ficaria esperando para sempre.
- `feed_audio(pcm, sample_rate)`: entrega áudio no lugar do microfone.
- `_load_models()`: tenta a GPU (`cuda`, `float16`) e, se der qualquer erro (sem placa NVIDIA, sem as DLLs, pouca memória), a CPU (`int8`). Guarda em `device` qual ficou.
- `_load_models_on(device, compute_type)`: cria o modelo da frase final (`model`, `beam_size` 5) e o do parcial (`PARTIAL_MODEL = "tiny"`, `beam_size` 3), pelo adaptador do próprio RealtimeSTT (`create_transcription_engine`). Faz uma transcrição de 1 s de silêncio para aquecer: a primeira na GPU leva ~3 s.
  - **Por que carregar os modelos aqui, e não deixar o RealtimeSTT criar?** Ele só usa a GPU se `torch.cuda.is_available()`, e o PyTorch do PyPI para Windows é só de CPU. Passando os modelos prontos como `transcription_executor` e `realtime_transcription_executor`, a GPU funciona sem o PyTorch com CUDA (~2,5 GB a mais), e não há processo extra de transcrição.
- `_create_recorder(...)`: o `AudioToTextRecorder`. Opções principais:
  - `on_realtime_transcription_stabilized` para o parcial (a versão "estabilizada" pisca menos);
  - `post_speech_silence_duration` = 0,8 s, igual ao Google;
  - `no_log_file=True`, senão ele cria um `realtimesst.log` na pasta atual;
  - `spinner=False`.
- `_listen(...)`: o laço da thread `listen`. `recorder.text()` espera a próxima frase. Se der erro com a escuta ainda ligada, marca como parada **antes** de chamar `on_error`. Assim o serviço vê que ela não está mais ouvindo, desliga a opção e avisa `MIC_ERROR`.

#### [microphones.py](src/voice/microphones.py): microfones do Windows

- `list_microphones()`: nomes das entradas de áudio, para a janela de configurações.
- `find_microphone(name)`: o índice do PyAudio desse nome, ou `None` (vazio ou desconectado = o padrão). O config guarda o **nome**, porque o índice muda quando um aparelho é plugado ou tirado.
- `_input_devices()`: só a API de áudio padrão do Windows, porque cada aparelho aparece uma vez por API (MME, DirectSound, WASAPI...). Também tira o "Microsoft Sound Mapper", que não é um aparelho.

#### [text_to_speech.py](src/voice/text_to_speech.py): `TextToSpeech` e as funções da fala

**`TextToSpeech`** é um `Protocol`, como o `SpeechToText`: o que o serviço espera de uma voz. Tem `name`, `load()`, `speak(text, on_start, on_level, cancel)`, `stop()`, `synthesize(text)` e `shutdown()`.

- `_EMOJI`: regex que tira emojis e símbolos (senão a voz leria "relógio despertador").
- `split_sentences(text, min_chars=25)`: divide em frases em `.`, `!`, `?` e `…`. Frases com menos de 25 letras são juntadas à seguinte, porque cada pedaço é gerado de uma vez (no Edge, cada pedido tem ~1 s de custo fixo).
- `clean(text)`: tira emojis e espaços sobrando.
- `level(chunk)`: volume médio de um trecho de PCM 16 bits, de 0 a 1 (a boca).

#### [realtime_text_to_speech.py](src/voice/realtime_text_to_speech.py): classe `RealtimeTextToSpeech`

A voz que o serviço usa: o [RealtimeTTS](https://github.com/KoljaB/RealtimeTTS) com um dos motores de [tts_engines.py](src/voice/tts_engines.py). O RealtimeTTS gera uma frase por vez e já toca a primeira enquanto gera as outras.

- `__init__(engine)`: só guarda o motor. `_stop` é o pedido de parada geral; `_cancel` é o que vale para a fala atual.
- `name`: o nome do motor (`"kokoro"` ou `"edge"`). O serviço usa para decidir o plano B.
- `load()`: carrega o motor e cria o `TextToAudioStream`. **Bloqueia** (o Kokoro baixa o modelo na primeira vez e leva alguns segundos para carregar). Erro sobe como exceção. Uma trava impede carregar duas vezes. Duas opções importam:
  - `tokenizer="rule-based"`: o padrão (`nltk`) baixaria dados do NLTK pela internet na primeira fala;
  - `frames_per_buffer=1024`: o som sai em pedaços de ~43 ms, o que dá para medir o volume e parar no meio.
- `speak(text, on_start, on_level, cancel)`: **bloqueia** até terminar. Se `load()` ainda não rodou, carrega antes.
  - `cancel`: um `threading.Event` só desta fala. O serviço usa isso para cancelar uma fala que ainda está na fila, sem risco de um "pare" antigo cancelar a próxima. Sem `cancel` (uso simples, como num CLI), usa o `_stop` interno e o limpa antes.
  - `begin` (função interna): o RealtimeTTS avisa quando o primeiro pedaço vai sair, e aí chega o `on_start`, uma vez só (é quando a resposta aparece na tela).
  - `chunk` (função interna): o RealtimeTTS chama logo depois de `stream.write`, e nessa hora é o pedaço **anterior** que está saindo do alto-falante. Por isso reporta o volume do anterior (isso deixa a boca mais sincronizada). No fim, `on_level(0.0)` fecha a boca.
  - Se nenhum som saiu e o motor registrou um erro (ex.: sem internet no Edge), levanta `RuntimeError`. O RealtimeTTS só escreve o erro no log, então o motor guarda o erro em `error`.
- `stop()`: pode ser chamado de qualquer thread.
- `synthesize(text)`: só gera o áudio (PCM 16 bits, mono, 24 kHz), com o RealtimeTTS mudo. Usado nos testes e para gerar amostras.
- `shutdown()`: para a fala e chama `engine.shutdown()` (no Kokoro, cancela um download em andamento).
- `_play(text, on_start, on_chunk, cancel, muted)`: o `feed` e o `play` do RealtimeTTS.
  - `tokenize_sentences=split_sentences`: as frases são divididas como antes.
  - `minimum_first_fragment_length=25`: o RealtimeTTS solta a primeira parte já na primeira vírgula, para começar logo, mas não deixa ela ser só "Oi,".
  - `watch` (função interna, thread `tts-cancel`): a cada 50 ms confere o `cancel` e chama `stream.stop()`, que para o som na hora.
- `_stream_started()` / `_chunk_played(pcm)`: repassam os avisos do RealtimeTTS para a fala atual (o stream é criado uma vez só, e cada fala tem os próprios callbacks).

#### [tts_engines.py](src/voice/tts_engines.py): motores `KokoroEngine` e `EdgePcmEngine`

Motores do RealtimeTTS (`BaseEngine`): cada um transforma uma frase em PCM 16 bits mono 24 kHz e o põe na `queue` que o RealtimeTTS toca. Os motores que vêm no RealtimeTTS não servem: o Kokoro dele exige Python < 3.13, e o Edge dele entrega MP3 para o `mpv` (que o Windows não tem), sem volume por pedaço para a boca.

- `rate_to_speed(rate)`: a velocidade do Edge ("+20%") vira a do Kokoro (1.2), entre 0,5 e 2. Um valor inválido vira 1.
- `kokoro_model_ready()`: se os arquivos do Kokoro já estão em `%USERPROFILE%\.cache\bob\kokoro`. O serviço usa para avisar o download.
- `ensure_kokoro_model(folder, cancel)`: baixa o que faltar da release `model-files-v1.0` do kokoro-onnx (`kokoro-v1.0.int8.onnx`, ~90 MB, e `voices-v1.0.bin`, ~28 MB). Usa o `certifi`, como a ferramenta de clima. Baixa num `.part` e só renomeia no fim, para um download interrompido não virar um modelo quebrado. Confere o `cancel` a cada 1 MB.
  - **Por que o int8, e não o fp32?** Medido na CPU: o int8 gera ~5,5 vezes mais rápido que o tempo real e começa a falar em ~1,5 s; o fp32 gera só no tempo real e leva ~2,6 s para começar. Aos ouvidos, a voz é a mesma.
- **`KokoroEngine(voice, speed)`**: a voz no próprio PC, pelo `kokoro-onnx` (onnxruntime na CPU, com o espeak-ng embutido para a pronúncia).
  - `post_init()`: o RealtimeTTS chama `BaseEngine.__init__` **depois** do `__init__` da subclasse (pela metaclasse) e então `post_init`. Por isso o `engine_name` é definido aqui.
  - `load()`: baixa o modelo se precisar, carrega e confere se a voz existe (`pm_alex`, `pm_santa`, `pf_dora` em pt-BR).
  - `synthesize(text)`: `create(text, voice, speed, lang="pt-br")` devolve amostras `float32`, que viram `int16` na fila. Se a fala foi parada, devolve `True` mesmo assim: com `False`, o RealtimeTTS espera 0,2 s para tentar de novo.
  - `shutdown()`: cancela um download em andamento e solta o modelo.
- **`EdgePcmEngine(voice, rate, pitch)`**: as vozes neurais da Microsoft, pela internet.
  - `synthesize(text)`: baixa o MP3 (`_download`, que desiste se a fala for parada) e decodifica com o `miniaudio`. Erros (sem internet, serviço fora do ar) ficam em `error`.

#### [interruption.py](src/voice/interruption.py): eco e comandos de parar

- `STOP_COMMANDS`: frases que só mandam calar.
- `ECHO_THRESHOLD = 0.75`: se 75% das palavras ouvidas estão na fala do Bob, é eco. Medido com transcrições reais: eco dá 0,8–1,0, e perguntas suas reaproveitando palavras da resposta dão perto de 0,6.
- `normalize(text)`: minúsculas, sem acentos, só letras, números e espaços. "Bob, Que HORAS são?" vira "bob que horas sao".
- `looks_like_echo(heard, spoken)`: proporção das palavras ouvidas que aparecem na fala do Bob.
- `_words(text)`: tira números da comparação, porque o Google reescreve ("14:05" vira "2:05 da tarde").
- `strip_wake_word(heard, wake_words)`: se a frase começa com uma palavra de ativação, devolve o resto normalizado ("Ei, Bob! Abre o Spotify" → "abre o spotify"; só "Bob" → ""); senão `None`. Testa a mais longa primeiro ("ei bob" antes de "bob"). Só vale no começo: "o Bob é legal" e "bobagem" não ativam.
- `is_stop_command(heard, assistant_name)`: remove o nome do começo ("Bob, para" → "para") e confere na lista. "para o natal faltam quantos dias" **não** é comando, porque compara a frase inteira.

#### [lip_sync.py](src/voice/lip_sync.py): classe `MouthFollower`

Transforma volume em abertura de boca (0 a 1). Um por fala.
- `_peak`: o volume mais alto recente, que baixa devagar (`PEAK_DECAY`). A escala se adapta a cada voz.
- `update(level)`:
  - abaixo de `SILENCE`, a boca fecha (pausas entre palavras);
  - `level / (peak * 0.6)`: com 60% do pico, a boca já abre toda;
  - abre na hora (sílabas são rápidas) e fecha aos poucos (`FALL`), para não tremer.

### 4.4 [src/assistant/](src/assistant/): as regras (sem Qt, reaproveitável)

#### [state.py](src/assistant/state.py): `AssistantState`

- `IDLE`: esperando.
- `THINKING`: recebeu pergunta e a resposta ainda não saiu (agente pensando **ou** voz sendo gerada).
- `SPEAKING`: o som está saindo.

#### [service.py](src/assistant/service.py): `AssistantListener` e `AssistantService`

**`AssistantListener`**: a "lista de avisos" que o serviço dá. Cada método é vazio; quem exibe sobrescreve o que precisa. São chamados **nas threads do serviço**.
- `on_user_message(text)`: mostrar a mensagem do usuário.
- `on_state_changed(state)`: novo estado.
- `on_answer(text)`: resposta para mostrar (com voz, chega quando o som começa).
- `on_notice(text)`: recado que não é resposta (erro de microfone, erro do agente).
- `on_mouth(openness)`: abertura da boca, ~23 vezes por segundo.
- `on_listening_changed(enabled)`: a escuta ligou ou desligou.
- `on_sleeping_changed(sleeping)`: ele dormiu ou acordou.
- `on_partial_text(text)`: o que você está falando, antes de a frase terminar. `""` apaga.

**`AssistantService`**, atributos do `__init__`:
- `_state`: estado atual.
- `_bob`: o agente, criado na primeira pergunta e já dentro do loop.
- `_speech_pending`: resposta esperando o áudio ficar pronto.
- `_speech_cancel`: o `Event` da última fala pedida.
- `_playing`: o `Event` da fala cujo **som está saindo agora** (`None` = calado). Guardar o `Event` em vez de um `True/False` evita que o aviso atrasado de uma fala antiga mexa na atual.
- `_spoken_text` / `_spoken_until`: o que ele falou e até quando ainda pode chegar eco.
- `_loop` + `_thread`: o loop asyncio que roda `run_forever` na thread `assistant`.
- `_speech`: executor de 1 thread, então as falas ficam em fila, uma por vez.
- `_stt` / `_stt_settings`: o motor de escuta e os valores do config com que ele foi criado (`STT_KEYS`), para o reload saber se precisa recriar.
- `_stt_starting`: o motor que está carregando, para não carregar duas vezes se "Ouvir" for ligado de novo no meio.
- `_partial_shown`: há um texto parcial na tela.
- `_sleeping` / `_sleep_timer`: se está dormindo e o `TimerHandle` da contagem para dormir (`loop.call_later`), recomeçada a cada interação.

**API pública** (pode ser chamada de qualquer thread):
- `start()`: sobe a thread e liga a escuta se ela estava ligada.
- `listening_enabled` / `speaking_enabled`: leem a config (o menu usa para marcar as opções).
- `send(text)`: mensagem digitada.
- `interrupt()`: devolve `True` se havia algo para calar (e cala). Lê o estado direto, porque é só uma leitura e a interface precisa da resposta na hora para decidir o clique.
- `set_listening(enabled)` / `set_speaking(enabled)`: as opções do menu.
- `sleeping` (propriedade): se está dormindo.
- `notify_activity()`: a interface avisa que houve interação (clique, arraste, digitação, menu). Acorda e recomeça a contagem.
- `shutdown(timeout)`: encerra tudo (ver [3.6](#36-encerramento)).

**Internos** (rodam na thread `assistant`):
- `_call(func, *args)`: `loop.call_soon_threadsafe`, **o único jeito de entrar na thread do serviço**. Depois do `shutdown`, não faz nada.
- `_set_state(state)`: só avisa se mudou de verdade. Toda mudança de estado também chama `_touch()`: uma pergunta acorda o Bob, e a contagem para dormir recomeça quando ele termina.
- `_on_user_message(text)`: se está falando, cancela a fala; avisa a mensagem; vai para THINKING; agenda `_ask`.
- `async _ask(text)`: chama o agente. Se der erro: IDLE e o recado `AGENT_ERROR`. Se der certo: com voz, guarda em `_speech_pending`, cria um `Event` novo e manda `_speak` para a fila; sem voz, `_show_answer(answer, IDLE)`.
- `_show_answer(text, state)`: muda o estado **antes** de mandar a resposta, para a interface já saber se é resposta falada ou só em texto.
- `_show_pending_answer(state)`: mostra a resposta que esperava a voz. É chamada quando o som começa, quando a voz falha ou quando é cancelada antes do som (a resposta nunca se perde).
- `async _finish_tasks()`: espera as tarefas em andamento (usado no `shutdown`).
- `_speak(text, cancel)`: roda na thread `speech`. Cria um `MouthFollower` e chama `speak` da voz atual (`self._tts`, lida na hora: se a voz foi trocada, já fala pela nova). `on_start` e o fim voltam para a thread do serviço via `_call`. `on_level` vai **direto** para o listener: é só um número, e não precisa passar pela fila de decisões.
- `_on_speech_started(text, cancel)`: se a fala já foi cancelada, ignora. Senão marca `_playing`, guarda o texto para o filtro de eco e mostra a resposta com estado SPEAKING.
- `_on_speech_finished(cancel)`: se for a fala pedida por último, garante que a resposta apareceu; se for a que estava tocando, limpa `_playing`, abre a janela de eco de 3 s e volta para IDLE.
- `_speaking` (propriedade): `_playing is not None`.
- `_cancel_speech()`: dispara os `Event`s da fala pedida e da que está tocando.
- `_stop_speech()`: cancela e mostra a resposta pendente em texto.
- `_set_speaking(enabled)`: salva na config; ao desligar, cala na hora.
- `_set_listening(enabled)`: salva, liga ou desliga o microfone e avisa.
- `_make_tts(engine)`: cria a voz do config (`tts_engine`), ou a pedida, sem carregar. O Kokoro recebe `kokoro_voice` e a velocidade de `tts_rate`; o Edge recebe `tts_voice`, `tts_rate` e `tts_pitch`.
- `_load_tts()`: manda carregar a voz atual na thread `speech`. Como ela é uma fila de uma thread só, a primeira resposta falada espera a carga terminar. Se o modelo do Kokoro ainda não foi baixado, avisa `TTS_DOWNLOADING`.
- `_load_tts_now(tts)`: roda na thread `speech`. Se `load()` falhar, pede `_on_tts_failed` pelo `_call` e **espera** a troca (até `TTS_SWAP_WAIT_S`). Assim a resposta que já esperava na fila sai pela voz nova. Fechando o app, desiste sem esperar.
- `_on_tts_failed(tts, message, swapped)`: se a voz que falhou ainda é a atual e era o Kokoro, troca para o Edge nesta sessão e avisa `TTS_FALLBACK`. A config não muda: na próxima vez que o app abrir, tenta o Kokoro de novo.
- `_make_stt(engine)`: cria o motor do config (`stt_engine`), ou o pedido, com o idioma, o modelo e o microfone (`_find_microphone`, que usa o padrão se o escolhido sumiu).
- `_start_listening()`: liga numa thread descartável (`listen-start`). Não faz nada se já estiver ouvindo ou carregando o mesmo motor (`_stt_starting`).
- `_run_listener(stt)`: chama `stt.start(...)`, que bloqueia enquanto carrega. `on_text`, `on_error` e `on_partial` voltam pelo `_call`, junto com o motor de onde vieram.
- `_on_started(stt)`: terminou de carregar. Se nesse meio tempo a escuta foi desligada ou trocada, desliga de novo (senão o microfone ficaria ligado).
- `_on_start_failed(stt, message)`: não ligou. Se era o RealtimeSTT, troca para o Google nesta sessão e avisa `STT_FALLBACK`; se era o Google, segue para `_on_listening_failed`.
- `_on_partial(text, stt)` / `_clear_partial()`: mostram e apagam o texto parcial (ver [3.4](#34-pergunta-falada)). O parcial também conta como interação para o sono.
- `_on_heard(text, stt)`: a decisão do que fazer com o que foi ouvido (ver [3.4](#34-pergunta-falada)).
- `_wake_command(text)`: o pedido depois da palavra de ativação, ou `None`. Se a própria fala do Bob começa com a palavra ("Bob aqui!"), uma frase parecida com ela continua sendo tratada como eco.
- `_in_echo_window()`: falando agora, ou falou há menos de `ECHO_WINDOW_S`.
- `reload_settings()` / `_reload_settings()`: depois que as configurações mudam, recria o que foi montado com os valores antigos: a voz, se mudou alguma das `TTS_KEYS` (motor, vozes, velocidade, tom; recarregar o Kokoro custa segundos), a escuta se mudou o idioma, o motor, o modelo ou o microfone (`_make_stt`) e o agente (`_bob = None`, recriado na próxima pergunta com modelo, instrução e memória novos). Se a voz mudou, interrompe a fala em andamento e libera a voz antiga na thread `speech`. Liga ou desliga o microfone conforme `listen_enabled`. O resto (`echo_filter`, `wake_words`, `dialog_duration`...) já é lido do config a cada uso. No fim chama `_touch()`, porque `sleep_after` pode ter mudado.
- `_touch()`: acorda (avisa `on_sleeping_changed(False)` se estava dormindo), cancela a contagem e agenda `_fall_asleep` para daqui a `sleep_after` segundos. Com `0`, não agenda: nunca dorme.
- `_fall_asleep()`: se estiver pensando, falando ou com fala pendente, só recomeça a contagem (por segurança, já que `_set_state` também a recomeça). Senão marca `_sleeping` e avisa `on_sleeping_changed(True)`.
- `_on_listening_failed(message)`: se a escuta continua ligada, é falha pontual (internet piscou) e só registra; se não conseguiu nem começar, desliga a opção e avisa com `MIC_ERROR`.

### 4.5 [src/desktop/](src/desktop/): só exibição (PySide6)

#### [service_bridge.py](src/desktop/service_bridge.py): classe `ServiceBridge`

Herda de `QObject` **e** de `AssistantListener`. Cada `on_...` só faz `sinal.emit(...)`. O pulo do gato: um sinal emitido em outra thread e conectado a um objeto da thread da interface chega **na fila da thread da interface** (conexão "queued"). Assim a tela nunca é mexida fora da thread dela. Nenhuma decisão aqui. Um sinal por aviso do listener, incluindo `sleeping_changed(bool)`.

#### [interface.py](src/desktop/interface.py): classe `Interface`

A janela principal: um `QWidget` do tamanho do personagem. Balões e chat são janelas separadas, posicionadas por ela.

- `__init__()`: ver [3.1](#31-inicialização-desktop). `_state` é só uma cópia do último estado avisado, usada para escolher a animação.
- `load_gui()`: layout sem margens com o personagem; `adjustSize()` deixa a janela do tamanho dele.
- `load_connections()`: todas as ligações de sinais. Note `chat.submitted → service.send` e `_events.mouth → character.set_mouth`: a interface não processa nada no meio.

Posição das janelas:
- `move_to_corner()`: personagem na posição salva (puxada para dentro da tela se o monitor mudou) ou no canto inferior direito. `availableGeometry()` desconta a barra de tarefas.
- `place_chat()`: o mesmo para o chat (`chat_position` na config), com o canto inferior **esquerdo** como padrão.
- `clamp_to_screen(window, pos)`: vale para qualquer janela (personagem ou chat). Usa o monitor onde está o **centro** dela e limita x e y para não sair da tela.
- `save_position()` / `save_chat_position()`: fim do arraste, então salva.
- `place_settings()`: a janela de configurações sempre abre no **centro** da tela onde o personagem está. A posição não é salva, porque com 1100 × 700 uma posição antiga a deixaria torta ou cortada.
- `on_settings_dragged(delta)` / `end_settings_drag()`: arrastar enquanto está aberta, com a mesma lógica do chat, mas sem salvar no fim.
- `reset_position()`: "Voltar para o canto" devolve personagem e chat aos cantos padrão e as configurações ao centro.

Reações ao personagem e ao chat:
- `on_character_clicked()`: ver [3.5](#35-clique-no-bob).
- `on_character_dragged(delta)`: `_drag_target` é a posição "desejada" sem limite. Se você arrasta para fora da tela e volta, o personagem não fica "deslocado" do mouse. Os balões vão junto; o chat não (é independente).
- `on_chat_dragged(delta)`: a mesma lógica, com `_chat_drag_target`, para o chat.

Avisos do serviço:
- `show_user_message(text)`: sua mensagem vai **só para o chat** (`Speaker.USER`). Não aparece balão em cima do Bob.
- `on_state_changed(state)`: o mapa estado → tela.
  - THINKING: "..." persistente em cima do Bob, animação LISTENING, chat em "digitando..." com o campo desabilitado.
  - SPEAKING: tira o "...", animação TALKING e liga a boca sincronizada.
  - IDLE: tira o "...", desliga a boca, animação parada.
- `say(message)`: fala do Bob: balão em cima dele **e** mensagem no chat. Se estiver IDLE (resposta só em texto), usa a animação de fala enquanto o balão estiver aberto.
- `on_dialogs_emptied()`: último balão sumiu e está IDLE, então volta à animação parada (ou à de dormir, se ele adormeceu enquanto o balão estava aberto).
- `on_sleeping_changed(sleeping)`: dormindo, toca a animação SLEEPING; ao acordar, volta à parada só se estiver IDLE e sem balões (senão a animação certa já está tocando).
- `notify_activity()` do serviço é chamado no clique no Bob, no começo de um arraste do Bob ou do chat, ao abrir o menu ou as configurações, e a cada tecla no chat (`chat.typing`).

Posição dos balões:
- `position_dialogs()` / `_dialog_anchor()`: os balões partem do retângulo do personagem.
- `_character_rect()`: `mapToGlobal` converte a posição do personagem para coordenadas da **tela** (os balões são janelas próprias, então precisam de coordenadas da tela).
- `_screen_area()`: área útil do monitor atual.

Configurações:
- `open_settings()`: chamado pela engrenagem do chat e pelo menu. Se a janela estava fechada, recarrega os campos com o que está salvo e posiciona; depois traz para a frente.
- `apply_settings(values)`: `config.update(values)` e `_use_new_settings()`.
- `restore_settings()`: `config.restore_defaults()`, recarrega os campos e `_use_new_settings()`.
- `_use_new_settings()`: `character.reload()` (tamanho e imagens), ajusta a janela e a puxa para dentro da tela, `chat.reload()` (nome e avatar), reposiciona os balões e chama `service.reload_settings()`.
- `eventFilter(obj, event)`: instalado no personagem e no chat. Quando um deles é ativado com as configurações abertas, as configurações voltam para a frente (`QTimer.singleShot(0, ...)` espera o Windows terminar de trazer a outra janela).
- `_events.partial_text → chat.set_partial`: o texto parcial vai **só para o chat**. O balão em cima do personagem continua sendo só do Bob.
- `_events.listening_changed` e a opção "Falar respostas" chamam `settings.sync_value(...)`, para a janela não mostrar um valor velho se a opção mudar pelo menu ou se o microfone falhar.

Menu:
- `show_menu(global_pos)`: "Ouvir" e "Falar respostas" são opções marcáveis que chamam o serviço; depois "Configurações", "Voltar para o canto" e "Sair". `menu.exec(...)` bloqueia até escolher.

#### [ui/character.py](src/desktop/ui/character.py): classe `Character`

O personagem. Só desenha e informa o que o mouse fez.

Sinais: `clicked`, `drag_moved(QPoint)` (o deslocamento), `drag_finished`, `menu_requested(QPoint)`. Ele **não** se move sozinho; quem move a janela é a `Interface`.

Animações por estado:
- `set_state(state)`: troca o arquivo do `QMovie` e toca; se o arquivo for inválido, usa a imagem estática.
- `reload()`: depois de mudar as configurações, aplica o tamanho novo, esquece os quadros da boca guardados (estavam no tamanho e na pasta antigos) e recarrega a animação do estado atual.
- `_animation_path(state)`: `<pasta>/<estado>.webp`, senão `idle.webp`, senão `None`. `dict.fromkeys(...)` evita procurar `idle` duas vezes.
- `_on_frame_changed()`: cada quadro novo vira `_pixmap` redimensionado. Durante a boca sincronizada, ignora (quem escolhe o quadro é a voz).
- `load_static_image()`: fallback; se a imagem também faltar, levanta exceção (é um erro de instalação, não algo para esconder).

Boca sincronizada:
- `start_lip_sync()`: carrega os quadros (uma vez) e passa a ignorar a animação do estado. Sorteia quando piscar.
- `set_mouth(openness)`: guarda a abertura (limitada entre 0 e 1) e redesenha.
- `stop_lip_sync()`: volta ao quadro atual da animação.
- `_show_mouth()`: escolhe o quadro: `round(openness * (níveis - 1))`. Somar `levels` usa a mesma boca com os olhos fechados (piscada de 0,15 s).
- `_load_lipsync_frames()`: lê os 16 quadros de `lipsync.webp` com `QImageReader` (8 aberturas de boca, depois as mesmas 8 piscando). Se faltar, só avisa no console: a boca não acompanha, o resto funciona.

Balanço ao clicar:
- `shake()`: reinicia a `QVariantAnimation` de 0 a 1.
- `_on_rock_step(t)`: seno amortecido: `ROCK_MAX_ANGLE * exp(-DAMPING * t) * sin(2π * SWINGS * t)`. Começa forte e vai morrendo, como um pêndulo.
- `_on_rock_finished()`: zera o ângulo.
- `paintEvent()`: gira em torno de um ponto perto da base (`ROCK_PIVOT_Y`), desloca para o lado (`roll`, como se a base redonda rolasse) e sobe um pouquinho com a boca aberta (`MOUTH_BOB`).

Mouse:
- `self._drag = DragDetector(self)`: quem entende clique e arraste é o [DragDetector](#uidrag_detectorpy-classe-dragdetector); o `Character` só repassa os sinais dele (`clicked`, `drag_moved`, `drag_finished`).
- `contextMenuEvent`: botão direito vira `menu_requested`.

#### [ui/drag_detector.py](src/desktop/ui/drag_detector.py): classe `DragDetector`

A lógica de mouse que antes ficava dentro do `Character`, agora reaproveitada pelo personagem e pelo cabeçalho do chat. É um *event filter*: `widget.installEventFilter(self)` faz os eventos de mouse do widget passarem por `eventFilter` antes de chegarem nele.
- Apertou o botão esquerdo: guarda a posição (global, na tela).
- Moveu: só vira arraste depois de `startDragDistance()` pixels (um clique com a mão tremendo continua clique) e emite `drag_moved` com o deslocamento.
- Soltou: `drag_finished` se arrastou, `clicked` se não.
- `return True` "consome" o evento; `False` deixa seguir normalmente.
- Ele **não move** a janela: só avisa. Quem move (e limita na tela) é a `Interface`, igual para personagem e chat.

#### [ui/dialog.py](src/desktop/ui/dialog.py): classe `Dialog`

Um balão. É uma **janela própria** (assim a janela do personagem nunca muda de tamanho).
- Só existe balão do Bob (branco, texto escuro): as suas mensagens aparecem apenas no chat.
- `closed(object)`: emitido com o próprio balão quando ele some.
- `set_message(message)`: mede o texto com `QFontMetrics` (quebra de linha em `MAX_TEXT_WIDTH`) e calcula o tamanho do corpo. O `+2` evita uma quebra de linha extra por arredondamento.
- `set_tail(direction, x)`: direção da seta e posição horizontal, limitada para não sair das curvas do balão.
- `popup(persistent)`: mostra; se não for persistente, liga o timer de `dialog_duration` para sumir.
- `hideEvent`: avisa `closed`.
- `_update_geometry`, `_body_rect`, `_layout_label`: tamanho da janela = corpo + seta + borda + sombra; com a seta para cima, o corpo desce.
- `_bubble_path()`: retângulo arredondado + triângulo, unidos (`united`) para formar um contorno só.
- `paintEvent()`: sombra deslocada "chapada" (estilo cartoon), depois o balão com borda.

#### [ui/dialog_stack.py](src/desktop/ui/dialog_stack.py): classe `DialogStack`

Cuida de vários balões ao mesmo tempo.
- `push(message, anchor, screen, persistent)`: cria o balão, descarta os mais antigos se passar de `max_dialogs` e reorganiza. Devolve o balão (a interface guarda o "..." para tirá-lo depois).
- `remove(dialog)`: tira um balão específico (o "...").
- `layout(anchor, screen)`: o algoritmo principal.
  - Decide se a pilha vai acima ou abaixo do personagem, conforme o espaço.
  - Só o mais recente tem seta, apontando para o personagem.
  - Empilha do mais recente para o mais antigo; o que não couber na tela é descartado (o mais recente sempre aparece).
  - `if not dialog.isVisible(): popup(...)`: só balões novos começam o timer; os antigos mantêm o tempo que já tinham.
- `_centered_x`: centralizado no personagem sem sair pelas laterais.
- `_discard`: tira sem reorganizar (usado no meio de um layout).
- `_on_dialog_closed`: um balão sumiu pelo timer, então reorganiza ou emite `emptied`.

#### [ui/chat.py](src/desktop/ui/chat.py): classe `Chat`

A janela de conversa estilo WhatsApp: cabeçalho azul (avatar, nome, "online"/"digitando...", X), mensagens no meio e campo de texto embaixo. Só exibe e emite sinais; quem abre, fecha e posiciona é a `Interface`.

Sinais: `submitted(str)` (Enter ou ➤), `typing` (cada tecla no campo, para o Bob não dormir enquanto você escreve), `close_requested` (X), `settings_requested` (engrenagem), `drag_moved(QPoint)` e `drag_finished` (arraste pelo cabeçalho).

- `__init__(config)`: janela sem moldura, transparente e de tamanho fixo. O painel branco arredondado é desenhado no `paintEvent` (janela transparente não pinta o fundo pelo stylesheet). As margens do layout deixam espaço para a borda e a sombra.
- `add_message(text, speaker)`: cria um `_MessageBubble` e o coloca numa linha com um espaço elástico (`addStretch`) do lado oposto. Por isso as suas ficam à direita e as do Bob à esquerda. `insertLayout(count() - 1, ...)` insere antes do espaço elástico final, que mantém as mensagens no topo enquanto são poucas.
- `set_partial(text)` / `partial_text`: a bolha provisória do que você está falando (`_PartialBubble`). É criada na primeira atualização, depois só tem o texto trocado ("🎤 texto…"), e some com `""`. Fica sempre por último: `add_message` insere antes dela.
- `_remove_partial()`: tira a bolha e, se não há nenhuma mensagem, volta a dica "Diga oi".
- `set_busy(busy)`: "digitando..." no cabeçalho, campo e botão desabilitados; ao terminar, devolve o foco ao campo.
- `show_and_focus()`: `activateWindow()` é necessário porque janela `Tool` sem moldura não recebe teclado sozinha.
- `reload()`: relê nome e avatar depois de mudar as configurações.
- `_build_header()`: o avatar, o nome e o status recebem `WA_TransparentForMouseEvents`, então arrastar por cima deles arrasta a janela. A engrenagem e o X são botões, que recebe os próprios cliques (não arrasta). `DragDetector(header)`: só o cabeçalho arrasta, para não atrapalhar a seleção de texto nas mensagens.
- `_build_messages()`: `QScrollArea` com a lista. `rangeChanged → setValue(maximum)`: sempre que entra mensagem nova (o conteúdo cresce), rola até o fim. Começa com "Diga oi para o Bob! 👋", que some na primeira mensagem.
- `_build_input()`: campo arredondado e botão redondo ➤; os dois chamam `_submit`.
- `_avatar_pixmap(size)`: a imagem do Bob dentro de um círculo branco.
- `_submit()`: ignora texto vazio, limpa o campo e emite `submitted`.
- `paintEvent()`: chama `paint_panel` do [style.py](src/desktop/ui/style.py).

**Classe `_MessageBubble`**: uma mensagem (texto e horário `HH:MM`). Cada lado tem as próprias cores e um canto menos arredondado do lado de quem fala, lembrando a pontinha do balão do WhatsApp. `setMaximumWidth` mais `setWordWrap` fazem o texto quebrar em várias linhas. `TextSelectableByMouse` permite copiar a resposta.

**Classe `_PartialBubble`**: a bolha do texto parcial. Clarinha, com borda tracejada e texto em itálico, sem horário, para não parecer uma mensagem já enviada.

#### [ui/settings_window.py](src/desktop/ui/settings_window.py): classe `SettingsWindow`

A janela de configurações: cabeçalho azul (título, "tudo salvo"/"alterações não aplicadas", X), uma fileira de abas (uma por seção), a página da aba com os campos em duas colunas e, embaixo, "Restaurar padrão" e "Aplicar". Mostra e valida o que foi digitado; quem grava e aplica é a `Interface`.

Sinais: `applied(dict)` (valores validados), `restore_requested` (confirmou restaurar), `close_requested` (pode fechar), `drag_moved(QPoint)` e `drag_finished`.

- `SECTIONS` / `_Field`: a lista declarativa dos campos, agrupada em Personagem, Voz, Agente e Ferramentas. Cada `_Field` tem a chave do `settings.json`, o rótulo, a explicação e o tipo (`FieldKind`). Para pôr uma opção nova na janela, basta acrescentar um `_Field`; para uma aba nova, uma seção.
- `_fit_to_screen()`: o tamanho é `WIDTH` × `HEIGHT` (1100 × 700), mas encolhe para caber em telas menores (deixando `SCREEN_MARGIN`). Um notebook com zoom de 150% tem só ~680 px de altura útil. `paintEvent` desenha o painel com esse tamanho.
- `_build_tab_bar()`: as abas são `QPushButton`s marcáveis num `QButtonGroup` (só uma marcada), com o estilo `TAB_BUTTON` ("pílulas"; a escolhida fica azul). Clicar troca a página do `QStackedWidget`.
- `_build_pages()` / `_build_page(fields)`: uma página rolável por seção. Os campos vão num `QGridLayout` de `COLUMNS` (2) colunas da mesma largura, alinhados no topo. Os campos das abas escondidas continuam em `_editors`, então ler, gravar e validar funciona igual em todas.
- `current_tab` / `show_tab(title)`: a aba aberta e abrir uma pelo nome.
- `_update_status()`: além do cabeçalho e do Aplicar, põe "•" no nome da aba que tem campo diferente do salvo.
- `_build_editor(field)`: escolhe o editor pelo tipo: número com botões "−" e "+" (`int`, `rate`, `pitch`), lista com opção de digitar outra (`choice`), lista fechada com texto próprio para cada valor (`select`: "Whisper no PC" grava `"realtime"`, "Padrão do Windows" grava `""`), caixinha (`bool`), texto, texto + "Escolher..." para caminhos (`file`, `folder`, `new_file`) e texto de várias linhas para os apelidos (`dict`).
- `_read(field)` / `_write(field, value)`: convertem entre o campo e o formato do `settings.json`: `20` ↔ `"+20%"`, `15` ↔ `"+15Hz"`, `"Bob, Ei Bob"` ↔ `["Bob", "Ei Bob"]` e as linhas `apelido = nome` ↔ dicionário.
- `_fill_options(field)`: preenche um `select` com `options` (fixas) ou `options_from` (lidas na hora, como os microfones de `_microphone_options`). Se um valor salvo não está na lista (microfone desconectado), `_write` o acrescenta como "nome (não encontrado)", para não trocar a escolha sem você pedir.
- `load()`: relê as listas que mudam, preenche os campos com o que está salvo e guarda esse estado em `_saved`. `is_dirty()` compara os campos com `_saved`, já no mesmo formato.
- `sync_value(key, value)`: atualiza um campo que mudou por fora sem marcá-lo como alterado.
- `_apply()`: `_problems()` confere nome, modelo e endereço obrigatórios e se os arquivos e pastas existem (resolvidos a partir do `BASE_DIR`, como o `Config` faz). Com problema, avisa e não aplica; senão emite `applied`. Devolve se aplicou.
- `_on_apply_clicked()`: o botão **Aplicar**. Chama `_apply()` e, se deu certo, emite `close_requested` (a janela fecha); com erro ela continua aberta.
- `_on_close_clicked()`: sem mudanças, fecha. Com mudanças, pergunta: **Salvar** (aplica e fecha, ou fica aberta se houver erro), **Descartar** (recarrega o salvo e fecha) ou **Cancelar**.
- `_on_restore_clicked()`: pede confirmação e emite `restore_requested`.
- `_browse(field, line)`: abre o seletor do Windows; caminhos de dentro do projeto viram relativos (`_relative`), para o projeto poder mudar de pasta.
- `_message(...)`: abre um `ConfirmDialog` e devolve o índice do botão clicado.

#### [ui/confirm_dialog.py](src/desktop/ui/confirm_dialog.py): classe `ConfirmDialog`

A janela de pergunta das configurações (salvar ao fechar, restaurar padrão, campo inválido), no mesmo visual das outras: painel branco, cabeçalho azul com o título e o X, texto e botões arredondados.

- `__init__(parent, title, text, buttons)`: cada botão é `(texto, estilo)`, com estilo `primary` (azul), `secondary` (contorno) ou `danger` (vermelho, para "Descartar"). O primeiro é a resposta principal: fica na ponta direita e é escolhido com Enter.
- É filha da janela de configurações e modal: fica na frente dela e a bloqueia até a resposta.
- `exec()`: centraliza na janela de trás e espera. Depois, `choice` tem o índice do botão clicado, ou `-1` se fechou no X ou com Esc (tratado como cancelar).
- Dá para arrastar pelo cabeçalho.

#### [ui/style.py](src/desktop/ui/style.py)

O visual compartilhado pelo chat e pelas configurações: cores (`INK`, `BLUE`...), `font()`, `header_button()` (botões redondos do cabeçalho; a engrenagem usa o ícone `assets/ui/gear.svg`, porque o caractere ⚙ vira emoji colorido) e `paint_panel()`, que desenha sombra deslocada, painel branco, cabeçalho azul (o mesmo contorno, cortado com `setClipRect`) e a borda escura por cima.

#### [ui/character_state.py](src/desktop/ui/character_state.py)

`CharacterState` (IDLE, TALKING, LISTENING, SLEEPING): qual **animação** o personagem toca. O nome vira o arquivo: `LISTENING` → `assets/character/listening.webp`. Fica na UI porque é detalhe de exibição. Não confunda com `AssistantState` (o que o assistente está **fazendo**): a `Interface` traduz um no outro (THINKING → animação LISTENING).

#### [ui/speaker.py](src/desktop/ui/speaker.py) e [ui/tail_direction.py](src/desktop/ui/tail_direction.py)

Enums simples: `Speaker` (BOB, USER) diz de quem é a mensagem no chat (cor e lado); `TailDirection` (DOWN, UP, NONE) diz para onde a seta aponta.

### 4.6 Assets

- `assets/assistant.png`: imagem estática de reserva.
- `assets/character/idle.webp`, `talking.webp`, `listening.webp`, `sleeping.webp`: uma animação por `CharacterState`. A de dormir tem olhos fechados, a boca respirando, a antena apagada e três "Z" subindo.
- `assets/ui/gear.svg`, `chevron-down.svg`, `check.svg`: ícones das janelas (engrenagem, setinha das listas e "check" das caixinhas).
- `assets/character/lipsync.webp`: **não** é tocado em sequência. É um "atlas" de 16 quadros que o `Character` escolhe pelo volume da voz.

---

## 5. Exemplo completo, linha do tempo

Você fala "que horas são?" com "Ouvir" e "Falar respostas" ligados:

| Tempo | Onde | O que acontece |
|---|---|---|
| antes | thread do RealtimeSTT → `_call` | enquanto você fala, `on_partial("que horas")` → bolha tracejada no chat |
| 0,0 s | thread `listen` | você termina a frase; depois de 0,8 s de silêncio, o Whisper transcreve na GPU (~0,3 s) |
| ~1,1 s | thread `listen` → `_call` | `on_text("Que horas são?")` |
| | thread `assistant` | `_on_heard`: apaga o parcial; não está falando, não está pensando → `_on_user_message` |
| | thread Qt | sua mensagem no chat, "..." em cima do Bob, animação de pensando |
| | thread `assistant` | `await bob.chat` → modelo chama `get_datetime("hora")` → "São 14:05!" |
| ~2 s | thread `assistant` | voz ligada: `_speech_pending`, `_speak` vai para a fila |
| | thread `speech` | o Kokoro gera a primeira frase (~1,5 s na CPU) |
| ~3 s | thread `speech` → `_call` | `on_start` → `_on_speech_started` → SPEAKING + resposta |
| | thread Qt | "..." sai, balão e mensagem no chat aparecem **junto com o som**, a boca começa a seguir a voz |
| ~4 s | thread `speech` → `_call` | fim → `_on_speech_finished` → IDLE; janela de eco de 3 s |
| | thread Qt | animação parada; o balão some depois de `dialog_duration` |

---

## 6. Reaproveitando no CLI

O CLI hoje usa só o `Bob` (texto puro, `await bob.chat`). Como nada fora de `src/desktop` depende de Qt, dá para ir além:

**Voz no terminal, sem o serviço** (simples, sem interrupção):
```python
stt = GoogleSpeechToText()                  # listen_once é só do motor do Google
tts = RealtimeTextToSpeech(KokoroEngine("pm_alex"))   # ou EdgePcmEngine(voice=..., rate=..., pitch=...)
texto = stt.listen_once()                   # bloqueia até você falar
resposta = await bob.chat(texto)
await asyncio.to_thread(tts.speak, resposta)   # speak bloqueia; to_thread não trava o loop
```

**O `AssistantService` completo** (com interrupção, eco, estados): basta um listener que imprime.
```python
class TerminalListener(AssistantListener):
    def on_user_message(self, text): print(f"Você: {text}")
    def on_answer(self, text):       print(f"Bob: {text}")
    def on_notice(self, text):       print(f"Bob: {text}")

service = AssistantService(Config(), TerminalListener())
service.start()
while (linha := input()) != "sair":
    service.send(linha)
service.shutdown()
```
Os prints vêm das threads do serviço, o que num terminal não é problema (não há tela para proteger, como no Qt).

---

## 7. Pontos de atenção que encontrei escrevendo isto

- **`SpeechToText.paused`**: não é mais usado (sobrou da versão que pausava a escuta enquanto falava).
- **Logs com `print`**: erros vão para o console (`[bob]`, `[voz]`, `[config]`). Se um dia empacotar como `.exe` sem console, vale trocar por `logging` gravando num arquivo.
