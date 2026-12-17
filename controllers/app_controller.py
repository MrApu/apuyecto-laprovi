import sys
from PySide6.QtWidgets import QApplication
from database.connection import DatabaseManager

class AppController:
    def __init__(self, db_path: str = None):
        self.db = DatabaseManager.get_instance(db_path)
        self.app = None
        self.window = None

    def run(self):
        from views.main_window import MainWindow
        from views.components.scroll_helper import GlobalScrollHelper
        from views.components.smart_input_helper import SmartInputHelper
        from views.components.dialog_helper import DialogSizeHelper
        from views.styles.theme import QSS_STYLE
        self.app = QApplication(sys.argv)
        self.app.setApplicationName("ControlPolicial")
        self.app.setOrganizationName("PNP")
        self.app.setStyleSheet(QSS_STYLE)
        GlobalScrollHelper.install(self.app)
        SmartInputHelper.install(self.app)
        DialogSizeHelper.install(self.app)

        self.window = MainWindow()
        self.window.showFullScreen()

        return self.app.exec()
