import pytest


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_packaged_appearance(tmp_path, monkeypatch, theme):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6 import sip
    from PyQt6.QtCore import QSize, Qt
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox

    from simpleSingleDishDataReductor.UI.appearance import COLORS, stylesheet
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
        assert COLORS[theme]["icon"] in pixels
        disabled = icon.pixmap(QSize(20, 20), 1.25, icon.Mode.Disabled).toImage()
        assert disabled.width() == 25
        assert QColor(COLORS[theme]["disabled"]) in (
            disabled.pixelColor(x, y) for x in range(disabled.width()) for y in range(disabled.height())
        )

        figure = window.finishW.fig
        assert figure.backgroundBrush().style() == Qt.BrushStyle.NoBrush
        assert window.scanStacker.addToStack.iconSize() == QSize(20, 20)
        assert window.scanStacker.scanTbar.iconSize() == QSize(26, 26)
        assert figure.plotRHC.opts["pen"].color() == QColor(plot_color(theme, "accepted"))
        assert figure.p.legend.labelTextColor() == QColor(plot_color(theme, "axis"))
        for side in ("top", "right"):
            axis = figure.p.getAxis(side)
            assert axis.isVisible()
            assert not axis.style["showValues"]
            assert axis.pen().color() == QColor(plot_color(theme, "axis"))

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
            COLORS[replacement]["text"]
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

    from simpleSingleDishDataReductor.UI.appearance import ACCENTS, COLORS, apply_theme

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
            pixmap = panel.grab()
            ratio = pixmap.devicePixelRatio()
            position = control.pos()
            return pixmap.toImage().pixelColor(
                round((position.x() + inset) * ratio),
                round((position.y() + control.height() // 2) * ratio),
            )

        for button in (primary, normal, tool):
            assert color_at(button) == background
            assert color_at(button, 4) == background
        assert color_at(field) != background
        assert app.palette().color(QPalette.ColorRole.Highlight) == QColor(COLORS[theme]["selection"])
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
        available = window.screen().availableGeometry()
        window.setGeometry(QRect(16, 40, min(640, available.width() - 40),
                                 min(450, available.height() - 60)))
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


def test_workspace_selection_stays_continuous_across_cells_and_themes(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6 import sip
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.UI.appearance import row_selection_color
    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences

    app = QApplication.instance() or QApplication([])
    archives = [tmp_path / name for name in ("one.tar.bz2", "two.tar.bz2")]
    for archive in archives:
        archive.touch()
    window = mainWindowWidget(
        target_filenames=archives,
        preferences=BbcPreferences(tmp_path / "preferences.ini"), calibrate=False,
    )
    table = window.startup_view.table
    try:
        for theme in ("light", "dark"):
            next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
            table.setCurrentCell(0, 0)
            table.setFocus()
            app.processEvents()
            assert table.frameWidth() == 0
            archive = table.visualItemRect(table.item(1, 0))
            source = table.visualItemRect(table.item(1, 3))
            probes = [(archive.right() - 3, archive.center().y()),
                      (source.left() - 1, source.center().y()), (source.left(), source.center().y())]
            corner = (archive.left() + 2, archive.top() + 1)

            def sample(points):
                pixmap = table.grab()
                image, ratio = pixmap.toImage(), pixmap.devicePixelRatio()
                pixels = []
                for x, y in points:
                    point = table.viewport().pos() + QPoint(x, y)
                    pixels.append(image.pixelColor(round(point.x() * ratio), round(point.y() * ratio)))
                return pixels

            base = sample(probes)[0]
            base_corner = sample([corner])
            QTest.keyClick(table, Qt.Key.Key_Down)
            app.processEvents()
            assert table.hasFocus() and table.currentRow() == 1
            for focused in (True, False):
                alpha = row_selection_color(theme, focused=focused)
                edge = (archive.center().x(), archive.top() + 2)
                for pixel in sample([*probes, edge]):
                    for actual, source_color, underneath in zip(
                        pixel.getRgb()[:3], alpha.getRgb()[:3], base.getRgb()[:3]
                    ):
                        expected = source_color * alpha.alphaF() + underneath * (1 - alpha.alphaF())
                        assert abs(actual - expected) <= 1
                assert sample([corner]) == base_corner
                table.clearFocus()
                app.processEvents()
    finally:
        window.close()
        sip.delete(window)
