
import sys

from PyQt5.QtWidgets import QApplication

from config.constants import APP_NAME, APP_ORGANIZATION
from ui.main_window import MainWindow
from ui.styles import get_application_stylesheet


def main():
    app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORGANIZATION)

    # Apply global MediStock theme
    app.setStyleSheet(get_application_stylesheet())

    window = MainWindow()
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
