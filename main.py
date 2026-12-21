import sys
from PySide6.QtWidgets import QApplication
from dotenv import load_dotenv

from src.desktop.interface import Interface

load_dotenv()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Interface()
    window.show()
    sys.exit(app.exec())