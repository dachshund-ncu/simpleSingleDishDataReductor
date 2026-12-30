import json

import pytest
from PyQt6 import QtCore, QtNetwork

from simpleSingleDishDataReductor.UI import application_updates as updates


def release(tag, *, draft=False, prerelease=False):
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease}


class Reply(QtNetwork.QNetworkReply):
    def __init__(self, parent):
        super().__init__(parent)
        self.payload = b""
        self.open(QtCore.QIODevice.OpenModeFlag.ReadOnly | QtCore.QIODevice.OpenModeFlag.Unbuffered)

    def readData(self, maximum):
        chunk, self.payload = self.payload[:maximum], self.payload[maximum:]
        return chunk

    def bytesAvailable(self):
        return len(self.payload) + super().bytesAvailable()

    def complete(self, rows=(), *, status=200, headers=None, offline=False):
        if status is not None:
            self.setAttribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute, status)
        for key, value in (headers or {}).items():
            self.setRawHeader(key, value)
        if offline:
            self.setError(self.NetworkError.HostNotFoundError, "Offline")
        self.payload = json.dumps(rows).encode()
        self.readyRead.emit()
        self.setFinished(True)
        self.finished.emit()

    def abort(self):
        self.complete(status=None, offline=True)


class Network(QtCore.QObject):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.reply = None

    def get(self, request):
        self.calls.append(request.url().toString())
        self.reply = Reply(self)
        return self.reply


@pytest.fixture
def checkers(monkeypatch):
    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    monkeypatch.setattr(updates, "application_release", lambda: "1.9")
    clock = [1_800_000_000]
    instances = []

    def create():
        network = Network()
        checker = updates.ApplicationUpdateChecker(app, network=network, clock=lambda: clock[0])
        available, feedback = [], []
        checker.release_changed.connect(available.append)
        checker.manual_feedback.connect(feedback.append)
        instances.append(checker)
        return checker, network, available, feedback

    yield create, clock
    for checker in instances:
        checker.stop()


def test_stable_release_selection_and_numeric_versions():
    selected = updates.newest_stable([release("v1.9"), release("v1.10"), release("v1.8"),
                                      release("v5.0", draft=True), release("v4.0", prerelease=True),
                                      release("v3.0rc1"), release("v2.0.dev1"), release("nightly")])
    assert selected.tag == "v1.10"
    assert selected.version > updates.stable_tag("1.9").version
    assert updates.stable_tag("1.3").version == updates.stable_tag("1.3.0").version
    assert updates.newest_stable([release("v1.0", draft=True)]) is None


def test_daily_check_cached_notice_manual_override_and_pagination(checkers):
    create, clock = checkers
    first, network, available, feedback = create()
    first.check()
    assert network.calls == [
        "https://api.github.com/repos/dachshund-ncu/simpleSingleDishDataReductor/releases?per_page=30&page=1"
    ]
    assert available == [None] and not feedback
    network.reply.complete([release("v1.9")], headers={b"Link": b'<https://example.test/>; rel="next"'})
    assert network.calls[1] == network.calls[0].removesuffix("1") + "2"
    assert first._settings.value("lastSuccessfulCheckUtc") is None
    network.reply.complete([release("v1.10")])
    assert available[-1].tag == "v1.10" and not feedback
    assert first._settings.value("lastSuccessfulCheckUtc", type=int) == clock[0]
    first.stop()

    reopened, network, available, feedback = create()
    clock[0] += updates.CHECK_INTERVAL - 1
    reopened.check()
    assert not network.calls
    assert available[-1].tag == "v1.10"
    assert reopened._timer.interval() == 1000
    clock[0] += 1
    reopened.check()
    assert len(network.calls) == 1
    network.reply.complete([release("1.9.0")])
    assert available[-1] is None
    reopened.check(manual=True)
    assert len(network.calls) == 2
    network.reply.complete([])
    assert feedback == ["No application updates are available."]


@pytest.mark.parametrize(("response", "message"), [
    (dict(status=None, offline=True), "Check your connection"),
    (dict(status=429), "GitHub has limited"),
    (dict(status=403, headers={b"X-RateLimit-Remaining": b"0"}), "GitHub has limited"),
    (dict(rows={"message": "unexpected"}), "unreadable application release list"),
])
def test_failure_reserves_daily_attempt_and_keeps_last_success(checkers, response, message):
    create, clock = checkers
    first, network, available, feedback = create()
    first.check()
    network.reply.complete([release("v1.10")])
    previous_success = clock[0]
    clock[0] += updates.CHECK_INTERVAL
    first.check()
    network.reply.complete(**response)
    assert not feedback and available[-1].tag == "v1.10"
    assert first._settings.value("lastSuccessfulCheckUtc", type=int) == previous_success
    first.stop()

    reopened, network, available, feedback = create()
    reopened.check()
    assert network.calls == [] and available[-1].tag == "v1.10"
    reopened.check(manual=True)
    network.reply.complete(**response)
    assert len(network.calls) == 1 and message in feedback[-1]
    assert reopened._settings.value("lastSuccessfulCheckUtc", type=int) == previous_success


def test_throttled_parallel_startup_and_closing_releases_lock(checkers):
    create, _ = checkers
    first, network, _, feedback = create()
    second, other_network, _, _ = create()
    first.check()
    second.check()
    assert len(network.calls) == 1 and not other_network.calls
    first.check(manual=True)
    first.stop()
    assert not feedback
    second.check(manual=True)
    assert len(other_network.calls) == 1


def test_manual_success_offers_actionable_notice(checkers):
    create, _ = checkers
    checker, network, available, feedback = create()
    notices = []
    checker.manual_release.connect(lambda: notices.append(available[-1].tag))
    checker.check(manual=True)
    network.reply.complete([release("v1.44.1")])
    assert notices == ["v1.44.1"] and not feedback


@pytest.mark.skipif(not updates.sys.platform.startswith("linux"), reason="Linux bundle integration")
@pytest.mark.parametrize("exit_code", [0, 3, None])
def test_frozen_release_launcher(checkers, tmp_path, monkeypatch, exit_code):
    import os

    parent = checkers[0]()[0]
    monkeypatch.setattr(updates.sys, "frozen", True, raising=False)
    monkeypatch.setattr(updates.sys, "_MEIPASS", "/bundle", raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundle:/system")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/system")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/bundle/qt")
    monkeypatch.setenv("PATH", str(tmp_path))
    result = tmp_path / "opened"
    monkeypatch.setenv("OPENED", str(result))
    if exit_code is not None:
        tool = tmp_path / "xdg-open"
        tool.write_text('#!/bin/sh\necho "$1 $LD_LIBRARY_PATH ${QT_PLUGIN_PATH:-clean}" > "$OPENED"\n'
                        + f"exit {exit_code}\n")
        tool.chmod(0o755)
    url = parent.release_url(updates.stable_tag("v1.44.1"))
    errors = []
    updates.open_release_url(parent, url, errors.append)
    process = parent.findChild(QtCore.QProcess)
    process.waitForFinished(3000)
    QtCore.QCoreApplication.processEvents()
    if exit_code is not None:
        assert result.read_text().strip() == f"{url} /system clean"
    assert errors == ([] if exit_code == 0 else [url])
    assert os.environ["LD_LIBRARY_PATH"] == "/bundle:/system"
