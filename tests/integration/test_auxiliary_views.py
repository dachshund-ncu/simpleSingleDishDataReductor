from importlib.metadata import version
from importlib.resources import files
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(("theme", "replacement"), [("dark", "light"), ("light", "dark")])
def test_auxiliary_views(tmp_path, monkeypatch, theme, replacement):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6 import sip
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeySequence, QPalette
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QAbstractItemView, QApplication, QDialogButtonBox, QFormLayout, QLabel, QWidget

    from simpleSingleDishDataReductor import artwork
    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences

    app = QApplication.instance() or QApplication([])
    preferences = BbcPreferences(tmp_path / "preferences.ini")
    assert preferences.save_theme(theme)
    window = mainWindowWidget(preferences=preferences, calibrate=False)
    try:
        source = "Long observation identifier " * 14 + "end"
        first = SimpleNamespace(
            sourcename=source, mjd=60001, isotime="2023-02-26T12:34:56.123",
            rah=1, ram=2, ras=3, decd=-4, decm=5, decs=6,
            EL=34.567, AZ=150.123, rest=[1420.405751768, 6668.5192],
        )
        earlier = SimpleNamespace(mjd=60000, isotime="2023-02-25T01:02:03.456", EL=28.251, AZ=301.456)
        window.advanced_properties_view.set_scans([first, earlier])
        window.advanced_properties_view.show()
        for action in (window.about_menu_a, window.reduction_help_action):
            action.trigger()
        app.processEvents()
        properties, about, help_dialog = window.advanced_properties_view, window.about_view, window.help_view
        dialogs = (properties, about, help_dialog)
        assert all(dialog.isVisible() for dialog in dialogs)

        table = properties.table
        assert [table.horizontalHeaderItem(i).text() for i in range(2)] == ["Property", "Value"]
        rows = [row for row in range(table.rowCount()) if table.item(row, 1)]
        assert {table.item(row, 0).text(): table.item(row, 1).text() for row in rows} == {
            "Source": source,
            "UTC start": earlier.isotime,
            "UTC end": first.isotime,
            "Number of scans": "2",
            "Right ascension (RA)": "01h02m03s",
            "Declination (Dec)": "-4d05m06s",
            "Elevation angle": "28.25 : 34.57 deg",
            "Azimuth angle": "150.12 : 301.46 deg",
            "BBC 1": "1420.405751768 MHz",
            "BBC 2": "6668.5192 MHz",
        }
        assert table.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
        for row in rows:
            for column in range(2):
                assert not table.item(row, column).flags() & Qt.ItemFlag.ItemIsEditable
        assert table.item(rows[-1], 1).textAlignment() & Qt.AlignmentFlag.AlignRight
        source_height = table.rowHeight(rows[0])
        assert source_height > table.rowHeight(rows[-1])
        properties.resize(400, 350)
        app.processEvents()
        assert table.rowHeight(rows[0]) > source_height
        assert table.verticalScrollBar().maximum() > 0
        properties.activateWindow()
        table.setFocus()
        table.setCurrentCell(rows[0], 1)
        app.processEvents()
        key = QKeySequence(QKeySequence.StandardKey.Copy)[0]
        QTest.keyClick(table, key.key(), key.keyboardModifiers())
        assert app.clipboard().text() == source

        assert about.findChild(QLabel, "aboutVersion").text() == (
            f"Version {version('simpleSingleDishDataReductor')}"
        )
        assert not about.findChild(QLabel, "universityLogo").pixmap().isNull()
        links = [label for label in about.findChildren(QLabel) if label.openExternalLinks()]
        assert len(links) == 5
        [artist] = [link for link in links if artwork.PORTFOLIO in link.text()]
        assert artwork.ARTIST in artist.text() and artwork.CREDIT in artist.text()
        texts = [label.text() for label in about.findChildren(QLabel)]
        assert artwork.COPYRIGHT in texts and artwork.EXCLUSION in texts
        assert any("/blob/HEAD/LICENSE" in link.text() and "MIT License" in link.text() for link in links)
        assert any("/blob/HEAD/THIRD_PARTY_NOTICES.md" in link.text() for link in links)

        guide = files("simpleSingleDishDataReductor.UI").joinpath("help", "reduction.html")
        assert "Applicable view" in guide.read_text(encoding="utf-8")
        assert window.reduction_help_action.text() == "Keyboard shortcuts…"
        assert help_dialog.windowTitle() == "Keyboard shortcuts"
        form = help_dialog.findChild(QWidget, "shortcutReference").layout()
        sections = {}
        for row in range(form.rowCount()):
            heading = form.itemAt(row, QFormLayout.ItemRole.SpanningRole)
            if heading:
                label = heading.widget()
                assert label.font().bold()
                rows = sections[label.text()] = {}
                continue
            key = form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text()
            action = form.itemAt(row, QFormLayout.ItemRole.FieldRole).widget().text()
            rows[key] = action

        assert sections == {
            "Main window": {
                window.load_file_menu_a.shortcut().toString(): "Add observation archives",
                window.workspace_action.shortcut().toString(): "Back to workspace from reduction or review",
            },
            "Workspace table": {"Return": "Start, resume or review the selected archive"},
            "Scan selection": {
                "Left": "Previous scan",
                "Right": "Next scan",
                "K": "Add scan to stack",
                "D": "Discard scan",
                "I": "Enter automatic selection mode",
                "A": "Run automatic selection after setting a threshold",
            },
            "Scan selection and polarization summary": {
                "F": "Enter baseline fitting mode",
                "R": "Enter channel removal mode",
                "1–9": "Fit with polynomial order 1–9",
                "T": "Fit with polynomial order 10",
            },
            "Polarization summary": {
                "I": "Enter zoom mode",
                "B": "Reset the spectrum plot range",
                "N": "Confirm the polarization summary",
            },
            "Completed spectra and revision views": {"P": "Back to workspace"},
            "Observation properties": {properties.copy_shortcut.key().toString(): "Copy selected cells"},
        }
        original_palette = about.palette().color(QPalette.ColorRole.WindowText)
        next(action for action in window.theme_actions.actions()
             if action.text().lower() == replacement).trigger()
        app.processEvents()
        assert window.theme == replacement
        assert app.palette().color(QPalette.ColorRole.WindowText) != original_palette
        for dialog in dialogs:
            assert dialog.isVisible()
            assert dialog.palette().color(QPalette.ColorRole.WindowText) == app.palette().color(
                QPalette.ColorRole.WindowText
            )
        link_color = app.palette().color(QPalette.ColorRole.Link).name()
        assert all(link_color in label.text() for label in links)
        assert table.currentItem().text() == source
        buttons = help_dialog.findChild(QDialogButtonBox)
        buttons.button(QDialogButtonBox.StandardButton.Close).click()
        assert not help_dialog.isVisible()
        window.reduction_help_action.trigger()
        QTest.keyClick(help_dialog, Qt.Key.Key_Escape)
        assert not help_dialog.isVisible()
    finally:
        window.close()
        app.processEvents()
        sip.delete(window)


def test_y2038_observation_bounds_are_chronological(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from simpleSingleDishDataReductor.UI.extended_inormation_widget import ObservationPropertiesDialog

    app = QApplication.instance() or QApplication([])
    properties = ObservationPropertiesDialog()
    try:
        scans = [SimpleNamespace(
            mjd=40587 + (2147483640 + sec + .123456) / 86400,
            isotime=f"2038-01-19T03:14:{sec:02}.123456", sourcename="RT4",
            rah=1, ram=2, ras=3, decd=4, decm=5, decs=6, rest=[6668.518], AZ=0., EL=30.,
        ) for sec in (9, 6, 8, 10, 7)]
        properties.set_scans(scans)
        properties.show()
        app.processEvents()
        table = properties.table
        values = {table.item(i, 0).text(): table.item(i, 1).text()
                  for i in range(table.rowCount()) if table.item(i, 1)}
        assert values["UTC start"] == "2038-01-19T03:14:06.123456"
        assert values["UTC end"] == "2038-01-19T03:14:10.123456"
    finally:
        properties.close()
