#!/usr/bin/env python
# Calibre plugin « Garde OneDrive » ("OneDrive guard")
# Stops OneDrive while Calibre is open, so the library is never synced while it changes,
# and starts it again once Calibre has closed. Shows OneDrive's state in the status bar.

from calibre.customize import InterfaceActionBase


class OneDriveGuardPlugin(InterfaceActionBase):
    # Display name, and the name under which Calibre stores the plugin (plugins\Garde OneDrive.zip):
    # do not change it.
    name = 'Garde OneDrive'
    description = ('Met OneDrive en pause tant que Calibre est ouvert et le relance après la fermeture '
                   'de Calibre. Son état est affiché dans la barre d\'état (cliquer pour l\'arrêter ou le relancer).')
    supported_platforms = ['windows']
    author = 'lostquill (avec Claude)'
    version = (1, 0, 0)
    # Developed and tested with Calibre 9.19.0 on Windows 11.
    minimum_calibre_version = (9, 0, 0)

    actual_plugin = 'calibre_plugins.onedrive_guard.ui:OneDriveGuardAction'
