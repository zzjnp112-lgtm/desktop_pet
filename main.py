"""Run one local desktop pet. Starting it again makes the existing pet clickable."""

import argparse
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QSettings, QStandardPaths
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from robot import ASSETS, Robot


def notify(name, command):
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(1500):
        raise RuntimeError('小铆正在启动或关闭，请稍后再试。')
    socket.write(command)
    socket.flush()
    if not socket.waitForReadyRead(2500) or bytes(socket.readAll()) != b'ok':
        raise RuntimeError('小铆没有确认操作，请稍后再试。')
    socket.disconnectFromServer()


def main():
    parser = argparse.ArgumentParser(description='启动或唤回像素机器人小铆。')
    parser.add_argument('--quit', action='store_true', help='关闭正在运行的小铆')
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName('小铆')
    app.setWindowIcon(QIcon(str(ASSETS / 'icon.png')))
    app.setQuitOnLastWindowClosed(False)

    # The socket is local to the signed-in user's desktop.
    runtime = Path(QStandardPaths.writableLocation(QStandardPaths.RuntimeLocation))
    name = str(runtime / 'xiaomao-pet.sock')
    lock = QLockFile(name + '.lock')
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        notify(name, b'Q' if args.quit else b'S')
        return 0
    if args.quit:
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    QLocalServer.removeServer(name)
    if not server.listen(name):
        raise RuntimeError('无法创建小铆的本地控制入口。' + server.errorString())
    prefs = QSettings(QSettings.IniFormat, QSettings.UserScope, 'xiaomao-pet', 'desktop')
    pet = Robot(prefs)

    def handle(socket):
        message = bytes(socket.readAll())
        if message not in (b'Q', b'S'):
            socket.disconnectFromServer()
            return
        if message == b'S':
            pet.summon()
        socket.write(b'ok')
        socket.flush()
        socket.disconnectFromServer()
        if message == b'Q':
            app.quit()

    def accept():
        while server.hasPendingConnections():
            peer = server.nextPendingConnection()
            peer.disconnected.connect(peer.deleteLater)
            peer.readyRead.connect(lambda p=peer: handle(p))
            if peer.bytesAvailable():
                handle(peer)

    server.newConnection.connect(accept)
    app.aboutToQuit.connect(pet.save)
    app.aboutToQuit.connect(pet.tray.hide)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    pet.show()
    try:
        return app.exec()
    finally:
        server.close()
        lock.unlock()


if __name__ == '__main__':
    sys.exit(main())
