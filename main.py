import sys

from dotenv import load_dotenv
from PySide6.QtWidgets import QApplication

from src.desktop.interface import Interface

load_dotenv()

if __name__ == "__main__":
    app: QApplication = QApplication(sys.argv)
    window: Interface = Interface()
    window.show()
    sys.exit(app.exec())
