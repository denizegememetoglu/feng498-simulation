"""Copy run outputs from output/ into the static viewer's folders under docs/.

output/ is the source of truth and is not committed; docs/data is the copy the
viewer and the README read. Every pipeline step that writes such a file calls
`mirror()` for it right after writing. Mirroring used to happen only once, at
the end of `src.main`, so the files written by the later steps (analyze,
validate, sensitivity, stress test) went stale under docs/data.
"""

import os
import re
import shutil

DOCS_DATA = "docs/data"
DOCS_FIGURES = "docs/figures"
DOCS_TIMELINE = "docs/timeline"

# A playback record names the material that was picked. Partner material
# numbers are not published, so the copies under docs/ leave that member out.
_MATERIAL_FIELD = re.compile(
    rb',\s*"material"\s*:\s*(?:"(?:[^"\\]|\\.)*"|null)'
    rb'|"material"\s*:\s*(?:"(?:[^"\\]|\\.)*"|null)\s*,\s*'
)


def mirror(*names: str, src_dir: str = "output", dest_dir: str = DOCS_DATA) -> list[str]:
    """Copy each existing `src_dir/name` to `dest_dir/name`.

    Missing sources are skipped, so a partial run mirrors what it produced.
    Returns the names that were copied.
    """
    os.makedirs(dest_dir, exist_ok=True)
    copied = []
    for name in names:
        src = os.path.join(src_dir, name)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(dest_dir, name))
            copied.append(name)
    return copied


def strip_material_field(data: bytes) -> bytes:
    """Return JSON-lines `data` without its `"material": ...` members."""
    return _MATERIAL_FIELD.sub(b"", data)


def mirror_timeline(name: str, src_dir: str = "output", dest_dir: str = DOCS_TIMELINE) -> bool:
    """Copy one playback timeline to the viewer folder, without material numbers.

    Returns False when the source does not exist.
    """
    src = os.path.join(src_dir, name)
    if not os.path.exists(src):
        return False
    os.makedirs(dest_dir, exist_ok=True)
    with open(src, "rb") as f:
        data = strip_material_field(f.read())
    with open(os.path.join(dest_dir, name), "wb") as f:
        f.write(data)
    return True
