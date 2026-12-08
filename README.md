# Garde OneDrive: pause OneDrive while Calibre is open

A Calibre plugin that stops OneDrive when Calibre opens and starts it again once Calibre has closed, so a library kept in a OneDrive folder is never synced while Calibre is changing it. A light in Calibre's status bar shows OneDrive's state.

Version 1.0.0. Written for and tested with Calibre 9.19.0 on Windows 11. Windows only. The interface is in French.

This is a personal tool, shared as is: it was built for my own setup and tested on a single computer. Feel free to use or adapt it, but expect no support.

## Why this plugin exists

My Calibre library lives in a OneDrive folder. Calibre's database (`metadata.db`) changes constantly while Calibre is open, and a sync tool copying it halfway through a write can leave a damaged copy in the cloud, or bring one back. The safe rule is simple: OneDrive must not run while Calibre is open.

A launcher script can stop OneDrive before starting Calibre, but it only protects the launches that go through it. A plugin runs whatever way Calibre is started: Start menu, taskbar, opening an ebook file, or Calibre restarting itself after a plugin install.

## What it does

- **When Calibre opens**: runs `OneDrive.exe /shutdown` and waits, in the background, until no `OneDrive.exe` process is left. The interface is not blocked.
- **When Calibre closes**: OneDrive is *not* started from inside Calibre, because Calibre is still closing its library at that point. Instead the plugin starts a small hidden helper (`restart_helper.py`, run with Calibre's own `calibre-debug.exe`, with no window). The helper waits until Calibre's process has ended, waits 5 more seconds, and starts OneDrive with `/background`, the way Windows starts it at sign-in.
- **When Calibre restarts itself** (after a plugin install, for example): the helper sees that a new `calibre.exe` has appeared and leaves OneDrive stopped. The new Calibre's copy of the plugin takes over.
- **Status bar**: a permanent indicator at the bottom right, refreshed every 3 seconds:
  - **OneDrive : arrêté** (green): OneDrive is paused.
  - **OneDrive : actif** (orange): OneDrive is running.
  - **OneDrive : absent** (grey): OneDrive is not installed; the plugin does nothing.
- **Click the indicator** to stop OneDrive, or to start it again by hand. Starting it while Calibre is open asks for confirmation first.

OneDrive is looked for in `%LOCALAPPDATA%\Microsoft\OneDrive\OneDrive.exe` (per-user installation) and `%ProgramFiles%\Microsoft OneDrive\OneDrive.exe` (machine-wide installation). When OneDrive is running, the executable of the running process is used.

## Known limit

Calibre opens the library a few seconds before any plugin runs, so OneDrive is stopped a few seconds after the library is opened, not before. Opening a library only reads it, so in practice this window is harmless; if it matters to you, stop OneDrive by hand before opening Calibre.

## Installing

1. Close Calibre.
2. Double-click `install.cmd`. It rebuilds `OneDriveGuard.zip` from the sources and installs it with `calibre-customize.exe -a`.
3. Open Calibre. The indicator appears at the bottom right of the window.

Or by hand: Calibre, Preferences, Plugins, "Load plugin from file", pick `OneDriveGuard.zip`, then restart Calibre.

The plugin adds no toolbar button. Its action, **Garde OneDrive**, can be added to a toolbar or menu through Preferences, Toolbars & menus, if you want one; it does the same as clicking the indicator.

## Troubleshooting

- The helper writes what it did to `%TEMP%\calibre_onedrive_guard\restart_helper.log` (overwritten at each close of Calibre).
- If OneDrive did not come back after Calibre closed, start it from the Start menu; it picks up where it left off.

## Files

| File | Role |
|---|---|
| `__init__.py` | Plugin declaration for Calibre |
| `ui.py` | Stop at startup, status bar indicator, launch of the helper at closing |
| `onedrive.py` | Stopping and starting OneDrive, waiting for Calibre; imports nothing from Calibre |
| `restart_helper.py` | Hidden helper run after Calibre closes |
| `tests/test_onedrive.py` | Unit tests; a fake system replaces Windows, the real OneDrive is never touched |
| `tools/build_zip.py` | Builds `OneDriveGuard.zip` |
| `install.cmd` | Builds and installs the plugin |

## Tests

    "C:\Program Files\Calibre2\calibre-debug.exe" -e tests\test_onedrive.py

## License

GPL v3, like Calibre. See `LICENSE`.
