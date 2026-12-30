"""Asynchronous checks for stable SSDDR releases on GitHub."""

from dataclasses import dataclass
import json
import sys
from time import time
from urllib.parse import quote, urlsplit

from packaging.version import InvalidVersion, Version
from PyQt6 import QtCore, QtGui, QtNetwork

from ..application import application_release, repository_url
from ..directories import app_directories

CHECK_INTERVAL = 24 * 60 * 60
MAX_PAGE_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class Release:
    tag: str
    version: Version


def stable_tag(tag):
    if not isinstance(tag, str):
        return None
    try:
        version = Version(tag)
    except ValueError:
        return None
    return None if version.is_prerelease else Release(tag, version)


def newest_stable(rows):
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Invalid GitHub release list")
    releases = (stable_tag(row.get("tag_name")) for row in rows
                if row.get("draft") is False and row.get("prerelease") is False)
    return max((release for release in releases if release is not None),
               key=lambda release: release.version, default=None)


def _delay(now, last_attempt):
    elapsed = now - last_attempt
    return CHECK_INTERVAL - elapsed if 0 <= elapsed < CHECK_INTERVAL else 0


def _desktop_environment():
    """Give the external launcher the system libraries, without changing SSDDR."""
    env = QtCore.QProcessEnvironment.systemEnvironment()
    if env.contains("LD_LIBRARY_PATH_ORIG"):
        env.insert("LD_LIBRARY_PATH", env.value("LD_LIBRARY_PATH_ORIG"))
    else:
        env.remove("LD_LIBRARY_PATH")
    for name in ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        if getattr(sys, "_MEIPASS", None) and sys._MEIPASS in env.value(name):
            env.remove(name)
    return env


def open_release_url(parent, url, failed):
    """Report refusal to launch, including a nonzero exit from xdg-open."""
    if not (sys.platform.startswith("linux") and getattr(sys, "frozen", False)):
        if not QtGui.QDesktopServices.openUrl(QtCore.QUrl(url)):
            failed(url)
        return
    launcher = QtCore.QProcess(parent)
    launcher.setProcessEnvironment(_desktop_environment())
    launcher.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.ForwardedChannels)

    def done(code, status):
        launcher.deleteLater()
        if code != 0 or status != QtCore.QProcess.ExitStatus.NormalExit:
            failed(url)

    def error(kind):
        if kind == QtCore.QProcess.ProcessError.FailedToStart:
            launcher.deleteLater()
            failed(url)

    launcher.errorOccurred.connect(error)
    launcher.finished.connect(done)
    launcher.start("xdg-open", [url])


class ApplicationUpdateChecker(QtCore.QObject):
    release_changed = QtCore.pyqtSignal(object)
    manual_feedback = QtCore.pyqtSignal(str)
    manual_release = QtCore.pyqtSignal()

    def __init__(self, parent, *, network=None, clock=time):
        super().__init__(parent)
        self.installed = application_release()
        self._repository = repository_url()
        self._network = network if network is not None else QtNetwork.QNetworkAccessManager(self)
        self._clock = clock
        path = app_directories().user_config_path / "application-updates.ini"
        self._settings = QtCore.QSettings(str(path), QtCore.QSettings.Format.IniFormat)
        self._lock = QtCore.QLockFile(str(path) + ".check-lock")
        self._timer = QtCore.QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.check)
        self._deadline = QtCore.QTimer(self, singleShot=True)
        self._deadline.timeout.connect(lambda: self._abort("The application update check timed out."))
        self._reply = None

    def release_url(self, release):
        return f"{self._repository}/releases/tag/{quote(release.tag, safe='')}"

    def _available(self, release):
        try:
            installed = Version(self.installed)
        except InvalidVersion:
            return None
        return release if release and release.version > installed else None

    def _schedule(self, seconds):
        self._timer.start(max(1, seconds) * 1000)

    def check(self, *, manual=False):
        if self._reply is not None:
            self._manual |= manual
            return
        repository = urlsplit(self._repository)
        if not (repository.scheme == "https" and repository.netloc == "github.com"
                and len(repository.path.strip("/").split("/")) == 2):
            if manual:
                self.manual_feedback.emit("The official SSDDR release repository is unavailable.")
            return
        self._settings.sync()
        self.release_changed.emit(self._available(stable_tag(self._settings.value("latestStableTag"))))
        now = int(self._clock())
        delay = self._automatic_delay(now)
        if delay and not manual:
            self._schedule(delay)
            return
        directory = QtCore.QFileInfo(self._settings.fileName()).absolutePath()
        if not (QtCore.QDir().mkpath(directory) and self._lock.tryLock(0)):
            if self._lock.error() == QtCore.QLockFile.LockError.LockFailedError:
                if manual:
                    self.manual_feedback.emit("Another SSDDR window is checking for application updates.")
                self._schedule(60)
                return
            if not manual:
                self._schedule(CHECK_INTERVAL)
                return
        self._settings.sync()
        delay = self._automatic_delay(now)
        if delay and not manual:
            self._lock.unlock()
            self._schedule(delay)
            return
        self._settings.setValue("lastAttemptUtc", now)
        self._settings.sync()
        if self._settings.status() != QtCore.QSettings.Status.NoError and not manual:
            self._lock.unlock()
            self._schedule(CHECK_INTERVAL)
            return
        self._timer.stop()
        self._manual = manual
        self._transfer_error = ""
        self._best = None
        self._endpoint = f"https://api.github.com/repos{repository.path}/releases"
        self._page = 1
        self._deadline.start(10_000)
        self._request_page()

    def _automatic_delay(self, now):
        try:
            last_attempt = int(self._settings.value("lastAttemptUtc", 0))
        except (TypeError, ValueError, OverflowError):
            return 0
        return _delay(now, last_attempt)

    def _request_page(self):
        url = QtCore.QUrl(f"{self._endpoint}?per_page=30&page={self._page}")
        request = QtNetwork.QNetworkRequest(url)
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", f"SSDDR/{self.installed}".encode("ascii"))
        self._body = bytearray()
        self._reply = self._network.get(request)
        self._reply.readyRead.connect(self._read_page)
        self._reply.finished.connect(self._receive_page)

    def _read_page(self):
        if self._reply is None:
            return
        self._body.extend(bytes(self._reply.readAll()))
        if len(self._body) > MAX_PAGE_BYTES:
            self._abort("The application release list exceeded its size limit.")

    def _abort(self, message):
        self._transfer_error = message
        if self._reply is not None:
            self._reply.abort()

    def _receive_page(self):
        reply, self._reply = self._reply, None
        if reply is None:
            return
        reply.deleteLater()
        status = reply.attribute(QtNetwork.QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        error = self._transfer_error
        if error:
            self._finish(error)
        elif status == 429 or (status == 403 and (
                reply.rawHeader(b"X-RateLimit-Remaining") == b"0" or reply.hasRawHeader(b"Retry-After"))):
            self._finish("GitHub has limited application update checks. Try again later.")
        elif status != 200 or reply.error() != QtNetwork.QNetworkReply.NetworkError.NoError:
            self._finish("Could not check for application updates. Check your connection and try again.")
        else:
            self._body.extend(bytes(reply.readAll()))
            try:
                if len(self._body) > MAX_PAGE_BYTES:
                    raise ValueError("Release list too large")
                release = newest_stable(json.loads(self._body))
            except (ValueError, RecursionError):
                self._finish("GitHub returned an unreadable application release list.")
                return
            if release is not None and (self._best is None or release.version > self._best.version):
                self._best = release
            if b'rel="next"' in reply.rawHeader(b"Link"):
                self._page += 1
                self._request_page()
            else:
                self._finish("")

    def _finish(self, error):
        self._deadline.stop()
        message = error
        available = None
        if not error:
            self._settings.setValue("lastSuccessfulCheckUtc", int(self._clock()))
            self._settings.setValue("latestStableTag", self._best.tag if self._best else "")
            self._settings.sync()
            available = self._available(self._best)
            self.release_changed.emit(available)
            message = (f"SSDDR {available.version} is available. Installed version {self.installed}."
                       if available else "No application updates are available.")
        self._lock.unlock()
        self._schedule(self._automatic_delay(int(self._clock())) or CHECK_INTERVAL)
        if self._manual:
            if not error and available is not None:
                self.manual_release.emit()
            else:
                self.manual_feedback.emit(message)

    def stop(self):
        self._timer.stop()
        self._deadline.stop()
        if self._reply is not None:
            reply, self._reply = self._reply, None
            reply.abort()
            reply.deleteLater()
        self._lock.unlock()
