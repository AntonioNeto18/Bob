from PySide6.QtCore import QObject, QRect, Signal

from src.config import Config
from src.desktop.ui.dialog import Dialog
from src.desktop.ui.tail_direction import TailDirection


class DialogStack(QObject):
    """Pilha de balões de fala do Pingo em volta do personagem.

    (As mensagens do usuário não viram balão: aparecem só na janela de chat.)

    Regras:
    - o balão mais recente fica colado ao personagem e só ele tem seta;
    - os mais antigos se afastam dele (para cima, ou para baixo se a pilha
      estiver embaixo do personagem);
    - passou de `max_dialogs` ou da borda da tela, o mais antigo sai;
    - cada balão some sozinho pelo próprio timer, e a pilha se reorganiza.

    A pilha não sabe onde o personagem está: quem informa é a Interface,
    passando o retângulo dele (em coordenadas da tela) em push() e layout().
    """

    emptied: Signal = Signal()  # o último balão fechou

    SPACING: int = 6         # espaço entre um balão e outro
    SCREEN_MARGIN: int = 8   # distância mínima das laterais da tela

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        """Cria a pilha vazia."""
        super().__init__(parent)
        self.config: Config = config
        self._dialogs: list[Dialog] = []   # do mais antigo para o mais recente
        self._anchor: QRect = QRect()      # retângulo do personagem na tela (último informado)
        self._screen: QRect = QRect()      # área útil da tela (último informado)

    def __len__(self) -> int:
        """Devolve quantos balões estão na pilha."""
        return len(self._dialogs)

    # --- API usada pela Interface ----------------------------------------

    def push(self, message: str, anchor: QRect, screen: QRect, persistent: bool = False) -> Dialog:
        """Cria um balão com a mensagem e reorganiza a pilha em volta do personagem."""
        # persistent=True: o balão não some sozinho; tire com remove()
        dialog: Dialog = Dialog(self.config)
        dialog.set_message(message)
        dialog.closed.connect(self._on_dialog_closed)
        dialog.persistent = persistent
        self._dialogs.append(dialog)

        while len(self._dialogs) > self.config.get("max_dialogs", 4):
            self._discard(self._dialogs[0])

        self.layout(anchor, screen)  # posiciona e só então mostra (sem "piscar")
        return dialog

    def remove(self, dialog: Dialog) -> None:
        """Tira um balão da pilha (se ainda estiver nela) e reorganiza os que sobraram."""
        if dialog not in self._dialogs:
            return
        self._discard(dialog)
        if self._dialogs:
            self.layout(self._anchor, self._screen)
        else:
            self.emptied.emit()

    def layout(self, anchor: QRect, screen: QRect) -> None:
        """Reposiciona todos os balões em volta do personagem dentro da tela."""
        self._anchor = QRect(anchor)
        self._screen = QRect(screen)
        if not self._dialogs:
            return

        newest: Dialog = self._dialogs[-1]
        newest.set_tail(TailDirection.DOWN)  # altura final (com a seta) antes de medir
        above: bool = anchor.top() - newest.height() >= screen.top()
        direction: TailDirection = TailDirection.DOWN if above else TailDirection.UP

        edge: int = anchor.top() if above else anchor.bottom()  # de onde a pilha começa
        overflow: list[Dialog] = []
        for i, dialog in enumerate(reversed(self._dialogs)):  # do mais recente ao mais antigo
            x: int = self._centered_x(dialog, anchor, screen)
            if i == 0:
                dialog.set_tail(direction, anchor.center().x() - x)  # seta aponta para o personagem
            else:
                dialog.set_tail(TailDirection.NONE)

            y: int
            fits: bool
            if above:
                y = edge - dialog.height()
                fits = y >= screen.top()
                edge = y - self.SPACING
            else:
                y = edge
                fits = y + dialog.height() <= screen.bottom()
                edge = y + dialog.height() + self.SPACING

            if not fits and i > 0:  # o mais recente sempre aparece
                overflow = list(reversed(self._dialogs))[i:]
                break

            dialog.move(x, y)
            if not dialog.isVisible():
                dialog.popup(dialog.persistent)  # só balões novos: os antigos mantêm o timer que já tinham

        for dialog in overflow:
            self._discard(dialog)

    # --- Interno ---------------------------------------------------------

    def _centered_x(self, dialog: Dialog, anchor: QRect, screen: QRect) -> int:
        """Centraliza o balão no personagem sem sair pelas laterais da tela."""
        x: int = anchor.center().x() - dialog.width() // 2
        return max(screen.left() + self.SCREEN_MARGIN,
                   min(x, screen.right() - dialog.width() - self.SCREEN_MARGIN))

    def _discard(self, dialog: Dialog) -> None:
        """Tira o balão da pilha sem reorganizar (usado no meio de push/layout)."""
        self._dialogs.remove(dialog)
        dialog.closed.disconnect(self._on_dialog_closed)
        dialog.hide()
        dialog.deleteLater()

    def _on_dialog_closed(self, dialog: Dialog) -> None:
        """Remove um balão que sumiu sozinho e reorganiza os que sobraram."""
        if dialog not in self._dialogs:
            return
        self._dialogs.remove(dialog)
        dialog.deleteLater()
        if self._dialogs:
            self.layout(self._anchor, self._screen)
        else:
            self.emptied.emit()
