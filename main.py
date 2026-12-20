import sys
from PySide6.QtWidgets import QApplication
from dotenv import load_dotenv

from src.desktop.main import Main

load_dotenv()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Main()
    window.show()
    sys.exit(app.exec())