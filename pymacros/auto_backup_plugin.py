# --------------------------------------------------------------------------------
# SPDX-FileCopyrightText: 2025-2026 Martin Jan Köhler
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.
# SPDX-License-Identifier: GPL-3.0-or-later
#--------------------------------------------------------------------------------

from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
import os 
from pathlib import Path
import re
import shutil
import sys
import threading
import traceback
from typing import *

import pya

from klayout_plugin_utils.debugging import debug, Debugging
from klayout_plugin_utils.event_loop import EventLoop
from klayout_plugin_utils.str_enum_compat import StrEnum

from sidecar_path_utils import SidecarPathUtils

#--------------------------------------------------------------------------------

path_containing_this_script = os.path.realpath(os.path.join(os.path.dirname(__file__)))

#--------------------------------------------------------------------------------

CONFIG_KEY__ENABLE_AUTO_BACKUPS = 'klayout_auto_backups_enabled'
CONFIG_KEY__AUTO_BACKUPS_CONFIG = 'klayout_auto_backups_config'


class LayoutFileFormat(StrEnum):
    SAME_AS_SOURCE = 'Same as Source'
    GDS_BINARY = 'GDS II Binary file'
    GDS_BINARY_GZ = 'GDS II Binary file (compressed)'
    GDS_TEXT = 'GDS II Text file'
    OASIS = 'OASIS file'

    def suffix(self, original_layout_path: Path) -> str:
        if self == LayoutFileFormat.SAME_AS_SOURCE:
                return SidecarPathUtils.compound_suffix(original_layout_path)
        elif self == LayoutFileFormat.GDS_BINARY:
                return '.gds'
        elif self == LayoutFileFormat.GDS_BINARY_GZ:
                return '.gds.gz'
        elif self == LayoutFileFormat.GDS_TEXT:
                return '.txt'
        elif self == LayoutFileFormat.OASIS:
                return '.oas'
        else:
            raise NotImplementedError(f"LayoutFileFormat.suffix: unhandled LayoutFileFormat {self}")


@dataclass
class BackupConfig:
    auto_backup_enabled: bool = True

    trigger_by_timeout: bool = True
    trigger_timeout_in_msec: int = 5 * 60 * 1000
    trigger_by_changes: bool = False
    trigger_change_theshold: int = 20
    use_relative_folder_path: bool = True
    relative_path: Path = Path('.') / 'backups'
    use_custom_folder_path: bool = False
    custom_folder_path: Path = Path.home() / 'klayout-backups'
    file_format: LayoutFileFormat = LayoutFileFormat.SAME_AS_SOURCE
    use_file_name_timestamps: bool = True
    use_incremental_file_versions: bool = False

    @classmethod
    def load(cls) -> BackupConfig:
        if Debugging.DEBUG:
            debug("BackupConfig.load")
            
        mw = pya.MainWindow.instance()
        enabled_str = mw.get_config(CONFIG_KEY__ENABLE_AUTO_BACKUPS) or 'true'
        config_str = mw.get_config(CONFIG_KEY__AUTO_BACKUPS_CONFIG)
        
        if config_str is None:
            return BackupConfig()
        else:
            d = pya.AbstractMenu.unpack_key_binding(config_str)
            
            timeout = pya.QTime.fromString(d['trigger_timeout'], 'mm:ss')
            trigger_timeout_in_msec = timeout.msecsSinceStartOfDay()
        
            return BackupConfig(
                auto_backup_enabled = cls.str2bool(enabled_str),
                trigger_by_timeout = cls.str2bool(d['trigger_by_timeout']),
                trigger_timeout_in_msec = trigger_timeout_in_msec,
                trigger_by_changes = cls.str2bool(d['trigger_by_changes']),
                trigger_change_theshold = int(d['trigger_change_theshold']),
                use_relative_folder_path = cls.str2bool(d['use_relative_folder_path']),
                relative_path = Path(d['relative_path']),
                use_custom_folder_path = cls.str2bool(d['use_custom_folder_path']),
                custom_folder_path = Path(d['custom_folder_path']),
                file_format = LayoutFileFormat(d['file_format']),
                use_file_name_timestamps = cls.str2bool(d['use_file_name_timestamps']),
                use_incremental_file_versions = cls.str2bool(d['use_incremental_file_versions'])
            )
    
    def save(self):
        if Debugging.DEBUG:
            debug("BackupConfig.save")
            
        mw = pya.MainWindow.instance()
        
        mw.set_config(CONFIG_KEY__ENABLE_AUTO_BACKUPS, 'true' if self.auto_backup_enabled else 'false')
            
        config_str = pya.AbstractMenu.pack_key_binding(self.dict())
        mw.set_config(CONFIG_KEY__AUTO_BACKUPS_CONFIG, config_str)
    
    def dict(self) -> Dict[str, str]:
        time = pya.QTime.fromMSecsSinceStartOfDay(self.trigger_timeout_in_msec)
        trigger_timeout_str = time.toString('mm:ss')
        return {
            'auto_backup_enabled': self.bool2str(self.auto_backup_enabled),
            'trigger_by_timeout': self.bool2str(self.trigger_by_timeout),
            'trigger_timeout': trigger_timeout_str,
            'trigger_by_changes': self.bool2str(self.trigger_by_changes),
            'trigger_change_theshold': str(self.trigger_change_theshold),
            'use_relative_folder_path': self.bool2str(self.use_relative_folder_path),
            'relative_path': str(self.relative_path),
            'use_custom_folder_path': self.bool2str(self.use_custom_folder_path),
            'custom_folder_path': str(self.custom_folder_path.resolve()),
            'file_format': self.file_format.value,
            'use_file_name_timestamps': self.bool2str(self.use_file_name_timestamps),
            'use_incremental_file_versions': self.bool2str(self.use_incremental_file_versions),
        }
    
    @staticmethod    
    def bool2str(v: bool) -> str:
        return 'true' if v else 'false'
    
    @staticmethod
    def str2bool(s: str) -> bool:
        return s == 'true'

    
#--------------------------------------------------------------------------------

class AutoBackupConfigPage(pya.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Automatic Backup Setup')
        
        loader = pya.QUiLoader()
        ui_path = os.path.join(path_containing_this_script, "AutoBackupConfigPage.ui")
        ui_file = pya.QFile(ui_path)
        try:
            ui_file.open(pya.QFile.ReadOnly)
            self.page = loader.load(ui_file, self)
        finally:
            ui_file.close()

        self.bottom = pya.QHBoxLayout()
        self.resetButton = pya.QPushButton('Reset')
        self.okButton = pya.QPushButton('OK')
        self.applyButton = pya.QPushButton('Apply')
        self.cancelButton = pya.QPushButton('Cancel')
        
        self.bottom.addWidget(self.resetButton)
        
        self.bottom.addStretch(1)
        
        self.bottom.addWidget(self.okButton)
        self.bottom.addWidget(self.applyButton)
        self.bottom.addWidget(self.cancelButton)
        
        layout = pya.QVBoxLayout(self)
        layout.addWidget(self.page)
        layout.addLayout(self.bottom)
        
        self.resetButton.clicked.connect(self.on_reset)
        self.okButton.clicked.connect(self.on_ok)
        self.applyButton.clicked.connect(self.on_apply)
        self.cancelButton.clicked.connect(self.on_cancel)
        
        self.okButton.setDefault(True)
        self.okButton.setAutoDefault(True)
        self.cancelButton.setAutoDefault(False)

        self.page.browse_pb.clicked.connect(self.on_browse_custom_folder)
        self.page.trigger_by_timeout_rb.toggled.connect(self.on_radio_buttons_changed)
        self.page.trigger_by_changes_rb.toggled.connect(self.on_radio_buttons_changed)
        self.page.custom_folder_rb.toggled.connect(self.on_radio_buttons_changed)
        self.page.relative_path_rb.toggled.connect(self.on_radio_buttons_changed)
        self.page.include_timestamp_rb.toggled.connect(self.on_radio_buttons_changed)
        self.page.incremental_version_numbers_rb.toggled.connect(self.on_radio_buttons_changed)
        
        self.page.folder_path_le.setReadOnly(True)
        
        # FIXME: currently, the KLayout API offers no way to track changes, 
        #        so for now hide the Trigger by Changes feature
        self.page.trigger_by_changes_widget.hide()
        
        self.load_config()

    def on_reset(self):
        if Debugging.DEBUG:
            debug("AutoBackupConfigPage.on_reset")
        
        try:
            config = BackupConfig()
            self.update_ui_from_config(config)    
        except Exception as e:
            print("AutoBackupConfigPage.on_reset caught an exception", e)
            traceback.print_exc()
        
    def on_ok(self):
        if Debugging.DEBUG:
            debug("AutoBackupConfigPage.on_ok")
        
        try:
            config = self.config_from_ui()
            config.save()        
        except Exception as e:
            print("AutoBackupConfigPage.on_ok caught an exception", e)
            traceback.print_exc()
        
        self.accept()

    def on_apply(self):
        if Debugging.DEBUG:
            debug("AutoBackupConfigPage.on_apply")

        try:
            config = self.config_from_ui()
            config.save()        
        except Exception as e:
            print("AutoBackupConfigPage.on_apply caught an exception", e)
            traceback.print_exc()
        
    def on_cancel(self):
        if Debugging.DEBUG:
            debug("AutoBackupConfigPage.on_cancel")
        self.reject()
    
    def config_from_ui(self) -> BackupConfig:
        return BackupConfig(
            auto_backup_enabled = self.page.enable_auto_backup_chb.checked,
            trigger_by_timeout = self.page.trigger_by_timeout_rb.checked,
            trigger_timeout_in_msec = int(self.page.timeout_te.time.msecsSinceStartOfDay()),
            trigger_by_changes = self.page.trigger_by_changes_rb.checked,
            trigger_change_theshold = self.page.max_changes_sb.value,
            use_relative_folder_path = self.page.relative_path_rb.checked,
            relative_path = Path(self.page.relative_path_le.text),
            use_custom_folder_path = self.page.custom_folder_rb.checked,
            custom_folder_path = Path(self.page.folder_path_le.text),
            file_format = LayoutFileFormat(self.page.file_format_cob.currentText),
            use_file_name_timestamps = self.page.include_timestamp_rb.checked,
            use_incremental_file_versions = self.page.incremental_version_numbers_rb.checked
        )
    
    def update_ui_from_config(self, config: BackupConfig):
        if Debugging.DEBUG:
            debug("AutoBackupConfigPage.update_ui_from_config")
        
        self.page.enable_auto_backup_chb.setChecked(config.auto_backup_enabled)
        
        self.page.trigger_by_timeout_rb.setChecked(config.trigger_by_timeout)
        self.page.timeout_te.setTime(pya.QTime.fromMSecsSinceStartOfDay(config.trigger_timeout_in_msec))
        
        self.page.trigger_by_changes_rb.setChecked(config.trigger_by_changes)
        self.page.max_changes_sb.setValue(config.trigger_change_theshold)
        
        self.page.relative_path_rb.setChecked(config.use_relative_folder_path)
        self.page.relative_path_le.setText(config.relative_path)

        self.page.custom_folder_rb.setChecked(config.use_custom_folder_path)
        self.page.folder_path_le.setText(config.custom_folder_path)
        
        idx = self.page.file_format_cob.findText(config.file_format.value)
        if idx >= 0:
            self.page.file_format_cob.setCurrentIndex(idx)

        self.page.include_timestamp_rb.setChecked(config.use_file_name_timestamps)
        self.page.incremental_version_numbers_rb.setChecked(config.use_incremental_file_versions)
        
        self.on_radio_buttons_changed()
        
    def on_radio_buttons_changed(self):
        if self.page.trigger_by_timeout_rb.checked:
            self.page.timeout_te.setEnabled(True)
            self.page.max_changes_sb.setEnabled(False)
        elif self.page.trigger_by_changes_rb.checked:
            self.page.max_changes_sb.setEnabled(True)
            self.page.timeout_te.setEnabled(False)
            
        if self.page.custom_folder_rb.checked:
            self.page.folder_path_le.setEnabled(True)
            self.page.relative_path_le.setEnabled(False)
        elif self.page.relative_path_rb.checked:
            self.page.relative_path_le.setEnabled(True)
            self.page.folder_path_le.setEnabled(False)
        
    def load_config(self):
        if Debugging.DEBUG:
            debug("AutoBackupConfigPage.load_config")
    
        config = BackupConfig.load()
        self.update_ui_from_config(config)
    
    def on_browse_custom_folder(self):
        if Debugging.DEBUG:
            debug("AutoBackupConfigPage.on_browse_custom_folder")

        folder = pya.QFileDialog.getExistingDirectory(
            self,                   # parent (dialog stays on top)
            "Select Backup Folder", # title
            "",                     # starting dir ("" = default to last used / home)
            pya.QFileDialog.ShowDirsOnly | pya.QFileDialog.DontResolveSymlinks
        )

        if folder:
            self.page.folder_path_le.setText(folder)


#--------------------------------------------------------------------------------

@dataclass
class SidecarBackupEntry:
    """A single sidecar file to back up alongside the main layout."""
    source_path: Path       # original sidecar on disk
    backup_path: Path       # destination in the backup directory


@dataclass
class BackupPaths:
    """Backup destinations for the layout file and all of its sidecars."""
    layout_backup_path: Path
    sidecars: List[SidecarBackupEntry] = field(default_factory=list)


#--------------------------------------------------------------------------------


@dataclass
class LayoutSnapshot:
    cell_view: pya.CellView
    layout: pya.Layout
    backup_file_path: Path
    timestamp: datetime

    @cached_property
    def layout_serialized_data(self) -> bytes:
        o = pya.SaveLayoutOptions()
        o.oasis_recompress=True
        o.oasis_permissive=True
        o.select_all_cells()
        o.select_all_layers()
        o.set_format_from_filename('example.oas')
        data = self.layout.write_bytes(o)
        return data
    
    def needs_backup(self, previous_snapshot: LayoutSnapshot) -> bool:
        if not previous_snapshot.backup_file_path.exists():
            if Debugging.DEBUG:
                debug(f"LayoutSnapshot.needs_backup: backup needed, "
                      f"no previous backup yet: {str(self.backup_file_path)}")
            return True
        if previous_snapshot.timestamp > self.timestamp:
            if Debugging.DEBUG:
                debug(f"LayoutSnapshot.needs_backup: backup not needed, previous backup is newer: "
                      f"{str(previous_snapshot.backup_file_path)}")
            return False  # we lag behind
        
        same_data = self.layout_serialized_data == previous_snapshot.layout_serialized_data
        if Debugging.DEBUG:
            debug(f"LayoutSnapshot.needs_backup: backup {'not ' if same_data else ''}needed, data differs, "
                  f"path {str(previous_snapshot.backup_file_path)}")
        
        return not same_data


#--------------------------------------------------------------------------------
        

class BackupScheduler:
    def __init__(self, view: pya.LayoutView):
        self.view = view
        self.config = None
        
        mw = pya.MainWindow.instance()
        self.timer = pya.QTimer(mw)
        self.file_writer_thread = None
        
        self.previous_snapshot_by_path: Dict[Path, LayoutSnapshot] = {}

    def start(self, config: BackupConfig):
        if Debugging.DEBUG:
            debug("BackupScheduler.start")
    
        self.config = config
        
        if self.timer.active:
            self.timer.stop()
        
        if config.trigger_by_timeout:
            self.timer.interval = config.trigger_timeout_in_msec
            self.timer.timeout += self.on_timeout
            # ...
            self.timer.start()
        # elif config.trigger_by_changes:
        #    self.change_counter = 0
        
    def stop(self):
        if Debugging.DEBUG:
            debug("BackupScheduler.stop")
        self.config = None
        self.timer.stop()

    @staticmethod
    def _atomic_copy(src: Path, dst: Path):
        """Copy *src* to *dst* atomically via a temporary file."""
        tmp = dst.with_name(".tmp_" + dst.name)
        shutil.copy2(str(src), str(tmp))
        os.replace(str(tmp), str(dst))
    
    def _layout_file_writer_thread(self, 
                                   layout: pya.Layout, 
                                   backup_paths: BackupPaths):
        if Debugging.DEBUG:
            debug(f"BackupScheduler._layout_file_writer_thread ({backup_paths.layout_backup_path})")
        
        try:
            # Write the layout atomically
            backup_dir = backup_paths.layout_backup_path.parent
            backup_dir.mkdir(parents=False, exist_ok=True)
            
            tmp_file_path = backup_paths.layout_backup_path.with_name(".tmp_" + backup_paths.layout_backup_path.name)
            layout.write(str(tmp_file_path))
            os.replace(str(tmp_file_path), str(backup_paths.layout_backup_path))
            
            # Copy every sidecar file atomically
            for sidecar in backup_paths.sidecars:
                if sidecar.source_path.exists():
                    self._atomic_copy(sidecar.source_path, sidecar.backup_path)
                    if Debugging.DEBUG:
                        debug(f"BackupScheduler._layout_file_writer_thread: "
                              f"sidecar {sidecar.source_path.name} -> {sidecar.backup_path}")
                else:
                    if Debugging.DEBUG:
                        debug(f"BackupScheduler._layout_file_writer_thread: "
                              f"sidecar {sidecar.source_path} not found on disk, skipping")
        except Exception as e:
            print("BackupScheduler._layout_file_writer_thread caught an exception", e)
            traceback.print_exc()
        
    def scan_backup_dir_for_highest_version(self, backup_dir_path: Path, original_stem: str) -> Optional[Tuple[int, str]]:
        pattern = re.compile(fr"{re.escape(original_stem)}_backup_v(\d+)\..*$")

        max_version = -1
        max_filename = None
        if backup_dir_path.exists():
            for f in backup_dir_path.iterdir():
                if f.is_file():
                    m = pattern.match(f.name)
                    if m:
                        version = int(m.group(1))
                        max_version = max(max_version, version)
                        max_filename = f.name
        if max_filename is None:
            return None
        return (max_version, max_filename)
    
    def backup_layout_file_paths(self, 
                                 config: BackupConfig, 
                                 original_layout_path: Path,
                                 timestamp: datetime) -> BackupPaths:
        """Compute backup paths for the layout and its optional sidecar, e.g. .klay.lib.
        
        Both files share the same timestamp / version number so they stay paired.
        """
        
        # --- backup directory ---------------------------------------------------
        backup_dir_path: Path
        if config.use_relative_folder_path:
            backup_dir_path = original_layout_path.parent / config.relative_path
        elif config.use_custom_folder_path:
            backup_dir_path = config.custom_folder_path
        else:
            raise NotImplementedError(f"can't obtain backup folder path for config {config}")
        
        # --- stem & suffix ------------------------------------------------------
        original_stem = SidecarPathUtils.compound_stem(original_layout_path)
        new_suffix = config.file_format.suffix(original_layout_path=original_layout_path)
        if not new_suffix:
            new_suffix = '.gds.gz'  # for new, never yet saved files, default to .gds.gz
        if not original_stem:  # unsaved file
            original_stem = 'unsaved'
            
        # --- versioned / timestamped base name (no extension) -------------------
        if config.use_file_name_timestamps:
            timestamp_str = timestamp.strftime("%Y-%m-%d_%Hh%Mm%S") + f"_{timestamp.microsecond // 1000:03d}"
            backup_base = f"{original_stem}_backup_{timestamp_str}"
        elif config.use_incremental_file_versions:
            result = self.scan_backup_dir_for_highest_version(backup_dir_path, original_stem)
            version = (result[0] if result is not None else -1) + 1
            if Debugging.DEBUG:
                debug(f"BackupScheduler.backup_layout_file_paths: next version {version}")
            backup_base = f"{original_stem}_backup_v{version:03d}"
        else:
            raise NotImplementedError(f"can't obtain backup file name for config {config}")
        
        layout_backup_path = backup_dir_path / f"{backup_base}{new_suffix}"
        
        # --- sidecar files ------------------------------------------------------
        sidecars: List[SidecarBackupEntry] = [
            SidecarBackupEntry(
                source_path=info.path,
                backup_path=backup_dir_path / f"{backup_base}{info.suffix}",
            )
            for info in SidecarPathUtils.get_sidecar_paths(original_layout_path)
        ]

        return BackupPaths(layout_backup_path=layout_backup_path,
                           sidecars=sidecars)
        
    # Keep the old single-path API name for backward compat (used by LayoutSnapshot)
    def backup_layout_file_path(self,
                                config: BackupConfig,
                                original_layout_path: Path,
                                timestamp: datetime) -> Path:
        return self.backup_layout_file_paths(config, original_layout_path, timestamp).layout_backup_path
    
    def on_timeout(self):
        if Debugging.DEBUG:
            debug("BackupScheduler.on_timeout")

        try:
            config = BackupConfig.load()
        
            mw = pya.MainWindow.instance()
            for i in range(0, mw.views()):
                lv = mw.view(i)
                if lv.is_dirty():
                    for j in range(0, lv.cellviews()):
                        cv = lv.cellview(j)
                        if not cv.is_dirty():
                            continue
                            
                        # NOTE: as we do successive backups,
                        #       the original layout file is never touched, so the Layout.is_dirty() will always stay True
                        #
                        #       but really we want to know if there is anything new, 
                        #       worthy of backup since the previous backup,
                        #       otherwise we end up with a lot of redundant files

                        if Debugging.DEBUG:
                            debug(f"BackupScheduler.on_timeout: cell view {cv.name} is dirty!")
                        
                        # NOTE: KLayout clears the undo stack as soon as we write even a copy of the layout object,
                        #        so we need to disconnect the undo manager by creating a new instance
                        layout_copy = pya.Layout()
                        layout_copy.assign(cv.layout())
                        
                        timestamp = datetime.now()
                        
                        original_layout_path = Path(cv.filename())
                        
                        backup_paths = self.backup_layout_file_paths(config, original_layout_path, timestamp)
                        
                        pending_backup = LayoutSnapshot(cell_view=cv, 
                                                        layout=layout_copy,
                                                        backup_file_path=backup_paths.layout_backup_path,
                                                        timestamp=timestamp)
                        
                        previous_backup = self.previous_snapshot_by_path.get(original_layout_path, None)
                        
                        # let's see if there is anything new
                        if previous_backup is None or \
                           pending_backup.needs_backup(previous_backup):
                            self.previous_snapshot_by_path[original_layout_path] = pending_backup
                            
                            if self.file_writer_thread is not None and self.file_writer_thread.is_alive():
                                self.file_writer_thread.join()
                            
                            self.file_writer_thread = threading.Thread(target=self._layout_file_writer_thread, 
                                                                       args=(layout_copy, backup_paths))  #, daemon=True)
                            self.file_writer_thread.start()
                else:
                    if Debugging.DEBUG:
                        if lv.active_cellview().cell is None:
                            debug(f"BackupScheduler.on_timeout: layout view nas no cell (thus not dirty)!")
                        else:
                            debug(f"BackupScheduler.on_timeout: layout view {lv.active_cellview().cell.name} is not dirty!")
            
        except Exception as e:
            print("BackupScheduler.on_timeout caught an exception", e)
            traceback.print_exc()

    def effective_folder_path(self, layout_path: str) -> Optional[str]:
        path: str
        if self.config.use_relative_folder_path:
            path = os.path.join(os.path.dirname(layout_path), self.config.relative_path)
        elif self.config.use_custom_folder_path:
            path = self.config.custom_folder_path
        path = os.abspath(os.realpath(path))
        if path == None or path == '' or path == '/':
            return None
        return path
    



#--------------------------------------------------------------------------------

class AutoBackupPluginFactory(pya.PluginFactory):
    def __init__(self):
        super().__init__()
        
        if Debugging.DEBUG:
            debug("AutoBackupPluginFactory.ctor")
        
        self.has_tool_entry = False
        self.register(-1000, "klayout_auto_backup_enabled", "Automatic Backups")
        
        try:
            mw = pya.MainWindow.instance()
            self.scheduler = BackupScheduler(mw)
            
            if CONFIG_KEY__ENABLE_AUTO_BACKUPS not in mw.get_config_names():
                mw.set_config(CONFIG_KEY__ENABLE_AUTO_BACKUPS, 'true')
            
            self.setup()
        except Exception as e:
            print("AutoBackupPluginFactory.ctor caught an exception", e)
            traceback.print_exc()
  
    def configure(self, name: str, value: str) -> bool:
        if Debugging.DEBUG:
            debug(f"AutoBackupPluginFactory.configure, name={name}, value={value}")

        if name == CONFIG_KEY__ENABLE_AUTO_BACKUPS:
            self.setup()
            # mw = pya.MainWindow.instance()
            # menu = mw.menu()
            # action = menu.action('file_menu.auto_backup_menu.#0')
            # if action is not None:
            #     action.checked = value == 'true'
        elif name == CONFIG_KEY__AUTO_BACKUPS_CONFIG:
            self.setup()
        
        return False

    def toggle_auto_backup_enabled(self, action: pya.Action):
        if Debugging.DEBUG:
            debug(f"AutoBackupPluginFactory.toggle_auto_backup_enabled: {action.checked}")
            
        mw = pya.MainWindow.instance()
        mw.set_config(CONFIG_KEY__ENABLE_AUTO_BACKUPS, 'true' if action.checked else 'false')
    
    def open_auto_backup_preferences(self, action: pya.Action):
        if Debugging.DEBUG:
            debug("AutoBackupPluginFactory.open_auto_backup_preferences")
        
        mw = pya.MainWindow.instance()
        self.config_window = AutoBackupConfigPage(mw)
        self.config_window.show()
    
    def reset_menu(self):
        if Debugging.DEBUG:
            debug("AutoBackupPluginFactory.reset_menu")
        
        config = BackupConfig.load()
        
        mw = pya.MainWindow.instance()
        menu = mw.menu()
        
        menu.insert_separator("file_menu.end", "auto_backup_separator")
        menu.insert_menu("file_menu.end", "auto_backup_menu",  "Automatic Backups")

        action = pya.Action()
        action.title = "Enable Automatic Backups"
        action.checkable = True
        action.checked = config.auto_backup_enabled
        action.on_triggered += lambda a=action: self.toggle_auto_backup_enabled(a)
        menu.insert_item(f"file_menu.auto_backup_menu.#0", f"auto_backup_enable", action)
        
        action = pya.Action()
        action.title = "Setup Automatic Backups"
        action.on_triggered += lambda a=action: self.open_auto_backup_preferences(a)
        menu.insert_item(f"file_menu.auto_backup_menu.#1", f"auto_backup_setup", action)

    def setup(self):
        if Debugging.DEBUG:
            debug(f"AutoBackupPluginFactory.setup")
    
        self.reset_menu()
        
        self.scheduler.stop()

        config = BackupConfig.load()
        if config.auto_backup_enabled:
            self.scheduler.start(config)

    def stop(self):
        self.reset_menu()
        if self.scheduler is not None:
            self.scheduler.stop()

