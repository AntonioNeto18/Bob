import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypeAlias

from PySide6.QtWidgets import (QAbstractSpinBox, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)
from PySide6.QtGui import QFont, QGuiApplication, QPaintEvent, QScreen
from PySide6.QtCore import QPoint, Qt, Signal

from src.config import ASSETS_DIR, BASE_DIR, Config
from src.desktop.ui.confirm_dialog import ButtonStyle, ConfirmDialog
from src.desktop.ui.drag_detector import DragDetector
from src.desktop.ui.style import (BLUE, BLUE_HOVER, BORDER, FIELD_BG, FIELD_BORDER, INK, MUTED, SHADOW_OFFSET,
                                  SOFT_BLUE, font, header_button, paint_panel)
from src.voice.microphones import list_microphones

FieldKind: TypeAlias = Literal["text", "int", "bool", "choice", "select", "file", "folder", "new_file",
                               "rate", "pitch", "list", "dict"]
Option: TypeAlias = tuple[str, str]  # (valor no settings.json, texto mostrado)


def _microphone_options() -> list[Option]:
    """Os microfones do Windows, lidos de novo a cada vez que a janela abre."""
    return [("", "Padrão do Windows")] + [(name, name) for name in list_microphones()]


@dataclass(frozen=True)
class _Field:
    """Uma configuração editável: chave no settings.json, rótulo, explicação e tipo de campo."""

    key: str
    label: str
    hint: str
    kind: FieldKind
    minimum: int = 0
    maximum: int = 0
    step: int = 1
    suffix: str = ""
    choices: tuple[str, ...] = ()
    placeholder: str = ""
    options: tuple[Option, ...] = ()                       # "select": lista fechada, com texto próprio
    options_from: Callable[[], list[Option]] | None = None  # "select" com lista que muda (microfones)


SECTIONS: list[tuple[str, list[_Field]]] = [
    ("Personagem", [
        _Field("assistant_name", "Nome", "Mostrado no chat e reconhecido em \"Bob, para\".", "text"),
        _Field("size", "Tamanho", "Tamanho do personagem na tela.", "int", 80, 600, 10, " px"),
        _Field("margin", "Distância da borda", "Usada quando ele volta para o canto.", "int", 0, 200, 5, " px"),
        _Field("dialog_duration", "Tempo do balão", "Quanto tempo cada balão de fala fica na tela.",
               "int", 1000, 30000, 500, " ms"),
        _Field("max_dialogs", "Balões empilhados", "Acima disso, o mais antigo some.", "int", 1, 10),
        _Field("sleep_after", "Dormir depois de", "Sem nenhuma interação por esse tempo, ele dorme. 0 = nunca dorme.",
               "int", 0, 3600, 5, " s"),
        _Field("assistant_image", "Imagem estática", "Usada sem animação e no avatar do chat.", "file"),
        _Field("character_folder", "Pasta das animações", "Com idle.webp, listening.webp, talking.webp...",
               "folder"),
    ]),
    ("Voz", [
        _Field("listen_enabled", "Ouvir pelo microfone", "O mesmo que a opção \"Ouvir\" do menu.", "bool"),
        _Field("speak_enabled", "Falar as respostas", "O mesmo que a opção \"Falar respostas\" do menu.", "bool"),
        _Field("tts_engine", "Motor da fala",
               "O Kokoro fala pelo seu PC, sem internet; o Edge usa as vozes da Microsoft pela internet.",
               "select", options=(("kokoro", "Kokoro no PC"), ("edge", "Edge (pela internet)"))),
        _Field("kokoro_voice", "Voz do Kokoro",
               "pm_alex e pm_santa são masculinas; pf_dora, feminina. Na primeira vez a voz é baixada (~120 MB).",
               "choice", choices=("pm_alex", "pm_santa", "pf_dora")),
        _Field("tts_voice", "Voz do Edge", "Só para o Edge. Dá para digitar outra (edge-tts --list-voices).",
               "choice", choices=("pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "pt-BR-ThalitaMultilingualNeural",
                                  "pt-PT-DuarteNeural", "pt-PT-RaquelNeural")),
        _Field("tts_rate", "Velocidade da fala", "Positivo fala mais rápido; negativo, mais devagar.",
               "rate", -50, 100, 5, " %"),
        _Field("tts_pitch", "Tom da voz", "Só no Edge; o Kokoro não muda o tom. Positivo deixa a voz mais aguda.",
               "pitch", -50, 50, 5, " Hz"),
        _Field("speech_language", "Idioma da escuta", "Idioma em que você fala com ele.", "choice",
               choices=("pt-BR", "pt-PT", "en-US", "es-ES")),
        _Field("stt_engine", "Motor da escuta",
               "O Whisper roda no seu PC (rápido com placa NVIDIA); o Google manda o áudio pela internet.",
               "select", options=(("realtime", "Whisper no PC (RealtimeSTT)"), ("google", "Google (pela internet)"))),
        _Field("stt_model", "Modelo do Whisper",
               "Maior entende melhor, mas pesa mais. Na primeira vez o modelo é baixado.", "choice",
               choices=("tiny", "base", "small", "medium", "large-v3-turbo")),
        _Field("microphone", "Microfone", "De onde ele te escuta.", "select", options_from=_microphone_options),
        _Field("stt_partial", "Mostrar o que estou falando",
               "No chat, enquanto você fala (só com o Whisper).", "bool"),
        _Field("echo_filter", "Filtrar o eco",
               "Ignora a própria voz dele captada pelo microfone. Desligue se usar fones.", "bool"),
        _Field("wake_words", "Palavras de ativação",
               "Separadas por vírgula. Uma frase que começa com elas nunca é tratada como eco.", "list"),
    ]),
    ("Agente", [
        _Field("model", "Modelo", "Modelo do Groq que responde as perguntas.", "choice",
               choices=("openai/gpt-oss-20b", "openai/gpt-oss-120b")),
        _Field("groq_base_url", "Endereço da API", "API compatível com a da OpenAI.", "text"),
        _Field("instruction_file", "Personalidade", "Arquivo com a personalidade e as regras de resposta.", "file"),
        _Field("memory_file", "Arquivo da memória", "Banco SQLite com o histórico das conversas.", "new_file"),
        _Field("memory_limit", "Mensagens lembradas", "Quantas mensagens do histórico vão junto a cada pergunta.",
               "int", 1, 200),
    ]),
    ("Ferramentas", [
        _Field("weather_location", "Cidade do clima", "Vazio: descobre onde o computador está pelo IP.", "text",
               placeholder="ex.: Recife"),
        _Field("apps", "Apelidos de aplicativos",
               "Um por linha: apelido = nome no Menu Iniciar (ou caminho de um .exe).", "dict",
               placeholder="calculadora = Calculator"),
    ]),
]

# Ícones dos campos (o estilo personalizado do Qt apaga a setinha do combo e o "check" da caixinha)
ARROW_ICON: str = (ASSETS_DIR / "ui" / "chevron-down.svg").as_posix()
CHECK_ICON: str = (ASSETS_DIR / "ui" / "check.svg").as_posix()

FIELDS: dict[str, _Field] = {field.key: field for _, fields in SECTIONS for field in fields}

STYLE: str = f"""
    QWidget#form {{ background: white; }}
    QLabel {{ color: {INK}; background: transparent; }}
    QLabel#section {{ color: {BLUE}; }}
    QLabel#hint {{ color: {MUTED}; }}
    QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {{
        background: {FIELD_BG}; color: {INK}; border: 2px solid {FIELD_BORDER}; border-radius: 10px;
        padding: 4px 8px; selection-background-color: #9fb8ff;
    }}
    QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {BLUE}; }}
    QComboBox::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow {{ image: url("{ARROW_ICON}"); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{ background: white; color: {INK}; selection-background-color: {FIELD_BORDER}; }}
    QCheckBox {{ color: {INK}; spacing: 8px; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px;
                            border: 2px solid {FIELD_BORDER}; background: {FIELD_BG}; }}
    QCheckBox::indicator:checked {{ background: {BLUE}; border-color: {BLUE}; image: url("{CHECK_ICON}"); }}
    QPushButton#browse {{ background: {FIELD_BG}; color: {INK}; border: 2px solid {FIELD_BORDER};
                          border-radius: 10px; padding: 4px 10px; }}
    QPushButton#browse:hover {{ border-color: {BLUE}; }}
    QPushButton#step {{ background: {FIELD_BG}; color: {BLUE}; border: 2px solid {FIELD_BORDER}; border-radius: 15px; }}
    QPushButton#step:hover {{ border-color: {BLUE}; }}
"""

# Igual à barra de rolagem do chat (fica na área rolável, não no formulário)
SCROLL_STYLE: str = """
    QScrollArea, QScrollArea > QWidget > QWidget { background: white; }
    QScrollBar:vertical { width: 8px; background: transparent; margin: 4px 2px; }
    QScrollBar::handle:vertical { background: #c9d3f2; border-radius: 3px; min-height: 30px; }
    QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
    QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

PRIMARY_BUTTON: str = f"""
    QPushButton {{ color: white; background: {BLUE}; border: none; border-radius: 17px; padding: 0 20px; }}
    QPushButton:hover {{ background: {BLUE_HOVER}; }}
    QPushButton:disabled {{ background: {SOFT_BLUE}; }}
"""

# As abas: "pílulas" claras, a escolhida fica azul
TAB_BUTTON: str = f"""
    QPushButton {{ color: {INK}; background: {FIELD_BG}; border: 2px solid {FIELD_BORDER}; border-radius: 17px;
                   padding: 0 18px; }}
    QPushButton:hover {{ border-color: {BLUE}; color: {BLUE}; }}
    QPushButton:checked {{ color: white; background: {BLUE}; border-color: {BLUE}; }}
"""

SECONDARY_BUTTON: str = f"""
    QPushButton {{ color: {INK}; background: white; border: 2px solid {FIELD_BORDER}; border-radius: 17px;
                   padding: 0 16px; }}
    QPushButton:hover {{ border-color: {BLUE}; color: {BLUE}; }}
"""


class SettingsWindow(QWidget):
    """Janela de configurações: mostra o settings.json em campos e avisa o que o usuário fez.

    Só exibe e valida o que foi digitado. Quem salva no settings.json e aplica as mudanças
    é a Interface (sinais applied e restore_requested). Arrasta-se pelo cabeçalho, igual ao chat.
    """

    applied: Signal = Signal(dict)           # valores novos, já validados (Aplicar ou "Salvar" ao fechar)
    restore_requested: Signal = Signal()     # confirmou "Restaurar padrão"
    close_requested: Signal = Signal()       # pode fechar (sem mudanças pendentes ou já resolvidas)
    drag_moved: Signal = Signal(QPoint)
    drag_finished: Signal = Signal()

    WIDTH: int = 1100
    HEIGHT: int = 700
    SCREEN_MARGIN: int = 40  # em telas menores que isso + a margem, a janela encolhe para caber
    HEADER_HEIGHT: int = 58
    COLUMNS: int = 2         # campos lado a lado em cada aba
    TITLE: str = "Configurações"

    def __init__(self, config: Config) -> None:
        """Monta a janela com um campo para cada configuração."""
        super().__init__()
        self.config: Config = config
        self._editors: dict[str, QWidget] = {}
        self._saved: dict[str, Any] = {}  # o que está no settings.json, no formato dos campos

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        # Janela transparente: o painel branco arredondado é desenhado no paintEvent
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._width: int
        self._height: int
        self._width, self._height = self._fit_to_screen()
        self.setFixedSize(self._width + SHADOW_OFFSET, self._height + SHADOW_OFFSET)
        self.setWindowTitle(self.TITLE)

        self._status: QLabel
        self._drag: DragDetector
        self._apply_button: QPushButton
        self._tabs: list[QPushButton] = []  # uma aba por seção de SECTIONS, na mesma ordem
        self._pages: QStackedWidget

        layout: QVBoxLayout = QVBoxLayout(self)
        layout.setContentsMargins(BORDER, BORDER, BORDER + SHADOW_OFFSET, BORDER + SHADOW_OFFSET)
        layout.setSpacing(0)
        layout.addWidget(self._build_header())
        layout.addWidget(self._build_tab_bar())
        layout.addWidget(self._build_pages(), 1)
        layout.addWidget(self._build_footer())
        self.load()

    # --- API usada pela Interface ----------------------------------------

    def load(self) -> None:
        """Preenche os campos com o que está salvo agora, descartando o que não foi aplicado."""
        for key, field in FIELDS.items():
            if field.options_from is not None:
                self._fill_options(field)  # ex.: um microfone plugado depois que o app abriu
            self._write(field, self.config.get(key))
        self._saved = self.values()
        self._update_status()

    def sync_value(self, key: str, value: Any) -> None:
        """Atualiza um campo que mudou por fora (ex.: "Ouvir" no menu) sem marcá-lo como alterado."""
        field: _Field | None = FIELDS.get(key)
        if field is None:
            return
        self._write(field, value)
        self._saved[key] = self._read(field)
        self._update_status()

    def values(self) -> dict[str, Any]:
        """Devolve o que está nos campos, no formato do settings.json."""
        return {key: self._read(field) for key, field in FIELDS.items()}

    def is_dirty(self) -> bool:
        """Diz se há mudanças nos campos que ainda não foram aplicadas."""
        return self.values() != self._saved

    @property
    def current_tab(self) -> str:
        """O nome da aba aberta."""
        return SECTIONS[self._pages.currentIndex()][0]

    def show_tab(self, title: str) -> None:
        """Abre a aba com esse nome (ex.: "Voz")."""
        for index, (section, _) in enumerate(SECTIONS):
            if section == title:
                self._tabs[index].setChecked(True)
                self._pages.setCurrentIndex(index)

    def show_and_raise(self) -> None:
        """Mostra a janela por cima de tudo, já ativa."""
        self.show()
        self.raise_()
        self.activateWindow()

    # --- Montagem ----------------------------------------------------------

    def _build_header(self) -> QWidget:
        """Monta o cabeçalho azul com título, situação das mudanças e botão de fechar."""
        header: QWidget = QWidget()
        header.setFixedHeight(self.HEADER_HEIGHT)
        row: QHBoxLayout = QHBoxLayout(header)
        row.setContentsMargins(18, 8, 10, 8)
        row.setSpacing(10)

        texts: QVBoxLayout = QVBoxLayout()
        texts.setSpacing(0)
        title: QLabel = QLabel(self.TITLE)
        title.setFont(font(16, QFont.Weight.Bold))
        title.setStyleSheet("color: white;")
        self._status = QLabel()
        self._status.setFont(font(12))
        self._status.setStyleSheet("color: #e4eaff;")
        texts.addWidget(title)
        texts.addWidget(self._status)
        row.addLayout(texts, 1)

        # Os rótulos deixam o mouse passar: arrastar por cima deles arrasta a janela
        for label in (title, self._status):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        close: QPushButton = header_button("✕", "Fechar")
        close.clicked.connect(self._on_close_clicked)
        row.addWidget(close)

        self._drag = DragDetector(header)  # o X recebe os próprios cliques; o resto arrasta
        self._drag.drag_moved.connect(self.drag_moved)
        self._drag.drag_finished.connect(self.drag_finished)
        return header

    def _build_tab_bar(self) -> QWidget:
        """Monta a fileira de abas, uma por seção (Personagem, Voz...)."""
        bar: QWidget = QWidget()
        bar.setStyleSheet(f"background: transparent; border-bottom: 1px solid {FIELD_BORDER};")
        row: QHBoxLayout = QHBoxLayout(bar)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(8)
        group: QButtonGroup = QButtonGroup(bar)  # só uma aba marcada por vez
        for index, (title, _) in enumerate(SECTIONS):
            tab: QPushButton = QPushButton(title)
            tab.setCheckable(True)
            tab.setFixedHeight(34)
            tab.setFont(font(13, QFont.Weight.DemiBold))
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tab.setStyleSheet(TAB_BUTTON)
            tab.clicked.connect(lambda _=False, page=index: self._pages.setCurrentIndex(page))
            group.addButton(tab)
            self._tabs.append(tab)
            row.addWidget(tab)
        row.addStretch(1)
        self._tabs[0].setChecked(True)
        return bar

    def _build_pages(self) -> QStackedWidget:
        """Monta uma página rolável por seção, com os campos em colunas."""
        self._pages = QStackedWidget()
        for _, fields in SECTIONS:
            self._pages.addWidget(self._build_page(fields))
        return self._pages

    def _build_page(self, fields: list[_Field]) -> QScrollArea:
        """Monta a página de uma aba: os campos lado a lado, rolando se não couberem."""
        scroll: QScrollArea = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(SCROLL_STYLE)

        form: QWidget = QWidget()
        form.setObjectName("form")
        form.setStyleSheet(STYLE)
        grid: QGridLayout = QGridLayout(form)
        grid.setContentsMargins(24, 18, 24, 18)
        grid.setHorizontalSpacing(32)
        grid.setVerticalSpacing(18)
        for position, field in enumerate(fields):
            grid.addWidget(self._build_field(field), position // self.COLUMNS, position % self.COLUMNS,
                           Qt.AlignmentFlag.AlignTop)
        for column in range(self.COLUMNS):
            grid.setColumnStretch(column, 1)  # colunas da mesma largura
        grid.setRowStretch(len(fields) // self.COLUMNS + 1, 1)  # empurra os campos para cima

        scroll.setWidget(form)
        return scroll

    def _build_field(self, field: _Field) -> QWidget:
        """Monta um campo: rótulo, editor e a explicação embaixo."""
        box: QWidget = QWidget()
        layout: QVBoxLayout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        if field.kind == "bool":  # a caixinha já traz o rótulo
            check: QCheckBox = QCheckBox(field.label)
            check.setFont(font(13, QFont.Weight.DemiBold))
            check.setCursor(Qt.CursorShape.PointingHandCursor)
            check.toggled.connect(self._update_status)
            self._editors[field.key] = check
            layout.addWidget(check)
        else:
            label: QLabel = QLabel(field.label)
            label.setFont(font(13, QFont.Weight.DemiBold))
            layout.addWidget(label)
            layout.addWidget(self._build_editor(field))

        hint: QLabel = QLabel(field.hint)
        hint.setObjectName("hint")
        hint.setFont(font(11))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return box

    def _build_editor(self, field: _Field) -> QWidget:
        """Cria o editor certo para o tipo do campo e o guarda em _editors."""
        if field.kind in ("int", "rate", "pitch"):
            spin: QSpinBox = QSpinBox()
            spin.setRange(field.minimum, field.maximum)
            spin.setSingleStep(field.step)
            spin.setSuffix(field.suffix)
            spin.setFont(font(13))
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)  # setinhas viram botões "−" e "+"
            spin.valueChanged.connect(self._update_status)
            self._editors[field.key] = spin
            stepper: QWidget = QWidget()
            stepper_layout: QHBoxLayout = QHBoxLayout(stepper)
            stepper_layout.setContentsMargins(0, 0, 0, 0)
            stepper_layout.setSpacing(6)
            stepper_layout.addWidget(spin, 1)
            for sign, step in (("−", spin.stepDown), ("+", spin.stepUp)):
                button: QPushButton = QPushButton(sign)
                button.setObjectName("step")
                button.setFixedSize(30, 30)
                button.setFont(font(16, QFont.Weight.Bold))
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setAutoRepeat(True)  # segurar o botão continua mudando
                button.clicked.connect(step)
                stepper_layout.addWidget(button)
            return stepper
        if field.kind == "select":
            select: QComboBox = QComboBox()
            select.setFont(font(13))
            select.currentIndexChanged.connect(self._update_status)
            self._editors[field.key] = select
            self._fill_options(field)
            return select
        if field.kind == "choice":
            combo: QComboBox = QComboBox()
            combo.setEditable(True)  # dá para digitar uma opção que não está na lista
            combo.addItems(list(field.choices))
            combo.setFont(font(13))
            combo.currentTextChanged.connect(self._update_status)
            self._editors[field.key] = combo
            return combo
        if field.kind == "dict":
            text: QPlainTextEdit = QPlainTextEdit()
            text.setPlaceholderText(field.placeholder)
            text.setFont(font(13))
            text.setFixedHeight(110)
            text.textChanged.connect(self._update_status)
            self._editors[field.key] = text
            return text

        line: QLineEdit = QLineEdit()
        line.setPlaceholderText(field.placeholder)
        line.setFont(font(13))
        line.textChanged.connect(self._update_status)
        self._editors[field.key] = line
        if field.kind not in ("file", "folder", "new_file"):
            return line

        # Caminhos: campo de texto + botão para escolher no computador
        row: QWidget = QWidget()
        row_layout: QHBoxLayout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(6)
        browse: QPushButton = QPushButton("Escolher...")
        browse.setObjectName("browse")
        browse.setFont(font(12))
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.clicked.connect(lambda: self._browse(field, line))
        row_layout.addWidget(line, 1)
        row_layout.addWidget(browse)
        return row

    def _build_footer(self) -> QWidget:
        """Monta a barra de baixo com "Restaurar padrão" e "Aplicar"."""
        box: QWidget = QWidget()
        box.setStyleSheet(f"background: transparent; border-top: 1px solid {FIELD_BORDER};")
        row: QHBoxLayout = QHBoxLayout(box)
        row.setContentsMargins(14, 10, 14, 12)
        row.setSpacing(8)

        restore: QPushButton = QPushButton("Restaurar padrão")
        restore.setFixedHeight(34)
        restore.setFont(font(13, QFont.Weight.DemiBold))
        restore.setCursor(Qt.CursorShape.PointingHandCursor)
        restore.setStyleSheet(SECONDARY_BUTTON)
        restore.clicked.connect(self._on_restore_clicked)
        row.addWidget(restore)
        row.addStretch(1)

        self._apply_button = QPushButton("Aplicar")
        self._apply_button.setFixedHeight(34)
        self._apply_button.setFont(font(13, QFont.Weight.Bold))
        self._apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apply_button.setStyleSheet(PRIMARY_BUTTON)
        self._apply_button.clicked.connect(self._on_apply_clicked)
        row.addWidget(self._apply_button)
        return box

    # --- Leitura e escrita dos campos -------------------------------------

    def _fill_options(self, field: _Field) -> None:
        """Preenche a lista de um campo "select" com as opções fixas ou as lidas agora."""
        options: list[Option] = list(field.options)
        if field.options_from is not None:
            try:
                options = field.options_from()
            except Exception as e:  # ex.: PyAudio sem nenhum dispositivo de áudio
                print(f"[configurações] Não deu para listar as opções de {field.key}: {type(e).__name__}: {e}")
                options = [("", "Padrão do Windows")]
        combo: QWidget = self._editors[field.key]
        if not isinstance(combo, QComboBox):
            return
        combo.blockSignals(True)  # trocar a lista não é uma mudança sua
        combo.clear()
        for value, label in options:
            combo.addItem(label, value)
        combo.blockSignals(False)

    def _read(self, field: _Field) -> Any:
        """Lê o valor de um campo, já no formato que vai para o settings.json."""
        editor: QWidget = self._editors[field.key]
        if isinstance(editor, QCheckBox):
            return editor.isChecked()
        if isinstance(editor, QSpinBox):
            if field.kind == "rate":
                return f"{editor.value():+d}%"   # edge-tts espera "+20%" / "-10%"
            if field.kind == "pitch":
                return f"{editor.value():+d}Hz"  # e "+15Hz" / "-5Hz"
            return editor.value()
        if isinstance(editor, QComboBox) and field.kind == "select":
            return str(editor.currentData() or "")
        if isinstance(editor, QComboBox):
            return editor.currentText().strip()
        if isinstance(editor, QPlainTextEdit):
            return _parse_aliases(editor.toPlainText())
        if isinstance(editor, QLineEdit):
            if field.kind == "list":
                return [word.strip() for word in editor.text().split(",") if word.strip()]
            return editor.text().strip()
        raise TypeError(f"Editor desconhecido para {field.key}")

    def _write(self, field: _Field, value: Any) -> None:
        """Mostra um valor do settings.json no campo correspondente."""
        editor: QWidget = self._editors[field.key]
        if isinstance(editor, QCheckBox):
            editor.setChecked(bool(value))
        elif isinstance(editor, QSpinBox):
            editor.setValue(_parse_number(value))
        elif isinstance(editor, QComboBox) and field.kind == "select":
            index: int = editor.findData(str(value or ""))
            if index < 0:  # ex.: o microfone salvo foi desconectado; continua escolhido até você trocar
                editor.addItem(f"{value} (não encontrado)", str(value))
                index = editor.count() - 1
            editor.setCurrentIndex(index)
        elif isinstance(editor, QComboBox):
            editor.setCurrentText(str(value or ""))
        elif isinstance(editor, QPlainTextEdit):
            aliases: dict[str, str] = value if isinstance(value, dict) else {}
            editor.setPlainText("\n".join(f"{alias} = {name}" for alias, name in aliases.items()))
        elif isinstance(editor, QLineEdit):
            if field.kind == "list":
                editor.setText(", ".join(value) if isinstance(value, list) else "")
            else:
                editor.setText(str(value or ""))

    # --- Ações -------------------------------------------------------------

    def _apply(self) -> bool:
        """Valida os campos e, se estiver tudo certo, manda aplicar; diz se aplicou."""
        problems: list[str] = self._problems()
        if problems:
            _message(self, "Confira as configurações", "\n".join(problems), [("Entendi", "primary")])
            return False
        values: dict[str, Any] = self.values()
        self.applied.emit(values)
        self._saved = values
        self._update_status()
        return True

    def _on_apply_clicked(self) -> None:
        """Aplica e, se deu certo, fecha a janela."""
        if self._apply():
            self.close_requested.emit()

    def _on_restore_clicked(self) -> None:
        """Pergunta antes de voltar tudo para o padrão."""
        answer: int = _message(
            self, "Restaurar padrão",
            "Todas as configurações voltam ao padrão, inclusive as que você já tinha salvo. Continuar?",
            [("Restaurar", "primary"), ("Cancelar", "secondary")])
        if answer == 0:
            self.restore_requested.emit()

    def _on_close_clicked(self) -> None:
        """Fecha; se houver mudanças não aplicadas, pergunta antes se quer salvar."""
        if self.is_dirty():
            answer: int = _message(
                self, "Salvar as alterações?",
                "Você mudou algumas configurações e ainda não aplicou. Quer salvar antes de fechar?",
                [("Salvar", "primary"), ("Descartar", "danger"), ("Cancelar", "secondary")])
            if answer == 2 or answer < 0:
                return  # cancelou: continua aberta
            if answer == 0 and not self._apply():
                return  # tem erro nos campos: continua aberta para corrigir
            if answer == 1:
                self.load()  # descarta: na próxima vez abre com o que está salvo
        self.close_requested.emit()

    def _browse(self, field: _Field, line: QLineEdit) -> None:
        """Abre o seletor de arquivo ou pasta e põe o caminho escolhido no campo."""
        start: str = str(_resolve(line.text()) if line.text() else BASE_DIR)
        chosen: str
        if field.kind == "folder":
            chosen = QFileDialog.getExistingDirectory(self, field.label, start)
        elif field.kind == "new_file":
            chosen = QFileDialog.getSaveFileName(self, field.label, start,
                                                 options=QFileDialog.Option.DontConfirmOverwrite)[0]
        else:
            chosen = QFileDialog.getOpenFileName(self, field.label, start)[0]
        if chosen:
            line.setText(_relative(Path(chosen)))

    def _problems(self) -> list[str]:
        """Lista o que impede de aplicar: campos obrigatórios vazios e caminhos que não existem."""
        values: dict[str, Any] = self.values()
        problems: list[str] = []
        for key in ("assistant_name", "model", "groq_base_url"):
            if not values[key]:
                problems.append(f"Preencha \"{FIELDS[key].label}\".")
        for key, field in FIELDS.items():
            if field.kind not in ("file", "folder", "new_file") or not values[key]:
                continue
            path: Path = _resolve(values[key])
            missing: bool = (not path.is_file() if field.kind == "file" else
                             not path.is_dir() if field.kind == "folder" else
                             not path.parent.is_dir())
            if missing:
                problems.append(f"\"{field.label}\": não encontrei {values[key]}.")
        return problems

    def _update_status(self) -> None:
        """Mostra no cabeçalho e nas abas se há mudanças pendentes e habilita "Aplicar" só nesse caso."""
        values: dict[str, Any] = self.values() if self._saved else {}
        dirty: bool = bool(self._saved) and values != self._saved
        self._status.setText("alterações não aplicadas" if dirty else "tudo salvo")
        self._apply_button.setEnabled(dirty)
        for tab, (title, fields) in zip(self._tabs, SECTIONS):
            changed: bool = dirty and any(values[field.key] != self._saved.get(field.key) for field in fields)
            tab.setText(f"{title} •" if changed else title)  # a bolinha diz em que aba você mexeu

    def _fit_to_screen(self) -> tuple[int, int]:
        """Largura e altura da janela: o tamanho normal ou, em telas pequenas, o que couber."""
        screen: QScreen | None = QGuiApplication.primaryScreen()
        if screen is None:
            return self.WIDTH, self.HEIGHT
        width: int = min(self.WIDTH, screen.availableGeometry().width() - self.SCREEN_MARGIN)
        height: int = min(self.HEIGHT, screen.availableGeometry().height() - self.SCREEN_MARGIN)
        return width, height

    def paintEvent(self, event: QPaintEvent) -> None:
        """Desenha o painel branco arredondado com cabeçalho azul, sombra e contorno."""
        paint_panel(self, self._width, self._height, self.HEADER_HEIGHT)


def _message(parent: QWidget, title: str, text: str, buttons: list[tuple[str, ButtonStyle]]) -> int:
    """Pergunta numa janela na frente das configurações e devolve o índice do botão clicado (-1 se fechou)."""
    dialog: ConfirmDialog = ConfirmDialog(parent, title, text, buttons)
    dialog.exec()
    return dialog.choice


def _parse_number(value: Any) -> int:
    """Converte 20, "+20%" ou "-5Hz" em número inteiro (0 se não der)."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    match: re.Match[str] | None = re.match(r"\s*([+-]?\d+)", str(value or ""))
    return int(match.group(1)) if match else 0


def _parse_aliases(text: str) -> dict[str, str]:
    """Lê as linhas "apelido = nome" do campo de apelidos (linhas sem "=" são ignoradas)."""
    aliases: dict[str, str] = {}
    for line in text.splitlines():
        alias: str
        separator: str
        name: str
        alias, separator, name = line.partition("=")
        if separator and alias.strip() and name.strip():
            aliases[alias.strip()] = name.strip()
    return aliases


def _resolve(value: str) -> Path:
    """Resolve um caminho do settings.json a partir da raiz do projeto, como o Config faz."""
    path: Path = Path(value)
    return path if path.is_absolute() else BASE_DIR / path


def _relative(path: Path) -> str:
    """Guarda caminhos de dentro do projeto como relativos, para o projeto poder mudar de pasta."""
    try:
        return path.resolve().relative_to(BASE_DIR).as_posix()
    except ValueError:
        return str(path)
