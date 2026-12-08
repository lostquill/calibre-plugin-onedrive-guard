#!/usr/bin/env python
# « Garde OneDrive » plugin: stops OneDrive when Calibre opens, shows its state in the
# status bar, and hands the restart over to a hidden helper when Calibre closes.

import os
import sys
import traceback
from threading import Thread

from calibre.gui2 import question_dialog
from calibre.gui2.actions import InterfaceAction
from qt.core import QLabel, Qt, QTimer, pyqtSignal

from calibre_plugins.onedrive_guard import onedrive

# Action name: Calibre uses it to place the action in menus, do not change it.
NAME = 'Garde OneDrive'
REFRESH_MS = 3000
GREEN, ORANGE, GREY = '#2e9d48', '#e07b00', '#888888'
# the helper must not live in Calibre's temporary folder: Calibre wipes it when closing
HELPER_DIR = os.path.join(os.environ.get('TEMP') or os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'),
                          'calibre_onedrive_guard')


class Indicator(QLabel):
    '''Clickable "OneDrive : …" text for the status bar.'''

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        QLabel.__init__(self, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContentsMargins(6, 0, 6, 0)

    def show_state(self, text, color, tip):
        self.setText(text)
        self.setStyleSheet(f'QLabel {{ color: {color}; font-weight: bold; }}')
        self.setToolTip(tip)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        QLabel.mouseReleaseEvent(self, ev)


class OneDriveGuardAction(InterfaceAction):
    name = NAME
    action_spec = (NAME, None, 'Arrêter ou relancer OneDrive', None)
    action_type = 'global'
    # no toolbar button: the status bar indicator is the interface
    dont_add_to = frozenset(('toolbar', 'toolbar-device', 'context-menu', 'context-menu-device',
                             'context-menu-cover-browser'))

    sig_done = pyqtSignal(object, object)

    def genesis(self):
        self.onedrive = onedrive.OneDrive()
        self.busy = None        # text shown while OneDrive is being stopped or started
        self.indicator = None
        self.qaction.triggered.connect(self.toggle)
        self.sig_done.connect(self.work_done, type=Qt.ConnectionType.QueuedConnection)
        # as early as a plugin can: stop OneDrive in the background, the interface keeps loading
        self.run_in_thread('OneDrive : arrêt en cours…', self.onedrive.stop)

    def initialization_complete(self):
        self.indicator = Indicator(self.gui.status_bar)
        self.indicator.clicked.connect(self.toggle)
        self.gui.status_bar.addPermanentWidget(self.indicator)
        self.timer = QTimer(self.gui)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_MS)
        self.refresh()

    # ------------------------------------------------------------ state

    def refresh(self):
        if self.indicator is None:
            return
        if self.busy:
            self.indicator.show_state(self.busy, GREY, 'Patientez…')
            return
        try:
            state = self.onedrive.state()
        except Exception:
            traceback.print_exc()
            return
        if state == onedrive.STOPPED:
            self.indicator.show_state('OneDrive : arrêté', GREEN,
                                      'OneDrive est en pause : la bibliothèque n\'est pas synchronisée.\n'
                                      'Il sera relancé après la fermeture de Calibre.\n'
                                      'Cliquer pour le relancer maintenant.')
        elif state == onedrive.RUNNING:
            self.indicator.show_state('OneDrive : actif', ORANGE,
                                      'OneDrive tourne et peut synchroniser la bibliothèque pendant '
                                      'qu\'elle change.\nCliquer pour l\'arrêter.')
        else:
            self.indicator.show_state('OneDrive : absent', GREY, 'OneDrive n\'est pas installé sur cet ordinateur.')

    def toggle(self):
        if self.busy:
            return
        state = self.onedrive.state()
        if state == onedrive.RUNNING:
            self.run_in_thread('OneDrive : arrêt en cours…', self.onedrive.stop)
        elif state == onedrive.STOPPED:
            if question_dialog(self.gui, 'Relancer OneDrive ?',
                               '<p>Calibre est ouvert : si OneDrive tourne, il peut synchroniser la '
                               'bibliothèque pendant qu\'elle change.</p><p>Relancer OneDrive quand même ?</p>',
                               yes_text='Relancer OneDrive', no_text='Annuler'):
                self.run_in_thread('OneDrive : démarrage en cours…', self.onedrive.start)

    def run_in_thread(self, busy_text, job):
        self.busy = busy_text
        self.refresh()

        def run():
            try:
                self.sig_done.emit(job(), None)
            except Exception:
                self.sig_done.emit(None, traceback.format_exc())

        Thread(name='OneDriveGuard', target=run, daemon=True).start()

    def work_done(self, result, error):
        self.busy = None
        if error:
            print(f'{NAME}:', error, file=sys.stderr)
            self.gui.status_bar.show_message(f'{NAME} : erreur, voir le journal de débogage', 8000)
        elif result == 'timeout':
            self.gui.status_bar.show_message(f'{NAME} : OneDrive ne répond pas', 8000)
        self.refresh()

    # ------------------------------------------------------------ closing

    def shutting_down(self):
        # OneDrive is not started from here: Calibre is still closing its library.
        # A hidden helper waits for Calibre's process to end, then starts OneDrive.
        try:
            if self.onedrive.exe():
                self.launch_helper()
        except Exception:
            traceback.print_exc()
        return True

    def launch_helper(self):
        os.makedirs(HELPER_DIR, exist_ok=True)
        for name, content in get_resources(['restart_helper.py', 'onedrive.py']).items():  # noqa: F821
            with open(os.path.join(HELPER_DIR, name), 'wb') as f:
                f.write(content)
        log_path = os.path.join(HELPER_DIR, 'restart_helper.log')
        with open(log_path, 'w', encoding='utf-8'):
            pass
        bin_dir = os.path.dirname(os.path.abspath(sys.executable))
        onedrive.launch_restart_helper(os.path.join(bin_dir, 'calibre-debug.exe'),
                                       os.path.join(HELPER_DIR, 'restart_helper.py'), os.getpid(), log_path)
