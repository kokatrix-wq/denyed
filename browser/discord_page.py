from __future__ import annotations

import logging
import re

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QMessageBox

from config import TRUSTED_HOSTS
from ui.screen_picker_dialog import ScreenPickerDialog


JS_DIAGNOSTICS = {
    'ResizeObserver loop completed with undelivered notifications.': 'resize_observer',
    'Could not find a View Model linked to Artboard BaseGlowRemapped.': 'rive_view_model',
    'Unable to determine render window for element [object HTMLDocument]': 'render_window',
    'Uncaught (in promise) Starting password login': 'password_login_promise',
}
JS_LOG = logging.getLogger('denyed.javascript')


def diagnostic_source(source: str) -> str:
    """Keep public Discord script locations, never URL credentials/query/fragments.

    Other paths may contain channel IDs, OAuth codes or local filenames. Even
    external hostnames are withheld, as they may carry user-controlled data.
    """
    url = QUrl(source)
    host = url.host().lower()
    if url.scheme() not in {'http', 'https'} or host not in TRUSTED_HOSTS | {'cdn.discordapp.com', 'discordapp.com'}:
        return '[source non publique ou externe]'
    path = url.path()
    if re.fullmatch(r'/assets/[a-zA-Z0-9_.-]{1,128}\.m?js', path):
        return f'{url.scheme()}://{host}{path}'
    return f'{url.scheme()}://{host}/[chemin masque]'


def trusted_origin(url: QUrl) -> bool:
    return url.scheme() == 'https' and url.host().lower() in TRUSTED_HOSTS and url.port(443) == 443


def embedded_destination(url: QUrl) -> bool:
    host = url.host().lower()
    return url.scheme() == 'https' and (host in TRUSTED_HOSTS or host in {'discord.gg', 'discord.com', 'hcaptcha.com', 'challenges.cloudflare.com'} or host.endswith('.hcaptcha.com'))


class DiscordPage(QWebEnginePage):
    def __init__(self, profile, parent=None, popup=False):
        super().__init__(profile, parent)
        self.popup = popup
        self.popup_hosts: set[str] = set()
        self.windows = []
        self.featurePermissionRequested.connect(self._permission)
        self.fullScreenRequested.connect(self._fullscreen)
        if hasattr(self, 'desktopMediaRequested'):
            self.desktopMediaRequested.connect(self._desktop)

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID):
        # Always preserve Qt's original console handling, including unknown errors.
        # Only fixed diagnostic labels and sanitized metadata enter app.log.
        try:
            levels = self.JavaScriptConsoleMessageLevel
            severity = {levels.InfoMessageLevel: logging.INFO,
                        levels.WarningMessageLevel: logging.WARNING,
                        levels.ErrorMessageLevel: logging.ERROR}.get(level, logging.WARNING)
            category = JS_DIAGNOSTICS.get(message.strip())
            if category is not None or severity >= logging.WARNING:
                JS_LOG.log(severity, 'JS category=%s source=%s line=%d',
                           category or 'unclassified_message_not_recorded',
                           diagnostic_source(sourceID), max(0, lineNumber))
        finally:
            super().javaScriptConsoleMessage(level, message, lineNumber, sourceID)

    def _permission(self, origin, feature):
        allowed = {getattr(QWebEnginePage.Feature, name) for name in ('MediaAudioCapture', 'MediaVideoCapture', 'MediaAudioVideoCapture', 'DesktopVideoCapture', 'DesktopAudioVideoCapture', 'Notifications') if hasattr(QWebEnginePage.Feature, name)}
        decision = QWebEnginePage.PermissionPolicy.PermissionGrantedByUser if trusted_origin(origin) and feature in allowed else QWebEnginePage.PermissionPolicy.PermissionDeniedByUser
        self.setFeaturePermission(origin, feature, decision)

    def _desktop(self, request):
        if not trusted_origin(self.url()):
            request.cancel()
            return
        dialog = ScreenPickerDialog(request, self.view_parent())
        dialog.exec()

    def view_parent(self):
        parent = self.parent()
        return parent if isinstance(parent, QWebEngineView) else None

    def _fullscreen(self, request):
        request.accept()
        view = self.view_parent()
        if view:
            view.window().showFullScreen() if request.toggleOn() else view.window().showNormal()

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if not is_main_frame:
            return True
        if url.toString() == 'about:blank' or embedded_destination(url):
            return True
        if self.popup and url.scheme() == 'https':
            if url.host() not in self.popup_hosts:
                result = QMessageBox.question(self.view_parent(), 'Authentification externe', f'Autoriser cette fenêtre à accéder à https://{url.host()} ?\nVérifiez le domaine avant de vous identifier.')
                if result != QMessageBox.StandardButton.Yes:
                    return False
                self.popup_hosts.add(url.host())
            return True
        if url.scheme() in {'https', 'http', 'mailto'}:
            QDesktopServices.openUrl(url)
        return False

    def createWindow(self, window_type):
        view = QWebEngineView()
        view.setWindowTitle('DENYED — Fenêtre web')
        view.resize(900, 700)
        page = DiscordPage(self.profile(), view, popup=True)
        view.setPage(page)
        self.windows.append(view)
        page.windowCloseRequested.connect(view.close)
        view.show()
        return page

    def close_popups(self):
        import shiboken6
        for window in self.windows:
            window.page().close_popups()
            window.close()
            shiboken6.delete(window.page())
            shiboken6.delete(window)
        self.windows.clear()
