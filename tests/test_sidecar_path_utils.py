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

"""Run with python -m unittest discover -s tests -p test_sidecar_path_utils.py."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pymacros'))

from sidecar_path_utils import SidecarPathUtils


class SidecarPathTests(unittest.TestCase):
    def test_library_manager_sidecar_names(self):
        # Library Manager replaces only the final suffix, including for gzip files.
        for suffix in ('.gds', '.gds.gz', '.oas', '.oas.gz', '.txt', '.txt.gz'):
            for stem in ('design', 'design.rev2'):
                for name in (stem + '.klay' + suffix, stem + '.KLAY' + suffix.upper()):
                    with self.subTest(name=name):
                        layout = Path('project') / name
                        expected = layout.with_suffix('.klib')
                        sidecars = SidecarPathUtils.get_sidecar_paths(layout)
                        self.assertEqual([expected], [s.path for s in sidecars])
                        # Replacing the basename must preserve a restorable layout/map pair.
                        self.assertEqual('backup' + expected.name[len(stem):],
                                         'backup' + sidecars[0].suffix)
                        self.assertEqual(stem, SidecarPathUtils.compound_stem(layout))
                        self.assertEqual(name[len(stem):], SidecarPathUtils.compound_suffix(layout))

    def test_other_layout_suffixes_are_unchanged(self):
        for name, suffix in (('design.gds', '.gds'), ('design.gds.gz', '.gds.gz'),
                             ('design.rev2.gds', '.rev2.gds'), ('unsaved', ''), ('.hidden', '')):
            with self.subTest(name=name):
                self.assertEqual(suffix, SidecarPathUtils.compound_suffix(Path(name)))

    def test_unrelated_formats_have_no_sidecar(self):
        for name in ('design.gds', 'design.gds.gz', 'design.klay', 'design.klay.gds.zip'):
            with self.subTest(name=name):
                self.assertEqual([], SidecarPathUtils.get_sidecar_paths(Path(name)))


if __name__ == '__main__':
    unittest.main()
