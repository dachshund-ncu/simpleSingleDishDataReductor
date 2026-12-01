import pytest


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_packaged_appearance(tmp_path, monkeypatch, theme):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6 import sip
    from PyQt6.QtCore import QSize, Qt
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox

    from simpleSingleDishDataReductor.UI.appearance import stylesheet
    from simpleSingleDishDataReductor.UI.icons import load_icon
    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.plot_style import plot_color
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences

    app = QApplication.instance() or QApplication([])
    pref_path = tmp_path / "preferences.ini"
    assert BbcPreferences(pref_path).save_theme(theme)
    window = mainWindowWidget(preferences=BbcPreferences(pref_path), calibrate=False)
    try:
        assert window.theme == theme
        assert window.startup_view.isVisible()
        assert stylesheet(theme) == app.styleSheet()
        assert window.menuBar().cornerWidget().findChild(QLabel, "universityLogo").pixmap().width() > 0
        branding = window.menuBar().cornerWidget().findChild(QLabel, "universityBrandingText")
        assert "Institute of Astronomy" in branding.text()
        action = next(a for a in window.theme_actions.actions() if a.isChecked())
        assert action.text().lower() == theme
        icon = load_icon("check-solid", theme)
        pixmap = icon.pixmap(QSize(20, 20), 2)
        assert not pixmap.isNull()
        assert pixmap.devicePixelRatio() == 2
        svg = pixmap.toImage()
        pixels = {svg.pixelColor(x, y).name()
                  for x in range(svg.width()) for y in range(svg.height())
                  if svg.pixelColor(x, y).alpha() == 255}
        assert ("#ffffff" if theme == "dark" else "#382832") in pixels

        figure = window.finishW.fig
        assert figure.backgroundBrush().style() == Qt.BrushStyle.NoBrush
        assert window.scanStacker.addToStack.iconSize() == QSize(20, 20)
        assert window.scanStacker.scanTbar.iconSize() == QSize(26, 26)
        assert figure.plotRHC.opts["pen"].color() == QColor(plot_color(theme, "accepted"))
        assert figure.p.legend.labelTextColor() == QColor(plot_color(theme, "text"))

        message = QMessageBox(window)
        for dialog in (window.calCoeffChanger, window.orderChanger, window.about_view, message):
            dialog.show()
            app.processEvents()
            assert dialog.isVisible()
            assert dialog.palette().color(QPalette.ColorRole.WindowText) == app.palette().color(
                QPalette.ColorRole.WindowText
            )
            dialog.hide()

        window.calCoeffChanger.setText(2.5)
        window.calCoeffChanger.show()
        replacement = "dark" if theme == "light" else "light"
        action = next(a for a in window.theme_actions.actions() if a.text().lower() == replacement)
        action.trigger()
        app.processEvents()
        assert figure.backgroundBrush().style() == Qt.BrushStyle.NoBrush
        assert window.calCoeffChanger.isVisible()
        assert window.calCoeffChanger.getValue() == 2.5
        assert window.calCoeffChanger.palette().color(QPalette.ColorRole.WindowText) == QColor(
            "#f4eff1" if replacement == "dark" else "#21191d"
        )
        assert window.scanStacker.addToStack.icon().cacheKey() == load_icon(
            "check-solid", replacement
        ).cacheKey()
        for scan_action, icon_name in ((window.scanStacker.prevScan, "arrow-left-solid"),
                                       (window.scanStacker.nextScan, "arrow-right-solid")):
            assert scan_action.icon().cacheKey() == load_icon(icon_name, replacement).cacheKey()
    finally:
        window.calCoeffChanger.close()
        window.close()
        app.processEvents()
        sip.delete(window)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_idle_reduction_buttons_leave_background_and_border_transparent(theme):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget

    from simpleSingleDishDataReductor.UI.appearance import ACCENTS, apply_theme

    app = QApplication.instance() or QApplication([])
    apply_theme(theme)
    panel = QWidget()
    panel.setObjectName("borderProbe")
    panel.setProperty("reductionSidebar", True)
    panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    panel.setStyleSheet("QWidget#borderProbe { background-color: #017357; }")
    panel.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    layout = QVBoxLayout(panel)
    primary = QPushButton("Finish")
    primary.setProperty("role", "primary")
    normal = QPushButton("Inspect")
    tool = QToolButton()
    tool.setText("Next")
    field = QLineEdit()
    for control in (primary, normal, tool, field):
        layout.addWidget(control)
    panel.resize(200, 190)
    panel.show()
    try:
        panel.activateWindow()
        panel.setFocus()
        QTest.mouseMove(panel, QPoint(1, 1))
        app.processEvents()
        background = QColor("#017357")

        def color_at(control, inset=0):
            image = panel.grab().toImage()
            position = control.pos()
            return image.pixelColor(position.x() + inset, position.y() + control.height() // 2)

        for button in (primary, normal, tool):
            assert color_at(button) == background
            assert color_at(button, 4) == background
        assert color_at(field) != background
        assert app.palette().color(QPalette.ColorRole.Highlight) == QColor(ACCENTS[theme]["accent"])
        size = primary.size()
        primary.setFocus()
        app.processEvents()
        assert color_at(primary) == QColor(ACCENTS[theme]["focus"])
        assert primary.size() == size
    finally:
        panel.close()


@pytest.mark.parametrize("maximized", [False, True])
def test_main_window_restores_geometry_from_preferences(tmp_path, maximized):
    from PyQt6 import sip
    from PyQt6.QtCore import QRect
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "preferences.ini"
    window = mainWindowWidget(preferences=BbcPreferences(path), calibrate=False)
    try:
        # A value of the wrong type from an older or manually edited INI is ignored.
        window.preferences.settings.setValue("Appearance/windowGeometry", "invalid")
        assert window.preferences.load_window_geometry().isEmpty()
        window.setGeometry(QRect(55, 66, 640, 450))
        app.processEvents()
        normal = window.geometry()
        if maximized:
            window.showMaximized()
            app.processEvents()
        assert window.close()
    finally:
        sip.delete(window)

    preferences = BbcPreferences(path)
    assert not preferences.load_window_geometry().isEmpty()
    reopened = mainWindowWidget(preferences=preferences, calibrate=False)
    try:
        app.processEvents()
        assert reopened.isMaximized() == maximized
        if maximized:
            reopened.showNormal()
            app.processEvents()
        assert reopened.geometry() == normal
    finally:
        reopened.close()
        sip.delete(reopened)
