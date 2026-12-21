# Pingo

O Pingo é um mascote de companhia para a área de trabalho, feito em Python com PySide6 (Qt).
Ele fica num cantinho da tela, por cima das outras janelas, sem moldura e com fundo transparente.

<p align="center">
  <img src="assets/character/idle.webp" alt="Pingo, uma gotinha azul com antena, respirando e piscando" width="180">
</p>

## Funcionalidades

- Janela transparente e sem moldura, sempre por cima e fora da barra de tarefas
- Abre no canto inferior direito, sem ficar atrás da barra de tarefas
- Arraste o personagem com o botão esquerdo; a posição é lembrada entre execuções
- Ao clicar, ele balança e abre uma janela de chat estilo WhatsApp (canto inferior esquerdo, arrastável pelo cabeçalho); clicar de novo ou no X fecha
- As respostas do Pingo também aparecem num balão de fala estilo cartoon em cima dele, que se ajusta ao texto, aparece acima ou abaixo conforme o espaço na tela e some sozinho; vários balões se empilham, com o mais recente colado ao personagem
- Animações por estado: parado ele respira e pisca; pensando, olha para cima de um lado para o outro com a antena acesa; falando, a boca acompanha a voz
- Voz: ouve pelo microfone e fala as respostas; dá para interromper clicando, falando por cima ou dizendo "para"
- Menu no botão direito: **Ouvir**, **Falar respostas**, **Voltar para o canto** e **Sair**
- Se faltar a animação de um estado, usa a de `idle`; se faltarem as animações, usa a imagem estática

## Requisitos

- Python 3.10 ou superior (desenvolvido e testado com 3.13)
- Windows (é onde foi testado; Linux e macOS devem funcionar, mas transparência e "sempre por cima" variam por sistema)

## Instalação

```powershell
git clone <url-do-repositorio>
cd <pasta-do-repositorio>

python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> Se o PowerShell bloquear o `Activate.ps1`, rode uma vez:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

No Linux/macOS, ative com `source venv/bin/activate`.

## Como rodar

```powershell
python main.py
```

Para fechar, clique com o botão direito no personagem e escolha **Sair**.

## Configuração

As preferências ficam em `config.json`, na raiz do projeto. O arquivo é criado automaticamente na primeira vez que algo é salvo (por exemplo, ao arrastar o personagem) e não vai para o Git. Todas as chaves são opcionais:

| Chave | Padrão | Descrição |
|---|---|---|
| `assistant_name` | `"Pingo"` | Nome do assistente, usado nas falas |
| `assistant_image` | `"assets/assistant.png"` | Imagem estática do personagem (PNG com fundo transparente), usada quando não há animação |
| `character_folder` | `"assets/character"` | Pasta com as animações de cada estado (veja abaixo) |
| `size` | `200` | Tamanho do personagem em pixels |
| `margin` | `20` | Distância do canto da tela |
| `dialog_duration` | `3000` | Tempo, em milissegundos, que cada balão de fala fica visível |
| `max_dialogs` | `4` | Máximo de balões empilhados; acima disso, o mais antigo sai |
| `position` | — | Última posição da janela, salva automaticamente |

Exemplo:

```json
{
    "size": 150,
    "dialog_duration": 5000
}
```

## Estrutura do projeto

```
.
├── main.py              # Ponto de entrada
├── requirements.txt
├── assets/
│   ├── assistant.png    # Imagem estática (fallback)
│   └── character/       # Uma animação por estado: idle.webp, talking.webp...
└── src/
    ├── config.py        # Leitura e gravação do config.json
    ├── agent/           # Agente (OpenAI Agents SDK + Groq) e ferramentas
    ├── voice/           # Escuta, fala, interrupção e boca acompanhando a voz (sem Qt)
    ├── assistant/       # Regras do assistente, sem Qt
    │   ├── service.py          # AssistantService: conversa, voz, interrupções e threads
    │   └── state.py            # AssistantState: IDLE, THINKING, SPEAKING
    ├── cli/             # Chat pelo terminal (python -m src.cli.main)
    └── desktop/         # Só exibição (PySide6)
        ├── interface.py        # Janela principal: posição na tela, menu, balões e chat
        ├── service_bridge.py   # Leva os avisos do serviço para a thread da interface
        └── ui/
            ├── character.py        # Personagem: desenho, animação e interpretação do mouse
            ├── character_state.py  # Enum das animações do personagem (idle, talking, listening)
            ├── chat.py             # Janela de conversa (estilo WhatsApp), arrastável
            ├── dialog.py           # Um balão de fala (janela separada)
            ├── dialog_stack.py     # Pilha de balões: empilhamento, limite e ciclo de vida
            ├── drag_detector.py    # Transforma o mouse em clique ou arraste (personagem e chat)
            ├── speaker.py          # Enum de quem mandou a mensagem no chat
            └── tail_direction.py   # Enum da direção da setinha do balão
```

### Como as peças conversam

O `Character` não sabe que existe uma janela: ele só interpreta o mouse e emite sinais (`clicked`, `drag_moved`, `drag_finished`, `menu_requested`).
A `Interface` conecta esses sinais e é a única responsável pela posição das janelas na tela.
Cada `Dialog` é uma janela própria, para que a janela do personagem nunca mude de tamanho. O `DialogStack` cria, empilha e descarta os balões; a `Interface` só informa onde o personagem está na tela (`push` e `layout`).
O `Character` sabe *tocar* um estado (`set_state`); quem decide *quando* trocar é a `Interface` (por exemplo: `TALKING` ao abrir o balão, `IDLE` quando o `DialogStack` emite `emptied`, ou seja, quando o último balão some).

### Animações e estados

Cada estado do `CharacterState` é ligado a um arquivo por convenção de nome: `<character_folder>/<estado em minúsculas>.webp`.
Para criar um estado novo, acrescente o membro no enum e coloque o arquivo na pasta; se o arquivo ainda não existir, o personagem usa `idle.webp`.

Use **WebP animado** (ou GIF, mas evite): o GIF só tem transparência de 1 bit, o que deixa a borda do personagem serrilhada ou com halo por cima do papel de parede.
O balanço ao clicar é feito por código e funciona por cima de qualquer animação.
