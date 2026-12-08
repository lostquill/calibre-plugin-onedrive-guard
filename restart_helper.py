#!/usr/bin/env python
# Small program started by the « Garde OneDrive » plugin when Calibre closes.
# It runs hidden (no window), waits until Calibre's process has ended, then starts OneDrive
# again, unless Calibre has been started again in the meantime.
# Usage: calibre-debug.exe -e restart_helper.py <calibre PID> <log file>
import datetime
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import onedrive  # noqa: E402


def main():
    pid, log_path = int(sys.argv[-2]), sys.argv[-1]

    def log(msg):
        try:
            with open(log_path, 'a', encoding='utf-8') as f:
                f.write(f'{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n')
        except OSError:
            pass

    try:
        onedrive.OneDrive().restart_after_calibre(pid, log=log)
    except Exception:
        log(traceback.format_exc())


main()
