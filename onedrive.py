#!/usr/bin/env python
# Stopping and starting OneDrive, and waiting for Calibre to close.
# This module imports nothing from Calibre: the plugin uses it inside Calibre, and
# restart_helper.py uses it in a separate process after Calibre has closed.
# Every call to the operating system goes through a System object, so the tests
# can replace it with a fake one and never touch the real OneDrive.

import os
import subprocess
import time

ONEDRIVE_EXE = 'OneDrive.exe'
CALIBRE_EXE = 'calibre.exe'

# states returned by state()
ABSENT = 'absent'      # OneDrive is not installed
RUNNING = 'running'
STOPPED = 'stopped'

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
DETACHED_PROCESS = 0x00000008
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def candidate_paths(environ=None):
    '''The places where OneDrive.exe is installed, per-user installation first.'''
    environ = os.environ if environ is None else environ
    paths = []
    if environ.get('LOCALAPPDATA'):
        paths.append(os.path.join(environ['LOCALAPPDATA'], 'Microsoft', 'OneDrive', ONEDRIVE_EXE))
    for var in ('ProgramFiles', 'ProgramFiles(x86)'):
        if environ.get(var):
            paths.append(os.path.join(environ[var], 'Microsoft OneDrive', ONEDRIVE_EXE))
    return paths


class System:
    '''The real operating system (Windows).'''

    def processes(self, image_name):
        '''PIDs of the running processes whose executable is image_name (case ignored).'''
        return [pid for pid, name in _snapshot() if name.lower() == image_name.lower()]

    def image_path(self, pid):
        '''Full path of a process's executable, or None.'''
        return _image_path(pid)

    def is_file(self, path):
        return os.path.isfile(path)

    def launch(self, args, hidden=True):
        '''Start a program without waiting for it, detached from Calibre, with no window.'''
        flags = CREATE_NEW_PROCESS_GROUP | (CREATE_NO_WINDOW if hidden else DETACHED_PROCESS)
        try:
            # leave Calibre's job object if it has one, so the program survives Calibre
            return subprocess.Popen(args, creationflags=flags | CREATE_BREAKAWAY_FROM_JOB, close_fds=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return subprocess.Popen(args, creationflags=flags, close_fds=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def wait_for_exit(self, pid, timeout):
        '''True once process pid has ended (or never existed), False after timeout seconds.'''
        return _wait_for_exit(pid, timeout)

    def sleep(self, seconds):
        time.sleep(seconds)

    def monotonic(self):
        return time.monotonic()


class OneDrive:
    def __init__(self, system=None, environ=None):
        self.system = system or System()
        self.environ = os.environ if environ is None else environ

    def pids(self):
        return self.system.processes(ONEDRIVE_EXE)

    def is_running(self):
        return bool(self.pids())

    def exe(self):
        '''Path of OneDrive.exe: the running one if any, else the first one installed, else None.'''
        for pid in self.pids():
            path = self.system.image_path(pid)
            if path:
                return path
        for path in candidate_paths(self.environ):
            if self.system.is_file(path):
                return path
        return None

    def state(self):
        if self.is_running():
            return RUNNING
        return STOPPED if self.exe() else ABSENT

    def stop(self, timeout=60, poll=0.5):
        '''Ask OneDrive to quit, then wait until no OneDrive.exe is left.
        Returns 'stopped', 'already_stopped', 'absent' or 'timeout'.'''
        if not self.is_running():
            return 'already_stopped' if self.exe() else ABSENT
        exe = self.exe()
        if not exe:
            return 'timeout'  # running but its executable cannot be found: nothing we can do
        self.system.launch([exe, '/shutdown'])
        end = self.system.monotonic() + timeout
        while self.is_running():
            if self.system.monotonic() >= end:
                return 'timeout'
            self.system.sleep(poll)
        return 'stopped'

    def start(self, timeout=20, poll=0.5):
        '''Start OneDrive in the background (as Windows does at sign-in).
        Returns 'started', 'already_running', 'absent' or 'timeout'.'''
        if self.is_running():
            return 'already_running'
        exe = self.exe()
        if not exe:
            return ABSENT
        self.system.launch([exe, '/background'], hidden=False)
        end = self.system.monotonic() + timeout
        while not self.is_running():
            if self.system.monotonic() >= end:
                return 'timeout'
            self.system.sleep(poll)
        return 'started'

    def restart_after_calibre(self, calibre_pid, settle=5, log=None):
        '''Run by the helper once Calibre has asked to close: wait for Calibre's process to end,
        wait a little more, and start OneDrive unless Calibre has been started again
        (it restarts itself after a plugin is installed; the new Calibre keeps OneDrive stopped).
        Returns 'started', 'already_running', 'absent', 'timeout' or 'calibre_restarted'.'''
        log = log or (lambda msg: None)
        log(f'Waiting for Calibre (PID {calibre_pid}) to close')
        while not self.system.wait_for_exit(calibre_pid, 3600):
            log('Calibre is still open after one hour, still waiting')
        log(f'Calibre has closed, waiting {settle} s')
        self.system.sleep(settle)
        others = [p for p in self.system.processes(CALIBRE_EXE) if p != calibre_pid]
        if others:
            log(f'Calibre has been started again (PID {others}): OneDrive stays stopped')
            return 'calibre_restarted'
        result = self.start()
        log(f'Starting OneDrive: {result}')
        return result


def launch_restart_helper(calibre_debug_exe, helper_script, calibre_pid, log_path, system=None):
    '''Start restart_helper.py with Calibre's Python (calibre-debug.exe), hidden and detached.'''
    system = system or System()
    return system.launch([calibre_debug_exe, '-e', helper_script, str(calibre_pid), log_path], hidden=True)


# ---------------------------------------------------------------- Windows API (ctypes)

def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD))
    return k


def _snapshot():
    '''[(pid, executable name)] for every running process.'''
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                    ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                    ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                    ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', ctypes.c_long),
                    ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]

    k = _kernel32()
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
    TH32CS_SNAPPROCESS = 0x2
    h = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not h or h == wintypes.HANDLE(-1).value:
        raise OSError(ctypes.get_last_error(), 'CreateToolhelp32Snapshot failed')
    result = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = k.Process32FirstW(h, ctypes.byref(entry))
        while ok:
            result.append((entry.th32ProcessID, entry.szExeFile))
            ok = k.Process32NextW(h, ctypes.byref(entry))
    finally:
        k.CloseHandle(h)
    return result


def _image_path(pid):
    import ctypes
    from ctypes import wintypes
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    k = _kernel32()
    h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return None
        return buf.value
    finally:
        k.CloseHandle(h)


def _wait_for_exit(pid, timeout):
    SYNCHRONIZE = 0x00100000
    WAIT_OBJECT_0 = 0
    k = _kernel32()
    h = k.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not h:
        return True  # already gone
    try:
        return k.WaitForSingleObject(h, int(timeout * 1000)) == WAIT_OBJECT_0
    finally:
        k.CloseHandle(h)
