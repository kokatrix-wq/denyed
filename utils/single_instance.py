from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    show_requested = Signal()
    NAME = 'DENYED.Desktop.Client.v1'

    def __init__(self):
        super().__init__()
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._receive)

    def acquire(self) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self.NAME)
        if socket.waitForConnected(700):
            socket.write(b'SHOW\n')
            socket.waitForBytesWritten(700)
            socket.disconnectFromServer()
            return False
        if not self.server.listen(self.NAME):
            # Never remove another instance's endpoint during a startup race.
            raise RuntimeError('Une instance DENYED est déjà en cours de démarrage.')
        return True

    def _receive(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._read(socket)

    def _read(self, socket):
        if b'SHOW' in bytes(socket.readAll()):
            self.show_requested.emit()
