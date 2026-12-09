# --------------------------------------------------------------------------------
# SPDX-FileCopyrightText: 2026 Martin Jan Köhler
# Johannes Kepler University, Institute for Integrated Circuits.
#
# This file is part of KPEX
# (see https://github.com/iic-jku/klayout-pex).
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
# --------------------------------------------------------------------------------

"""Run with klayout -z -nc -rx -r tests/test_backup_sidecars.py.

Put klayout-plugin-utils/python on PYTHONPATH before running.
"""

from datetime import datetime
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import pya

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pymacros'))

from auto_backup_plugin import BackupConfig, BackupScheduler


class BackupSidecarTests(unittest.TestCase):
    def test_written_backup_preserves_library_map_pair(self):
        # Exercise the actual writer, not just its filename calculation. A missing
        # map is silently skipped by the writer, making the filename bug easy to miss.
        for suffix in ('.gds', '.gds.gz', '.oas', '.oas.gz'):
            for timestamped in (False, True):
                with self.subTest(suffix=suffix, timestamped=timestamped), TemporaryDirectory() as folder:
                    source = Path(folder) / ('design.rev2.klay' + suffix)
                    sidecar = source.with_suffix('.klib')
                    contents = b'library-map regression fixture'
                    sidecar.write_bytes(contents)
                    layout = pya.Layout()
                    layout.dbu = 0.001
                    layout.create_cell('TOP').shapes(layout.layer(1, 0)).insert(pya.Box(0, 0, 100, 200))
                    scheduler = BackupScheduler(pya.MainWindow.instance().current_view())
                    config = BackupConfig(use_file_name_timestamps=timestamped,
                                          use_incremental_file_versions=not timestamped)
                    paths = scheduler.backup_layout_file_paths(config, source, datetime(2026, 12, 9, 12, 0))
                    scheduler._layout_file_writer_thread(layout, paths)
                    self.assertTrue(paths.layout_backup_path.is_file())
                    expected_map = paths.layout_backup_path.with_suffix('.klib')
                    self.assertTrue(expected_map.is_file(), str(expected_map))
                    self.assertEqual(contents, expected_map.read_bytes())
                    self.assertEqual([expected_map], [s.backup_path for s in paths.sidecars])
                    self.assertEqual(contents, sidecar.read_bytes())
                    restored = pya.Layout()
                    restored.read(str(paths.layout_backup_path))
                    self.assertEqual(pya.Box(0, 0, 100, 200), restored.top_cell().bbox())
                    scheduler.stop()


if __name__ == '__main__':
    result = unittest.main(argv=[__file__], exit=False).result
    pya.Application.instance().exit(0 if result.wasSuccessful() else 1)
