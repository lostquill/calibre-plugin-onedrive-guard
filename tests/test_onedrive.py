#!/usr/bin/env python
# Unit tests for onedrive.py. A fake System replaces Windows: the real OneDrive is never touched.
# Run with Calibre's Python:
#   "C:\Program Files\Calibre2\calibre-debug.exe" -e tests\test_onedrive.py

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import onedrive  # noqa: E402

ENV = {'LOCALAPPDATA': r'C:\Users\x\AppData\Local', 'ProgramFiles': r'C:\Program Files'}
USER_EXE = r'C:\Users\x\AppData\Local\Microsoft\OneDrive\OneDrive.exe'
MACHINE_EXE = r'C:\Program Files\Microsoft OneDrive\OneDrive.exe'


class FakeSystem:
    '''Simulated processes and clock. OneDrive.exe /shutdown makes OneDrive quit after
    `quit_delay` seconds; /background starts it after `start_delay` seconds.'''

    def __init__(self, files=(), running=None, quit_delay=1.0, start_delay=1.0, quits=True):
        self.files = set(files)
        self.procs = dict(running or {})   # pid -> (name, path)
        self.now = 0.0
        self.launched = []
        self.pending = []                  # (time, action)
        self.quit_delay, self.start_delay, self.quits = quit_delay, start_delay, quits
        self.exited = {}                   # pid -> time at which the process ends
        self.next_pid = 1000

    def _tick(self):
        for t, action in list(self.pending):
            if t <= self.now:
                self.pending.remove((t, action))
                action()
        for pid, t in list(self.exited.items()):
            if t <= self.now:
                self.procs.pop(pid, None)
                del self.exited[pid]

    def add(self, name, path=None):
        self.next_pid += 1
        self.procs[self.next_pid] = (name, path)
        return self.next_pid

    def processes(self, image_name):
        self._tick()
        return [pid for pid, (name, _) in self.procs.items() if name.lower() == image_name.lower()]

    def image_path(self, pid):
        return self.procs.get(pid, (None, None))[1]

    def is_file(self, path):
        return path in self.files

    def launch(self, args, hidden=True):
        self.launched.append((list(args), hidden))
        if len(args) > 1 and args[1] == '/shutdown' and self.quits:
            def quit_all():
                for pid in [p for p, (n, _) in self.procs.items() if n == 'OneDrive.exe']:
                    del self.procs[pid]
            self.pending.append((self.now + self.quit_delay, quit_all))
        elif len(args) > 1 and args[1] == '/background':
            self.pending.append((self.now + self.start_delay, lambda: self.add('OneDrive.exe', args[0])))

    def wait_for_exit(self, pid, timeout):
        end = self.exited.get(pid)
        if pid not in self.procs:
            return True
        if end is not None and end <= self.now + timeout:
            self.now = max(self.now, end)
            self._tick()
            return True
        self.now += timeout
        return False

    def sleep(self, seconds):
        self.now += seconds
        self._tick()

    def monotonic(self):
        return self.now


def guard(system):
    return onedrive.OneDrive(system, ENV)


class FindingOneDrive(unittest.TestCase):
    def test_candidate_paths(self):
        self.assertEqual(onedrive.candidate_paths(ENV), [USER_EXE, MACHINE_EXE])
        self.assertEqual(onedrive.candidate_paths({}), [])

    def test_per_user_installation_first(self):
        self.assertEqual(guard(FakeSystem(files=[USER_EXE, MACHINE_EXE])).exe(), USER_EXE)

    def test_machine_wide_installation(self):
        self.assertEqual(guard(FakeSystem(files=[MACHINE_EXE])).exe(), MACHINE_EXE)

    def test_running_executable_wins(self):
        s = FakeSystem(files=[USER_EXE, MACHINE_EXE])
        s.add('OneDrive.exe', MACHINE_EXE)
        self.assertEqual(guard(s).exe(), MACHINE_EXE)

    def test_states(self):
        self.assertEqual(guard(FakeSystem()).state(), onedrive.ABSENT)
        self.assertEqual(guard(FakeSystem(files=[USER_EXE])).state(), onedrive.STOPPED)
        s = FakeSystem(files=[USER_EXE])
        s.add('onedrive.EXE', USER_EXE)
        self.assertEqual(guard(s).state(), onedrive.RUNNING)


class Stopping(unittest.TestCase):
    def test_stop_waits_until_every_process_is_gone(self):
        s = FakeSystem(files=[USER_EXE], quit_delay=3)
        s.add('OneDrive.exe', USER_EXE)
        s.add('OneDrive.exe', USER_EXE)
        s.add('calibre.exe')
        self.assertEqual(guard(s).stop(), 'stopped')
        self.assertEqual(s.launched, [([USER_EXE, '/shutdown'], True)])
        self.assertGreaterEqual(s.now, 3)
        self.assertEqual(s.processes('OneDrive.exe'), [])
        self.assertEqual(len(s.processes('calibre.exe')), 1)

    def test_already_stopped(self):
        s = FakeSystem(files=[USER_EXE])
        self.assertEqual(guard(s).stop(), 'already_stopped')
        self.assertEqual(s.launched, [])

    def test_absent(self):
        s = FakeSystem()
        self.assertEqual(guard(s).stop(), 'absent')
        self.assertEqual(s.launched, [])

    def test_timeout(self):
        s = FakeSystem(files=[USER_EXE], quits=False)
        s.add('OneDrive.exe', USER_EXE)
        self.assertEqual(guard(s).stop(timeout=10), 'timeout')
        self.assertGreaterEqual(s.now, 10)


class Starting(unittest.TestCase):
    def test_start_in_background(self):
        s = FakeSystem(files=[MACHINE_EXE])
        self.assertEqual(guard(s).start(), 'started')
        self.assertEqual(s.launched, [([MACHINE_EXE, '/background'], False)])

    def test_already_running(self):
        s = FakeSystem(files=[USER_EXE])
        s.add('OneDrive.exe', USER_EXE)
        self.assertEqual(guard(s).start(), 'already_running')
        self.assertEqual(s.launched, [])

    def test_absent(self):
        self.assertEqual(guard(FakeSystem()).start(), 'absent')


class RestartAfterCalibre(unittest.TestCase):
    def setUp(self):
        self.s = FakeSystem(files=[USER_EXE])
        self.calibre = self.s.add('calibre.exe')
        self.lines = []

    def run_helper(self):
        return guard(self.s).restart_after_calibre(self.calibre, settle=5, log=self.lines.append)

    def test_starts_onedrive_after_calibre_has_closed(self):
        self.s.exited[self.calibre] = 30
        self.assertEqual(self.run_helper(), 'started')
        self.assertGreaterEqual(self.s.now, 35)  # Calibre closed, then 5 more seconds
        self.assertEqual(self.s.launched, [([USER_EXE, '/background'], False)])

    def test_waits_as_long_as_calibre_is_open(self):
        self.s.exited[self.calibre] = 3 * 3600 + 10
        self.assertEqual(self.run_helper(), 'started')
        self.assertGreaterEqual(self.s.now, 3 * 3600 + 15)

    def test_leaves_onedrive_stopped_when_calibre_restarts(self):
        self.s.exited[self.calibre] = 10
        self.s.pending.append((12, lambda: self.s.add('calibre.exe')))
        self.assertEqual(self.run_helper(), 'calibre_restarted')
        self.assertEqual(self.s.launched, [])

    def test_calibre_already_gone(self):
        del self.s.procs[self.calibre]
        self.assertEqual(self.run_helper(), 'started')

    def test_onedrive_started_by_hand_meanwhile(self):
        self.s.exited[self.calibre] = 10
        self.s.add('OneDrive.exe', USER_EXE)
        self.assertEqual(self.run_helper(), 'already_running')
        self.assertEqual(self.s.launched, [])

    def test_helper_command_line_is_hidden(self):
        s = FakeSystem()
        onedrive.launch_restart_helper(r'C:\Calibre2\calibre-debug.exe', r'C:\t\restart_helper.py', 42,
                                       r'C:\t\log.txt', system=s)
        self.assertEqual(s.launched, [([r'C:\Calibre2\calibre-debug.exe', '-e', r'C:\t\restart_helper.py',
                                        '42', r'C:\t\log.txt'], True)])


class RealSystemReadOnly(unittest.TestCase):
    '''Read-only calls to Windows: list processes, never start or stop anything.'''

    def test_lists_own_process(self):
        sysm = onedrive.System()
        me = os.getpid()
        name = os.path.basename(sys.executable)
        self.assertIn(me, sysm.processes(name))
        self.assertEqual(os.path.normcase(sysm.image_path(me)), os.path.normcase(sys.executable))

    def test_wait_for_exit_of_missing_process(self):
        self.assertTrue(onedrive.System().wait_for_exit(4_000_000_000 - 4, 0.1))

    def test_wait_for_own_process_times_out(self):
        self.assertFalse(onedrive.System().wait_for_exit(os.getpid(), 0.05))


if __name__ == '__main__':
    # (under calibre-debug the __main__ module is Calibre's, so the test classes are named here)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromTestCase(c) for c in (
        FindingOneDrive, Stopping, Starting, RestartAfterCalibre, RealSystemReadOnly))
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
