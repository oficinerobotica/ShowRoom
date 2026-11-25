# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Make a relief map (normal map) from a texture photo.

    python3 tools/make_normal_map.py Stone.jpg [STRENGTH]

writes ``Stone_normal.png`` next to it, which ShowRoom pairs with the texture
by its name.  The height is guessed from the brightness (light stones stand
out of darker joints), which suits stone, brick, tiles and concrete.  The
photo should already tile: the map is made to tile with it.  STRENGTH (default
4) makes the relief steeper.  Needs numpy and Pillow.
"""
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from SceneFX import relief_maps     # noqa: E402


def main(path, strength=4.0):
    rgb = Image.open(path).convert('RGB')
    import numpy as np
    height = relief_maps.height_from_photo(np.asarray(rgb))
    normal = relief_maps.normal_from_height(height, strength)
    out = os.path.splitext(path)[0] + '_normal.png'
    Image.fromarray(normal, 'RGB').save(out, optimize=True)
    print(out)
    return out


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 4.0)
