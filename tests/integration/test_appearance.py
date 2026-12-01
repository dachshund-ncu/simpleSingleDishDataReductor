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
    finally:
        window.calCoeffChanger.close()
        window.close()
        app.processEvents()
        sip.delete(window)
