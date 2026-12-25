"""Exercise the single-instance process without a display or the user's preferences."""

import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]

HIDDEN_PET = """
from PySide6.QtCore import QTimer
import main

class HiddenPet(main.Robot):
    def show(self):
        super().show()
        self.toggle_visible()
        QTimer.singleShot(350, self.ready)

    def ready(self):
        assert not self.isVisible() and not self.clock.isActive()
        print("hidden", flush=True)

main.Robot = HiddenPet
raise SystemExit(main.main())
"""


class Lifecycle(unittest.TestCase):
    def test_simultaneous_starts_share_one_pet(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryFile() as log:
            env = dict(os.environ, QT_QPA_PLATFORM='offscreen',
                       XDG_RUNTIME_DIR=temp, XDG_CONFIG_HOME=temp)
            command = [sys.executable, '-B', 'main.py']
            processes = []
            try:
                for _ in range(5):
                    processes.append(subprocess.Popen(command, cwd=ROOT, env=env, stderr=log))
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if sum(p.poll() is None for p in processes) <= 1:
                        break
                    time.sleep(0.025)
                log.seek(0)
                self.assertCountEqual([p.poll() for p in processes], [None, 0, 0, 0, 0],
                                      log.read().decode(errors='replace'))
                subprocess.run(command + ['--quit'], cwd=ROOT, env=env, check=True, timeout=8)
                for pet in processes:
                    self.assertEqual(pet.wait(timeout=3), 0)
                self.assertEqual(list(Path(temp).glob('xiaomao-pet.sock*')), [])
            finally:
                for pet in processes:
                    if pet.poll() is None:
                        pet.kill()
                        pet.wait()

    def test_hidden_pet_saves_and_releases_socket_on_signal(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig), tempfile.TemporaryDirectory() as temp:
                env = dict(os.environ, QT_QPA_PLATFORM='offscreen',
                           XDG_RUNTIME_DIR=temp, XDG_CONFIG_HOME=temp)
                command = [sys.executable, '-B', '-c', HIDDEN_PET]
                with subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True) as pet:
                    try:
                        self.assertTrue(select.select([pet.stdout], [], [], 8)[0])
                        self.assertEqual(pet.stdout.readline().strip(), 'hidden')
                        pet.send_signal(sig)
                        _, errors = pet.communicate(timeout=3)
                        self.assertEqual(pet.returncode, 0, errors)
                    finally:
                        if pet.poll() is None:
                            pet.kill()
                            pet.wait()
                self.assertTrue((Path(temp) / 'xiaomao-pet/desktop.ini').is_file())
                self.assertEqual(list(Path(temp).glob('xiaomao-pet.sock*')), [])
