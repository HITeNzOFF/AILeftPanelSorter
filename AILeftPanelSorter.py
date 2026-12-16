from pathlib import Path
import mobase

try:
    from PyQt6.QtCore import QEventLoop, QProcess
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QMessageBox
except ImportError:
    from PyQt5.QtCore import QEventLoop, QProcess
    from PyQt5.QtGui import QIcon
    from PyQt5.QtWidgets import QMessageBox


class AILeftPanelSorter(mobase.IPluginTool):
    def __init__(self):
        super().__init__()
        self.parent_widget = None
        self.binary = Path(__file__).resolve().with_name("alps.exe")

    def init(self, organizer):
        self.organizer = organizer
        return True

    def setParentWidget(self, widget):
        self.parent_widget = widget

    def name(self):
        return "AI Left Panel Sorter"

    def author(self):
        return "HITeNzOFF"

    def description(self):
        return "Compare and edit resource overwrite priorities."

    def version(self):
        return mobase.VersionInfo(3, 0, 0, mobase.ReleaseType.FINAL)

    def isActive(self):
        return True

    def requirements(self):
        return []

    def settings(self):
        return []

    def displayName(self):
        return self.name()

    def tooltip(self):
        return self.description()

    def icon(self):
        return QIcon(str(self.binary.with_suffix(".png")))

    def display(self):
        profile = Path(self.organizer.profilePath()) / "modlist.txt"
        process = QProcess()
        loop = QEventLoop()
        process.finished.connect(loop.quit)
        process.start(str(self.binary), ["--mo2", "--profile", str(profile),
                                         "--mods", str(self.organizer.modsPath())])
        if not process.waitForStarted(5000):
            QMessageBox.critical(self.parent_widget, self.name(),
                                 "Cannot start alps.exe. Extract all files into plugins.")
            return
        window = self.parent_widget
        enabled = window is not None and window.isEnabled()
        if enabled:
            window.setEnabled(False)
        try:
            if process.state() != getattr(QProcess, "ProcessState", QProcess).NotRunning:
                (loop.exec if hasattr(loop, "exec") else loop.exec_)()
        finally:
            if enabled:
                window.setEnabled(True)
                window.activateWindow()
        if process.exitCode() == 10:
            self.organizer.refresh(False)
        elif process.exitCode() != 0:
            QMessageBox.warning(window, self.name(), "Sorter closed unexpectedly. Check the profile and refresh MO2.")


def createPlugin():
    return AILeftPanelSorter()
