"""Run one local desktop pet. Starting it again makes the existing pet clickable."""

import argparse
from hashlib import sha256
import signal
import sys
from pathlib import Path
from time import monotonic, sleep

from PySide6.QtCore import QLockFile, QSettings, QSocketNotifier, QStandardPaths, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from robot import ASSETS, Robot


def run_event_loop(app):
    """Deliver termination signals to Qt even when hiding has stopped animation."""
    stop_signals = (signal.SIGINT, signal.SIGTERM)
    if sys.platform == 'win32':
        stopping = False

        def request_stop(*_):
            nonlocal stopping
            stopping = True

        previous_handlers = {}
        for number in stop_signals:
            try:
                previous_handlers[number] = signal.signal(number, request_stop)
            except (OSError, ValueError):
                pass
        poll = QTimer()
        poll.setInterval(100)
        poll.timeout.connect(lambda: app.quit() if stopping else None)
        poll.start()
        try:
            return app.exec()
        finally:
            poll.stop()
            for number, handler in previous_handlers.items():
                signal.signal(number, handler)

    from socket import socketpair
    reader, writer = socketpair()
    with reader, writer:
        writer.setblocking(False)
        notifier = QSocketNotifier(reader.fileno(), QSocketNotifier.Read)

        def receive():
            if any(number in stop_signals for number in reader.recv(4096)):
                app.quit()

        notifier.activated.connect(receive)
        previous_fd = signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
        previous_handlers = {}
        try:
            # Python writes each caught signal number to the wakeup socket.
            for number in stop_signals:
                previous_handlers[number] = signal.signal(number, lambda *_: None)
            return app.exec()
        finally:
            notifier.setEnabled(False)
            for number, handler in previous_handlers.items():
                signal.signal(number, handler)
            signal.set_wakeup_fd(previous_fd)


def control_endpoint():
    """Return a lock path and local-server name for the current platform."""
    if sys.platform == 'win32':
        location = QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
        if not location:
            location = QStandardPaths.writableLocation(QStandardPaths.TempLocation)
        root = Path(location)
        root = root / 'xiaomao-pet'
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        token = sha256(str(root).casefold().encode('utf-8')).hexdigest()[:16]
        return str(root / 'instance.lock'), 'xiaomao-pet-' + token
    runtime = Path(QStandardPaths.writableLocation(QStandardPaths.RuntimeLocation))
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = str(runtime / 'xiaomao-pet.sock')
    return name + '.lock', name


def acquire_or_notify(lock, name, command):
    """Wait for a simultaneous launch to bind its socket. Send the command once."""
    deadline = monotonic() + 1.5
    while not lock.tryLock(0):
        if lock.error() != QLockFile.LockFailedError:
            raise RuntimeError('无法创建小铆的运行锁，请检查运行目录的写入权限。')
        socket = QLocalSocket()
        socket.connectToServer(name)
        if socket.waitForConnected(100):
            socket.write(command)
            socket.flush()
            if not socket.waitForReadyRead(2500) or bytes(socket.readAll()) != b'ok':
                raise RuntimeError('小铆没有确认操作，请稍后再试。')
            socket.disconnectFromServer()
            return False
        if monotonic() >= deadline:
            raise RuntimeError('小铆正在启动或关闭，请稍后再试。')
        sleep(0.025)
    return True


def main():
    parser = argparse.ArgumentParser(description='启动或唤回像素机器人小铆。')
    parser.add_argument('--quit', action='store_true', help='关闭正在运行的小铆')
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName('小铆')
    app.setWindowIcon(QIcon(str(ASSETS / 'icon.png')))
    app.setQuitOnLastWindowClosed(False)

    # The local endpoint is private to the signed-in user's desktop.
    lock_path, name = control_endpoint()
    lock = QLockFile(lock_path)
    lock.setStaleLockTime(0)
    if not acquire_or_notify(lock, name, b'Q' if args.quit else b'S'):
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
    app.aboutToQuit.connect(lambda: pet.chat and pet.chat.client.cancel())
    app.aboutToQuit.connect(pet.tray.hide)
    pet.show()
    try:
        return run_event_loop(app)
    finally:
        server.close()
        lock.unlock()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as error:
        sys.exit(str(error))
