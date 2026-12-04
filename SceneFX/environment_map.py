# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""The studio that shiny parts reflect: six cube map faces made with numpy.

A light room seen from the model: a bright ceiling, a soft horizon and a
dark floor, with three soft boxes (left, right and above the camera).  It
is laid out in eye space, as the reflections read it: +y is up on the
screen and +z is behind the camera, which is what a face turned to the
viewer reflects.  Nothing is loaded from disk, and the same numbers always
give the same pictures.

``blurred`` is the same room seen through a frosted surface: softer and
wider, for brushed and blasted metals.
"""
from __future__ import annotations

import numpy as np

FACES = ('+x', '-x', '+y', '-y', '+z', '-z')
SIZE = 128                       # pixels on a side of each face

_CEILING = (0.55, 0.35)          # brightness at the horizon, more at the top
_FLOOR = (0.10, 0.10)            # brightness at the horizon, more below
_HORIZON = 0.06                  # half-height of the soft horizon
# soft boxes: direction, half width, half height, brightness
_BOXES = (((-0.7, 0.5, 0.6), 0.12, 0.45, 1.0),
          ((0.8, 0.45, 0.5), 0.08, 0.40, 0.8),
          ((0.0, 1.0, 0.25), 0.50, 0.10, 0.6))
_EDGE = 6.0                      # how sharp the edges of a box are
_BLUR = 2.2                      # how much wider and softer when blurred
_WARMTH = (0.98, 1.0, 1.02)      # a hint of a cool studio


def _directions(face: str, size: int) -> np.ndarray:
    """Unit directions through the pixels of a face (OpenGL cube layout)."""
    a = (np.arange(size) + 0.5) / size * 2.0 - 1.0
    u, v = np.meshgrid(a, -a)
    one = np.ones_like(u)
    d = {'+x': (one, v, -u), '-x': (-one, v, u),
         '+y': (u, one, -v), '-y': (u, -one, v),
         '+z': (u, v, one), '-z': (-u, v, -one)}[face]
    vectors = np.stack(d, -1)
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


def _box(d: np.ndarray, centre: tuple, width: float, height: float,
         power: float, edge: float) -> np.ndarray:
    c = np.asarray(centre, float)
    c /= np.linalg.norm(c)
    side = np.cross((0.0, 1.0, 0.0), c)
    side /= np.linalg.norm(side)
    up = np.cross(c, side)
    across = np.abs(d @ side) / width
    along = np.abs(d @ up) / height
    facing = (d @ c) > 0.0
    inside = np.clip(1.0 - np.maximum(across, along), 0.0, 1.0)
    return power * facing * np.clip(inside * edge, 0.0, 1.0)


def radiance(d: np.ndarray, blur: float = 1.0) -> np.ndarray:
    """Brightness (0..1) of the studio in the directions ``d`` (..., 3)."""
    y = d[..., 1]
    ceiling = _CEILING[0] + _CEILING[1] * np.clip(y, 0.0, 1.0) ** 0.7
    floor = _FLOOR[0] + _FLOOR[1] * np.clip(-y, 0.0, 1.0)
    t = np.clip(y / (_HORIZON * blur) * 0.5 + 0.5, 0.0, 1.0)
    light = floor * (1.0 - t) + ceiling * t
    for centre, width, height, power in _BOXES:
        light = light + _box(d, centre, width * blur, height * blur,
                             power / blur, _EDGE / blur)
    return np.clip(light, 0.0, 1.0)


def faces(blurred: bool = False, size: int = SIZE) -> dict:
    """{face: RGB uint8 array (size, size, 3)}, rows from the top."""
    blur = _BLUR if blurred else 1.0
    out = {}
    for face in FACES:
        r = radiance(_directions(face, size), blur)[..., None]
        rgb = np.clip(r * np.asarray(_WARMTH), 0.0, 1.0)
        out[face] = (rgb * 255.0 + 0.5).astype(np.uint8)
    return out
