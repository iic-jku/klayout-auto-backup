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
from dataclasses import dataclass
from pathlib import Path
from typing import *


@dataclass
class SidecarInfo:
    """A sidecar file's path and its compound suffix."""
    path: Path
    suffix: str   # e.g. ".klay.klib"


class SidecarPathUtils:
    # Longest first so compressed compound formats retain the full layout suffix.
    HIERARCHICAL_LAYOUT_SUFFIXES: Tuple[str, ...] = (
        '.klay.gds.gz', '.klay.oas.gz', '.klay.txt.gz',
        '.klay.gds', '.klay.oas', '.klay.txt',
    )

    @staticmethod
    def _match_compound_suffix(path: Path) -> Optional[Tuple[str, str]]:
        name_lower = path.name.lower()
        for suffix in SidecarPathUtils.HIERARCHICAL_LAYOUT_SUFFIXES:
            if name_lower.endswith(suffix):
                stem = path.name[:-len(suffix)]
                return stem, path.name[len(stem):]
        return None

    @staticmethod
    def get_sidecar_paths(layout_path: Path) -> List[SidecarInfo]:
        """Return Library Manager's companion path and its backup suffix.

        Library Manager replaces only the final suffix with ``.klib``. For
        ``design.klay.gds.gz`` the companion is ``design.klay.gds.klib``.
        Preserve the original filename's case on case-sensitive filesystems.
        """
        match = SidecarPathUtils._match_compound_suffix(layout_path)
        if match is None:
            return []
        stem, _suffix = match
        # Same naming contract as Library Manager's LayoutFileSet.lib_path.
        sidecar_path = layout_path.with_suffix('.klib')
        return [SidecarInfo(path=sidecar_path,
                            suffix=sidecar_path.name[len(stem):])]

    @staticmethod
    def compound_suffix(path: Path) -> str:
        """Return the hierarchical suffix, or the original suffixes for other files."""
        match = SidecarPathUtils._match_compound_suffix(path)
        if match is not None:
            return match[1]
        return ''.join(path.suffixes)

    @staticmethod
    def compound_stem(path: Path) -> str:
        """Return the file stem with compound suffixes (like ``.klay.gds``) stripped.

        Falls back to splitting on the first dot for unknown formats.
        """
        match = SidecarPathUtils._match_compound_suffix(path)
        if match is not None:
            return match[0]
        return path.name.split('.')[0]
