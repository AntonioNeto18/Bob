<p align="center">
  <img src="assets/assistant.png" alt="Bob" width="110" />
</p>

<h1 align="center">Bob</h1>

<p align="center">
  Um mascote no canto da tela que conversa por texto ou voz, abre e fecha seus programas e conta o clima, a bateria e a hora.
</p>

<p align="center">
  Antonio Neto
</p>

---

O Bob é uma gotinha azul que fica no canto da tela do Windows, por cima das outras janelas, sem moldura e com fundo transparente. Você fala ou escreve, e ele responde num balão de fala, em voz alta e no chat:

- **Conversa com memória:** as respostas vêm de um modelo de linguagem no [Groq](https://groq.com) (`openai/gpt-oss-20b` por padrão). O histórico fica num SQLite local (`bob_memory.db`), e as últimas 20 mensagens vão junto a cada pergunta, então ele lembra do que vocês falaram mesmo depois de fechar o programa.
- **Ferramentas no computador:** ele consulta o PC em vez de chutar:
  - data e hora, contas com datas ("daqui a 3 semanas") e quantos dias faltam para uma data;
  - ver e ajustar o volume do som;
  - bateria (carga, se está na tomada e quanto tempo resta) e espaço livre em cada disco;
  - abrir e fechar qualquer aplicativo do Menu Iniciar, inclusive os da Microsoft Store, e dizer se um app está aberto. Ele pede para o app fechar como se você clicasse no X, só força se você pedir e nunca fecha processos do Windows;
  - clima de agora e previsão de até 6 dias de qualquer cidade, pelo [Open-Meteo](https://open-meteo.com). Sem cidade, usa a do config ou descobre onde o PC está pelo IP.
- **Voz:**
  - ouve pelo microfone o tempo todo, sem palavra de ativação, e fala as respostas em voz alta;
  - a fala sai pelo [RealtimeTTS](https://github.com/KoljaB/RealtimeTTS) com a voz [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) gerada no próprio PC, sem internet: a primeira frase já toca enquanto as outras são geradas (~1,5 s até o som começar, na CPU). As vozes neurais da Microsoft (edge-tts) continuam como opção e são usadas sozinhas se o Kokoro não carregar;
  - a escuta usa o Whisper no próprio PC, pelo [RealtimeSTT](https://github.com/KoljaB/RealtimeSTT): o áudio não sai do computador e, enquanto você fala, o chat já vai mostrando o que ele entendeu. Com placa NVIDIA, a frase fica pronta em ~0,3 s; sem ela, roda na CPU (~3 s). O reconhecedor do Google continua como opção e é usado sozinho se o Whisper não carregar;
  - dá para escolher o microfone nas configurações;
  - a boca acompanha o volume da voz quadro a quadro;
  - dá para interromper clicando nele, falando por cima ou dizendo "para", "chega" ou "Bob, para";
  - o microfone também capta a voz do próprio Bob, então frases parecidas com o que ele está falando são descartadas como eco. Começar com uma palavra de ativação ("Bob", "Ei Bob", "Ok Bob"...) garante que a frase nunca seja confundida com eco.
- **Chat:** clicar no Bob abre uma janela de conversa estilo WhatsApp no canto inferior esquerdo, onde você digita e vê o histórico da sessão; clicar de novo ou no X fecha.
- **Balões e animações:** cada resposta aparece num balão de fala cartoon que se ajusta ao texto, sobe ou desce conforme o espaço na tela e some sozinho. Até 4 balões se empilham. Parado, ele respira e pisca; pensando, olha para os lados com a antena acesa; ao ser clicado, balança. Depois de 40 s sem nenhuma interação ele dorme, com os olhos fechados e uns "Z" flutuando, e acorda assim que você clica, digita, fala ou mexe nele (o tempo muda nas configurações).
- **Configurações sem editar arquivo:** a engrenagem do chat (ou **Configurações** no menu do botão direito) abre uma janela (1100 × 700, ou menor se a tela não comportar) com todas as opções do `settings.json` em campos, separadas nas abas **Personagem**, **Voz**, **Agente** e **Ferramentas**. A aba em que você mexeu e ainda não aplicou ganha uma bolinha (•). **Aplicar** salva, fecha a janela e já passa a valer, sem reiniciar: tamanho do personagem, voz, idioma, modelo, memória... **Restaurar padrão** volta tudo ao original. Fechar com mudanças não aplicadas pergunta se você quer salvar.
- **Lembra onde ficou:** o personagem, o chat e as configurações podem ser arrastados, e a posição de cada um é salva. Se a tela mudar (outro monitor, outra resolução), eles são puxados de volta para dentro.
- **Também pelo terminal:** o mesmo agente, com as mesmas ferramentas e a mesma memória, roda num chat de linha de comando.

<p align="center">
  <img src="docs/telas/na-tela.jpg" alt="Bob no canto da área de trabalho respondendo num balão, com o chat aberto ao lado" width="900" />
</p>

Todas as telas estão em [Telas](#telas).

**Documentação:**
- [explain.md](explain.md): cada arquivo, classe e função, o fluxo de uma pergunta (digitada, falada ou interrompida) e as threads.

## Telas

### Personagem

| Parado | Pensando | Respondendo | Dormindo |
|:---:|:---:|:---:|:---:|
| <img src="docs/telas/parado.png" alt="Bob parado" width="180" /> | <img src="docs/telas/pensando.png" alt="Bob pensando, com o balão de reticências" width="180" /> | <img src="docs/telas/falando.png" alt="Bob respondendo num balão de fala" width="180" /> | <img src="docs/telas/dormindo.png" alt="Bob dormindo, de olhos fechados e com Z flutuando" width="180" /> |

**Na área de trabalho**, sem moldura e com o fundo transparente, por cima do papel de parede:

| Parado | Dormindo |
|:---:|:---:|
| <img src="docs/telas/canto-parado.jpg" alt="Bob parado no canto da tela, por cima do papel de parede" width="260" /> | <img src="docs/telas/canto-dormindo.jpg" alt="Bob dormindo no canto da tela, por cima do papel de parede" width="260" /> |

### Chat

| Conversa nova | Bob pensando na resposta |
|:---:|:---:|
| <img src="docs/telas/chat-vazio.png" alt="Chat vazio com a dica Diga oi para o Bob" width="300" /> | <img src="docs/telas/chat-conversa.png" alt="Chat com mensagens e o status digitando" width="300" /> |

### Configurações

**Tudo salvo** (aba Personagem):

<img src="docs/telas/configuracoes.png" alt="Janela de configurações na aba Personagem, sem mudanças pendentes" width="700" />

**Com mudanças não aplicadas** (a aba Voz ganha uma bolinha e o Aplicar fica habilitado):

<img src="docs/telas/configuracoes-alteradas.png" alt="Janela de configurações na aba Voz, com uma mudança pendente e o botão Aplicar habilitado" width="700" />

## Tecnologias

| Parte | Stack |
|---|---|
| **Interface** ([`src/desktop/`](src/desktop)) | PySide6 (Qt 6), animações em WebP |
| **Agente** ([`src/agent/`](src/agent)) | OpenAI Agents SDK, Groq (API compatível com a da OpenAI), memória em SQLite |
| **Voz** ([`src/voice/`](src/voice)) | RealtimeTTS com kokoro-onnx (fala no PC) ou edge-tts (fala pela internet), RealtimeSTT + faster-whisper (escuta no PC, com CUDA 12 pelos pacotes `nvidia-cublas-cu12` e `nvidia-cudnn-cu12`), SpeechRecognition com o reconhecedor do Google (escuta alternativa), PyAudio e miniaudio (áudio) |
| **Ferramentas** ([`src/agent/tools/`](src/agent/tools)) | psutil (bateria, disco, processos), pycaw (volume), PowerShell `Get-StartApps` (aplicativos), aiohttp + Open-Meteo (clima) |
| **Linguagem** | Python 3.13 |

Para contribuir (padrões de código, comandos, como testar e padrão de commit), leia o [AGENTS.md](AGENTS.md).

A interface só exibe. Todas as decisões (conversar com o agente, falar, ouvir, interromper, filtrar o eco) ficam no `AssistantService`, que não usa Qt e pode ser reaproveitado em outra interface.

```
.
├── main.py              # ponto de entrada da versão desktop
├── assets/              # imagem estática e animações do personagem
├── scripts/             # check_style.py: confere o padrão do código
├── docs/telas/          # capturas usadas neste README
├── AGENTS.md            # instruções para quem for mexer no código (CLAUDE.md importa este)
└── src/
    ├── config.py        # padrões e leitura/gravação do settings.json
    ├── agent/           # o agente (Bob), a personalidade (instructions.md) e as ferramentas
    ├── assistant/       # AssistantService: conversa, voz, interrupções e threads (sem Qt)
    ├── voice/           # escuta, fala, filtro de eco e boca acompanhando a voz (sem Qt)
    ├── cli/             # chat pelo terminal
    └── desktop/         # janelas em PySide6: personagem, balões e chat
```

## Pré-requisitos

| Ferramenta | Versão | Para quê |
|---|---|---|
| Windows | 10 ou 11 | Volume, abrir e fechar aplicativos e a lista do Menu Iniciar usam APIs do Windows. Foi testado no Windows 11 |
| [Python](https://www.python.org) | **3.13+** | Rodar o Bob. O `requirements.txt` inclui `audioop-lts`, que só existe a partir do 3.13 |
| Microfone e caixa de som | — | Só para conversar por voz. Sem eles, o chat por texto funciona normalmente |
| Placa NVIDIA | ~1 GB livre de memória de vídeo | Opcional. Deixa a escuta com o Whisper ~10 vezes mais rápida. Sem ela, o Whisper roda na CPU. Não precisa instalar o CUDA: as bibliotecas vêm pelo `pip` |

| Serviço | Variável | Sem ela |
|---|---|---|
| [Groq](https://console.groq.com/keys) (tem plano gratuito) | `GROQ_API_KEY` | O Bob abre, mas toda pergunta recebe "Ops, não consegui pensar agora 😵". O chat pelo terminal nem inicia |

O Bob precisa de internet para responder (Groq) e para o clima (Open-Meteo). Para falar e ouvir, só se você escolher o Edge e o Google: com o Kokoro e o Whisper, a voz e a escuta funcionam sem internet depois que os modelos foram baixados.

## Como rodar

```powershell
git clone https://github.com/AntonioNeto18/Bob.git
cd Bob

python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt     # ~3 GB: inclui o PyTorch e as bibliotecas do CUDA para o Whisper

copy .env.example .env     # depois abra o .env e coloque a sua GROQ_API_KEY
python main.py
```

> **Dica:** se o PowerShell bloquear o `Activate.ps1`, rode uma vez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

O Bob aparece no canto inferior direito da tela. Clique nele para abrir o chat e mande um "oi". Para fechar o programa, clique nele com o botão direito e escolha **Sair**.

A voz começa **desligada**. Para ele ouvir e falar, ligue **Ouvir** e **Falar respostas** no menu do botão direito; a escolha fica salva.

> **Na primeira vez que o Bob abrir**, o Kokoro baixa a voz (~120 MB) para `%USERPROFILE%\.cache\bob\kokoro`, e um balão avisa. Enquanto isso, ele responde no chat; a primeira resposta falada espera o download terminar.
>
> **Na primeira vez que ligar o Ouvir**, o Whisper baixa os modelos `small` e `tiny` (~540 MB juntos) para `%USERPROFILE%\.cache\huggingface`. Depois disso, ligar a escuta leva ~10 s, porque os modelos são carregados e aquecidos numa thread à parte; o Bob continua respondendo no chat enquanto isso.

### Chat pelo terminal

```powershell
python -m src.cli.main
```

```
Converse com o Bob! Digite 'sair' para encerrar.

Você: quantos dias faltam pro natal?
Bob: Faltam 2 dias para o Natal, que cai numa sexta-feira.
```

Digite `sair`, `exit` ou `quit` (ou Ctrl+C) para encerrar. A memória é a mesma da versão desktop.

## Uso

**Mouse:**

| Ação | O que acontece |
|---|---|
| Clique no Bob | Abre ou fecha o chat. Se ele estiver falando, só interrompe |
| Arrastar o Bob | Move o personagem e os balões juntos |
| Arrastar o cabeçalho do chat | Move o chat |
| Engrenagem do chat | Abre as configurações |
| Arrastar o cabeçalho das configurações | Move as configurações enquanto estão abertas. Elas sempre abrem no centro da tela |
| Botão direito no Bob | Menu com **Ouvir**, **Falar respostas**, **Configurações**, **Voltar para o canto** (devolve personagem e chat aos cantos e as configurações ao centro) e **Sair** |

**Voz** (com **Ouvir** ligado):
- É só falar, sem palavra de ativação. Cada frase termina depois de 0,8 s de silêncio (com o Google, o tempo máximo de uma frase é 15 s).
- Enquanto você fala, o chat mostra uma bolha tracejada com o que ele está entendendo, que vai se corrigindo e dá lugar à mensagem quando a frase termina. Durante a fala do Bob ela não aparece (seria o eco dele), a menos que você comece com uma palavra de ativação. Desligue em `stt_partial`.
- Se o Whisper não carregar (falta de memória, modelo que não baixou), ele avisa no balão e passa a ouvir pelo Google até você reabrir o app ou mudar a escuta nas configurações.
- Do mesmo jeito, se a voz do Kokoro não carregar (sem internet no primeiro download, por exemplo), ele avisa e fala pelo Edge até você reabrir o app ou mudar a voz.
- Para interromper a resposta, fale por cima ou diga "para", "chega", "silêncio" ou "Bob, para". Os comandos de parar só calam o Bob; uma frase nova vira uma pergunta nova.
- Se ele estiver falando alto e não te ouvir, comece com "Bob", "Ei Bob", "Oi Bob", "Ok Bob", "Olá Bob", "Fala Bob" ou "E aí Bob". Enquanto ele fala, só "Bob" faz ele parar e esperar o seu pedido.
- Durante a fala e até 3 s depois dela, frases muito parecidas com o que ele disse são tratadas como eco e ignoradas. Com fones de ouvido isso não é necessário: desligue `echo_filter`.

**Sono:** depois de `sleep_after` segundos (40 por padrão) sem interação, o Bob dorme. Qualquer interação o acorda e recomeça a contagem: clicar nele, arrastá-lo ou arrastar o chat, digitar no chat, abrir o menu ou as configurações, ou falar algo que ele entenda como pedido. Enquanto pensa ou fala ele não dorme. Com `0`, ele nunca dorme.

## Configuração

### `.env`

Fica na raiz do projeto. Crie a partir do `.env.example`:

| Variável | Padrão | Descrição |
|---|---|---|
| `GROQ_API_KEY` | *(nenhum)* | **Obrigatória.** Chave da API do Groq, criada em [console.groq.com/keys](https://console.groq.com/keys) |

O `.env` não vai para o Git.

### `settings.json`

As preferências ficam em `settings.json`, na raiz do projeto. Ele é criado na primeira vez que algo é salvo (ao arrastar o Bob ou mudar uma opção) e não vai para o Git. Todas as chaves são opcionais; o que faltar usa o padrão abaixo.

O jeito mais fácil de mudar é pela janela de **Configurações** (engrenagem do chat ou menu do botão direito):
- **Aplicar** fica habilitado quando há mudanças. Ele confere os campos (nome, modelo e endereço da API não podem ficar vazios, e os arquivos e pastas precisam existir), grava o `settings.json`, fecha a janela e já passa a valer, sem reiniciar. Se algum campo estiver errado, a janela continua aberta mostrando o problema. Se você mudou algo da voz, a fala em andamento é interrompida, porque a voz é recriada; mudar outras opções não corta a fala.
- **Restaurar padrão** pede confirmação e volta tudo aos valores abaixo. As posições das janelas são mantidas.
- Fechar no X com mudanças não aplicadas pergunta se você quer **Salvar**, **Descartar** ou **Cancelar**.

Se editar o arquivo à mão, feche e abra o Bob depois.

| Chave | Padrão | Descrição |
|---|---|---|
| **Personagem** | | |
| `assistant_name` | `"Bob"` | Nome mostrado no chat e reconhecido em "Bob, para" |
| `assistant_image` | `"assets/assistant.png"` | Imagem estática, usada quando não há animação e no avatar do chat |
| `character_folder` | `"assets/character"` | Pasta das animações (veja [Animações](#animações)) |
| `size` | `200` | Tamanho do personagem, em pixels |
| `margin` | `20` | Distância da borda da tela, em pixels |
| `dialog_duration` | `3000` | Quanto tempo cada balão fica na tela, em milissegundos |
| `max_dialogs` | `4` | Máximo de balões empilhados; acima disso, o mais antigo sai |
| `sleep_after` | `40` | Segundos sem interação até ele dormir; `0` desliga o sono |
| `position` / `chat_position` | — | Últimas posições do personagem e do chat, salvas automaticamente |
| **Agente** | | |
| `model` | `"openai/gpt-oss-20b"` | Modelo do Groq |
| `groq_base_url` | `"https://api.groq.com/openai/v1"` | Endereço da API |
| `instruction_file` | `"src/agent/instructions.md"` | Personalidade e regras de resposta do Bob |
| `memory_file` | `"bob_memory.db"` | Arquivo SQLite com o histórico. Apague-o para o Bob esquecer as conversas |
| `memory_limit` | `20` | Quantas mensagens do histórico vão para o modelo a cada pergunta |
| **Voz** | | |
| `listen_enabled` | `false` | Ouvir pelo microfone (menu **Ouvir**) |
| `speak_enabled` | `false` | Falar as respostas (menu **Falar respostas**) |
| `speech_language` | `"pt-BR"` | Idioma do reconhecimento de voz |
| `stt_engine` | `"realtime"` | Motor da escuta: `"realtime"` (Whisper no PC) ou `"google"` (manda o áudio de cada frase para o Google) |
| `stt_model` | `"small"` | Modelo do Whisper: `tiny`, `base`, `small`, `medium` ou `large-v3-turbo`. Maior entende melhor, mas pesa mais e baixa mais na primeira vez |
| `microphone` | `""` | Nome do microfone, como aparece nas configurações. Vazio usa o padrão do Windows. Se ele for desconectado, usa o padrão |
| `stt_partial` | `true` | Mostrar no chat o que você está falando antes de terminar a frase (só com o Whisper) |
| `tts_engine` | `"kokoro"` | Motor da fala: `"kokoro"` (voz gerada no PC) ou `"edge"` (vozes da Microsoft pela internet) |
| `kokoro_voice` | `"pm_alex"` | Voz do Kokoro: `pm_alex` ou `pm_santa` (masculinas), `pf_dora` (feminina) |
| `tts_voice` | `"pt-BR-AntonioNeural"` | Voz do Edge. A lista sai de `edge-tts --list-voices` |
| `tts_rate` | `"+20%"` | Velocidade da fala, nos dois motores: `"+20%"` mais rápida, `"-10%"` mais lenta |
| `tts_pitch` | `"+15Hz"` | Tom da voz, só no Edge: `"+10Hz"` mais agudo, `"-10Hz"` mais grave |
| `echo_filter` | `true` | Ignorar a voz do próprio Bob captada pelo microfone. Desligue se usar fones |
| `wake_words` | `["Bob", "Ei Bob", ...]` | Palavras de ativação. Acrescente variações se o reconhecedor costuma entender o nome de outro jeito |
| **Ferramentas** | | |
| `weather_location` | `""` | Cidade padrão do clima, como `"Recife"`. Vazio = descobre pelo IP, que às vezes cai na cidade do provedor de internet |
| `apps` | `{"calculadora": "Calculator", ...}` | Apelidos de aplicativos: nome falado → nome no Menu Iniciar ou caminho de um `.exe` fora dele. Útil quando o Windows está em inglês |

Exemplo:

```json
{
    "size": 150,
    "weather_location": "Recife",
    "apps": { "musica": "Spotify", "navegador": "Google Chrome" }
}
```

> **Atenção:** `apps` substitui a lista padrão inteira. Se você definir os seus apelidos, repita os padrões que quiser manter ("calculadora", "bloco de notas"...).

### Animações

Cada estado do personagem usa o arquivo `<character_folder>/<estado>.webp`: `idle.webp` (parado), `listening.webp` (pensando), `talking.webp` (falando) e `sleeping.webp` (dormindo). A boca sincronizada com a voz vem de `lipsync.webp`, com 16 quadros: 8 aberturas de boca com os olhos abertos e as mesmas 8 com os olhos fechados, para ele piscar enquanto fala.

Se faltar a animação de um estado, ele usa `idle.webp`; se faltarem todas, usa a imagem estática. Prefira **WebP animado** a GIF: o GIF só tem transparência de 1 bit e deixa a borda do personagem serrilhada por cima do papel de parede.
