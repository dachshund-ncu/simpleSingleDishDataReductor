"""Compact access to application and segmentation model updates."""

from PyQt6 import QtCore, QtWidgets

from .icons import bind_icon


class UpdateMenu(QtWidgets.QToolButton):
    def __init__(self, parent, *, open_release, open_models):
        super().__init__(parent)
        self.setText("Updates")
        self.setAutoRaise(True)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        bind_icon(self, "bolt-solid")
        menu = QtWidgets.QMenu(self)
        menu.setToolTipsVisible(True)
        self.setMenu(menu)
        self.application = menu.addAction("", open_release)
        self.models = menu.addAction("", open_models)
        self.clicked.connect(self._open_notice)
        bind_icon(self.application, "satellite-dish-solid")
        bind_icon(self.models, "robot-solid")
        for action in (self.application, self.models):
            action.setIconVisibleInMenu(True)
            action.setVisible(False)
        # Reserve a single slot so showing notices leaves the status bar and
        # window size hints intact, including when both notices are present.
        policy = self.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.setSizePolicy(policy)
        self.hide()

    def _open_notice(self):
        # The arrow always opens the menu. The main button follows the visible notice.
        if self.application.isVisible():
            self.application.trigger()
        elif self.models.isVisible():
            self.models.trigger()

    def set_release(self, action, label, installed, available, instructions):
        if available is not None:
            action.setText(f"{label} update · {installed} → {available}")
            action.setToolTip(f"Installed version {installed}. Available version {available}. {instructions}")
        action.setVisible(available is not None)
        summaries = [notice.text() for notice in self.menu().actions() if notice.isVisible()]
        self.setToolTip("\n".join(summaries))
        self.setVisible(bool(summaries))
