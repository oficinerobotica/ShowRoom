# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Relief maps (normal maps) for textures: naming, reading and making them.

A texture ``Stone.jpg`` gets its relief from a file next to it named
``Stone_normal.png`` (or ``_nrm``, ``_nor``, ``_bump``, ``_height``, ``_disp``,
with ``_`` ``-`` or a space).  Texture packs often call the colour image
``Stone_diff`` / ``_color`` / ``_albedo`` / ``_basecolor``: that part of the
name is ignored when pairing.

A relief file can be a *normal map* (bluish, OpenGL convention: green points
up in the image) or a *height map* (grey, white is high); a height map is
turned into a normal map here.

Arrays are numpy, rows from the top of the image.  Only numpy is needed, so
the tools in ``tools/`` use this module outside FreeCAD too.
"""
import os
import re

import numpy as np

RELIEF_SUFFIXES = ('normal', 'normals', 'nrm', 'nor', 'norm', 'nor_gl', 'normal_gl', 'bump',
                   'height', 'disp', 'displacement')
COLOR_SUFFIXES = ('diff', 'diffuse', 'color', 'colour', 'col', 'albedo', 'basecolor',
                  'base_color')
_SEP = r'[ _\-]'
_RELIEF_RE = re.compile(r'(?i)^(.*?)' + _SEP + '(' + '|'.join(
    re.escape(s) for s in sorted(RELIEF_SUFFIXES, key=len, reverse=True)) + r')$')
_COLOR_RE = re.compile(r'(?i)^(.*?)' + _SEP + '(' + '|'.join(
    re.escape(s) for s in sorted(COLOR_SUFFIXES, key=len, reverse=True)) + r')$')
_SIZE_RE = re.compile(r'(?i)' + _SEP + r'\d+k$')        # Poly Haven style: brick_diff_2k
IMAGE_EXT = ('.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff', '.webp')


# ------------------------------------------------------------------- naming
def _stem(name):
    return _SIZE_RE.sub('', os.path.splitext(os.path.basename(name))[0])


def is_relief_map(path):
    """True for a file named like a relief map (it is not shown as a texture)."""
    return bool(_RELIEF_RE.match(_stem(path)))


def _base(stem):
    match = _COLOR_RE.match(stem)
    return (match.group(1) if match else stem).lower()


def relief_for(image_path):
    """The relief map that goes with ``image_path``, or ''."""
    folder = os.path.dirname(image_path)
    base = _base(_stem(image_path))
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return ''
    found = {}
    for name in names:
        if os.path.splitext(name)[1].lower() not in IMAGE_EXT:
            continue
        match = _RELIEF_RE.match(_stem(name))
        if match and match.group(1).lower() == base:
            found[match.group(2).lower()] = os.path.join(folder, name)
    for suffix in RELIEF_SUFFIXES:          # normal maps first, height maps after
        if suffix in found:
            return found[suffix]
    return ''


# ------------------------------------------------------------------- maps
def _blur(a, radius):
    """Gaussian blur that wraps around the border (the images tile)."""
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.fftfreq(a.shape[1])[None, :]
    g = np.exp(-2.0 * (np.pi * radius) ** 2 * (fx ** 2 + fy ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def looks_like_height(rgb):
    """A grey image is a height map; a normal map is bluish (blue high, red/green around mid)."""
    rgb = np.asarray(rgb, dtype=np.float64)
    spread = np.abs(rgb[..., 0] - rgb[..., 2]).mean() + np.abs(rgb[..., 1] - rgb[..., 2]).mean()
    return spread < 6.0


def normal_from_height(height, strength=1.0):
    """Normal map (uint8 RGB, OpenGL convention) of a height field (rows from the top).

    ``strength`` is the slope given by one unit of height per pixel."""
    h = np.asarray(height, dtype=np.float64)
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5 * strength
    up = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) * 0.5 * strength     # towards the top of the image
    n = np.dstack([-dx, -up, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return np.clip((n * 0.5 + 0.5) * 255.0 + 0.5, 0, 255).astype(np.uint8)


def height_from_photo(rgb):
    """A plausible height field from a photo: light stones stand out of darker joints.

    Good for stone, brick, tiles, concrete; the result is about -1..1."""
    rgb = np.asarray(rgb, dtype=np.float64)
    lum = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    size = max(lum.shape) / 2048.0                  # feature sizes for a 2048 px image
    shapes = _blur(lum, 2.0 * size) - _blur(lum, 40.0 * size)       # stones and joints
    detail = _blur(lum, 0.8 * size) - _blur(lum, 4.0 * size)        # the grain of the surface
    h = shapes / (shapes.std() + 1e-9) + 0.35 * detail / (detail.std() + 1e-9)
    return h / (np.abs(h).max() + 1e-9)


def scaled_normals(rgb, factor):
    """Make the relief of a normal map stronger (factor > 1) or flatter (< 1)."""
    n = np.asarray(rgb, dtype=np.float64)[..., :3] / 255.0 * 2.0 - 1.0
    n[..., 0] *= factor
    n[..., 1] *= factor
    n[..., 2] = np.maximum(n[..., 2], 1e-3)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return np.clip((n * 0.5 + 0.5) * 255.0 + 0.5, 0, 255).astype(np.uint8)


def relief_normals(rgb, factor=1.0):
    """Normal map from a relief file: a normal map as it is, a height map converted."""
    rgb = np.asarray(rgb)[..., :3]
    if looks_like_height(rgb):
        h = rgb.astype(np.float64).mean(axis=2) / 255.0
        return normal_from_height(h, 6.0 * factor)
    return scaled_normals(rgb, factor) if abs(factor - 1.0) > 1e-6 else rgb.astype(np.uint8)


LIGHT = np.array([-0.45, 0.55, 0.70])           # from the top left of the image (y up)
LIGHT = LIGHT / np.linalg.norm(LIGHT)


def _resize(a, h, w):
    """Bilinear resize that wraps around the border (the images tile)."""
    sh, sw = a.shape[:2]
    y = (np.arange(h) + 0.5) * sh / h - 0.5
    x = (np.arange(w) + 0.5) * sw / w - 0.5
    y0, x0 = np.floor(y).astype(int), np.floor(x).astype(int)
    fy, fx = (y - y0)[:, None, None], (x - x0)[None, :, None]
    y0, y1 = y0 % sh, (y0 + 1) % sh
    x0, x1 = x0 % sw, (x0 + 1) % sw
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bottom = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return top * (1 - fy) + bottom * fy


def shade_with_relief(rgb, normals, amount=1.0):
    """The image lit by its relief, from the top left, with the same mean brightness.

    ``normals`` may have another size than ``rgb``: it is resampled.
    ``amount`` 0 is flat, 1 the map as it is, 2 twice as steep."""
    rgb = np.asarray(rgb, dtype=np.float64)
    h, w = rgb.shape[:2]
    n = np.asarray(normals)[..., :3].astype(np.float64) / 255.0 * 2.0 - 1.0
    if n.shape[:2] != (h, w):
        n = _resize(n, h, w)            # relief maps may be stored smaller than the image
    n[..., 0] *= amount
    n[..., 1] *= amount
    n[..., 2] = np.maximum(n[..., 2], 1e-3)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    lit = np.clip((n * LIGHT).sum(axis=2), 0.0, 1.0) / LIGHT[2]
    lit = np.clip(lit / max(lit.mean(), 1e-3), 0.25, 1.6)    # the image keeps its brightness
    return np.clip(rgb * lit[..., None] + 0.5, 0, 255).astype(np.uint8)
