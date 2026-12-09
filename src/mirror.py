"""Copy run outputs from output/ into the static viewer's folders under docs/.

output/ is the source of truth and is not committed; docs/data is the copy the
viewer and the README read. Every pipeline step that writes such a file calls
`mirror()` for it right after writing. Mirroring used to happen only once, at
the end of `src.main`, so the files written by the later steps (analyze,
validate, sensitivity, stress test) went stale under docs/data.
"""

import os
import shutil

DOCS_DATA = "docs/data"
DOCS_FIGURES = "docs/figures"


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
