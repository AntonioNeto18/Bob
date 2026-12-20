from PySide6.QtCore import QObject, QRect, Signal

from src.desktop.ui.dialog import Dialog
from src.desktop.ui.speaker import Speaker
from src.desktop.ui.tail_direction import TailDirection


class DialogStack(QObject):
    """Pilha de balões de fala em volta do personagem.

    Regras:
    - o balão mais recente fica colado ao personagem; só ele pode ter seta,
      e só se for uma fala do Pingo;
    - os mais antigos se afastam dele (para cima, ou para baixo se a pilha
      estiver embaixo do personagem);
    - passou de `max_dialogs` ou da borda da tela, o mais antigo sai;
    - cada balão some sozinho pelo próprio timer, e a pilha se reorganiza.

    A pilha não sabe onde o personagem está: quem informa é a Main,
    passando o retângulo dele (em coordenadas da tela) em push() e layout().
    """

    emptied = Signal()  # o último balão fechou

    SPACING = 6         # espaço entre um balão e outro
    SCREEN_MARGIN = 8   # distância mínima das laterais da tela

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self._dialogs = []      # do mais antigo para o mais recente
        self._anchor = QRect()  # retângulo do personagem na tela (último informado)
        self._screen = QRect()  # área útil da tela (último informado)

    def __len__(self):
        return len(self._dialogs)

    # --- API usada pela Main ---------------------------------------------

    def push(self, message, anchor, screen, speaker=Speaker.PINGO, persistent=False):
        """Cria um balão com a mensagem e reorganiza a pilha em volta de `anchor`.

        persistent=True: o balão não some sozinho; tire com remove().
        Retorna o balão criado.
        """
        dialog = Dialog(self.config, speaker)
        dialog.set_message(message)
        dialog.closed.connect(self._on_dialog_closed)
        dialog.persistent = persistent
        self._dialogs.append(dialog)

        while len(self._dialogs) > self.config.get("max_dialogs", 4):
            self._discard(self._dialogs[0])

        self.layout(anchor, screen)  # posiciona e só então mostra (sem "piscar")
        return dialog

    def remove(self, dialog):
        """Tira um balão da pilha (se ainda estiver nela) e reorganiza os que sobraram."""
        if dialog not in self._dialogs:
            return
        self._discard(dialog)
        if self._dialogs:
            self.layout(self._anchor, self._screen)
        else:
            self.emptied.emit()

    def layout(self, anchor, screen):
        """Reposiciona todos os balões em volta de `anchor` (personagem) dentro de `screen`."""
        self._anchor, self._screen = QRect(anchor), QRect(screen)
        if not self._dialogs:
            return

        newest = self._dialogs[-1]
        has_tail = newest.speaker is Speaker.PINGO  # só a fala do Pingo aponta para ele
        newest.set_tail(TailDirection.DOWN if has_tail else TailDirection.NONE)  # altura final antes de medir
        above = anchor.top() - newest.height() >= screen.top()
        direction = TailDirection.DOWN if above else TailDirection.UP

        edge = anchor.top() if above else anchor.bottom()  # de onde a pilha começa
        overflow = []
        for i, dialog in enumerate(reversed(self._dialogs)):  # do mais recente ao mais antigo
            x = self._centered_x(dialog, anchor, screen)
            if i == 0 and has_tail:
                dialog.set_tail(direction, anchor.center().x() - x)  # seta aponta para o personagem
            else:
                dialog.set_tail(TailDirection.NONE)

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

    def _centered_x(self, dialog, anchor, screen):
        """Centralizado no personagem, sem sair pelas laterais da tela."""
        x = anchor.center().x() - dialog.width() // 2
        return max(screen.left() + self.SCREEN_MARGIN,
                   min(x, screen.right() - dialog.width() - self.SCREEN_MARGIN))

    def _discard(self, dialog):
        """Tira da pilha sem reorganizar (usado no meio de push/layout)."""
        self._dialogs.remove(dialog)
        dialog.closed.disconnect(self._on_dialog_closed)
        dialog.hide()
        dialog.deleteLater()

    def _on_dialog_closed(self, dialog):
        """Um balão sumiu sozinho (timer): remove e reorganiza os que sobraram."""
        if dialog not in self._dialogs:
            return
        self._dialogs.remove(dialog)
        dialog.deleteLater()
        if self._dialogs:
            self.layout(self._anchor, self._screen)
        else:
            self.emptied.emit()
