"""Read only the number of idle seconds offered by the X11 screensaver extension."""

import ctypes as c

from PySide6.QtGui import QGuiApplication


class _Info(c.Structure):
    _fields_ = [('window', c.c_ulong), ('state', c.c_int), ('kind', c.c_int),
                ('til_or_since', c.c_ulong), ('idle', c.c_ulong), ('mask', c.c_ulong)]


class IdleTime:
    """Keep one private display connection. Other environments use elapsed time."""

    def __init__(self):
        self.display = None
        if QGuiApplication.platformName() != 'xcb':
            return
        try:
            x = c.CDLL('libX11.so.6')
            extension = c.CDLL('libXss.so.1')
            x.XOpenDisplay.argtypes = [c.c_char_p]
            x.XOpenDisplay.restype = c.c_void_p
            x.XDefaultRootWindow.argtypes = [c.c_void_p]
            x.XDefaultRootWindow.restype = c.c_ulong
            x.XCloseDisplay.argtypes = [c.c_void_p]
            extension.XScreenSaverQueryExtension.argtypes = [
                c.c_void_p, c.POINTER(c.c_int), c.POINTER(c.c_int)]
            extension.XScreenSaverQueryInfo.argtypes = [c.c_void_p, c.c_ulong, c.POINTER(_Info)]
        except (OSError, AttributeError):
            return
        self.x = x
        self.extension = extension
        self.display = x.XOpenDisplay(None)
        if not self.display:
            return
        event, error = c.c_int(), c.c_int()
        if not extension.XScreenSaverQueryExtension(self.display, c.byref(event), c.byref(error)):
            self.close()
            return
        self.root = x.XDefaultRootWindow(self.display)

    def seconds(self):
        if self.display:
            info = _Info()
            if self.extension.XScreenSaverQueryInfo(self.display, self.root, c.byref(info)):
                return info.idle / 1000
        return None

    def close(self):
        if self.display:
            self.x.XCloseDisplay(self.display)
            self.display = None
