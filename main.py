
import sys

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication

from config.constants import APP_ICON_PATH, APP_NAME, APP_ORGANIZATION
from config.settings import load_settings
from database.schema import initialize_schema
from database.sqlite_manager import close_database_connection
from ui.main_window import MainWindow
from ui.styles import apply_application_theme


def main():
    app = QApplication(sys.argv)

    # Make backend tables available before any UI action uses a service.
    initialize_schema()
    app.aboutToQuit.connect(close_database_connection)

    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORGANIZATION)
    app.setWindowIcon(QIcon(str(APP_ICON_PATH)))

    # Apply global MediStock theme
    settings = load_settings()
    apply_application_theme(
        app,
        settings.get("theme", "dark"),
        settings.get("accent_color", "sage"),
        settings.get("ui_density", "comfortable"),
    )

    window = MainWindow()
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
