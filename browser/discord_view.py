from __future__ import annotations

import re

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog

from browser.discord_page import DiscordPage, trusted_origin
from config import DATA


class DiscordView(QWebEngineView):
    def __init__(self, config, notify, parent=None):
        super().__init__(parent)
        self.config, self.notify = config, notify
        self.notifications = []
        self.profile = QWebEngineProfile('DENYED', self)
        path = DATA / 'web_profile'
        path.mkdir(parents=True, exist_ok=True)
        self.profile.setPersistentStoragePath(str(path / 'storage'))
        self.profile.setCachePath(str(path / 'cache'))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.profile.setHttpUserAgent(re.sub(r'\s*QtWebEngine/[\w.]+', '', self.profile.httpUserAgent()))
        self.setPage(DiscordPage(self.profile, self))
        settings = self.settings()
        for name, value in {'JavascriptEnabled': True, 'LocalStorageEnabled': True, 'ScreenCaptureEnabled': True, 'PlaybackRequiresUserGesture': False, 'FullScreenSupportEnabled': True, 'JavascriptCanAccessClipboard': True, 'JavascriptCanPaste': True}.items():
            if hasattr(QWebEngineSettings.WebAttribute, name):
                settings.setAttribute(getattr(QWebEngineSettings.WebAttribute, name), value)
        self.profile.setNotificationPresenter(self._notification)
        self.profile.downloadRequested.connect(self._download)
        self.load(QUrl(f'https://{config.discord_host}/app'))

    def _notification(self, notification):
        if self.config.enable_notifications and trusted_origin(notification.origin()):
            self.notifications.append(notification)
            notification.closed.connect(lambda: self._forget(notification))
            notification.show()
            self.notify(notification.title(), notification.message())
            if len(self.notifications) > 30:
                self.notifications[0].close()
        else:
            notification.close()

    def _forget(self, notification):
        if notification in self.notifications:
            self.notifications.remove(notification)

    def _download(self, request):
        filename, _ = QFileDialog.getSaveFileName(self, 'Enregistrer la pièce jointe', str(DATA / request.suggestedFileName()))
        if filename:
            from pathlib import Path
            path = Path(filename)
            request.setDownloadDirectory(str(path.parent))
            request.setDownloadFileName(path.name)
            request.accept()
        else:
            request.cancel()

    def shutdown(self):
        self.page().close_popups()
        self.stop()
        for notification in list(self.notifications):
            notification.close()
        # Explicit page-before-profile destruction avoids Qt shutdown races.
        import shiboken6
        shiboken6.delete(self.page())
        shiboken6.delete(self.profile)
