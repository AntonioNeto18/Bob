import sys
from PySide6.QtWidgets import QApplication

from src.ui.main import Main

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Main()
    window.show()
    sys.exit(app.exec())