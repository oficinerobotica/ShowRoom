# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""The room that shiny parts reflect: six cube map faces made with numpy.

Four rooms are drawn here, nothing loaded from disk:

- ``Studio``: a light room with three soft boxes (left, right, above).
- ``Showroom``: a dark hall with long light strips, the look of a car
  showroom: black with sharp white lines in the surfaces.
- ``Loft``: a warm room with big windows (their frames show in a mirror),
  rows of lamps on the ceiling and a wooden floor.
- ``Sky``: outdoors, a blue sky with a soft sun and a grey ground.

``Your image`` reads a panorama of the user's: a Radiance HDR file
(``.hdr``, as the HDRI sites give them) or a picture (``.jpg``, ``.png``)
in the equirectangular layout (twice as wide as it is high).

The rooms are laid out in eye space, as the reflections read them: +y is
up on the screen and +z is behind the camera, which is what a face turned
to the viewer reflects.  The middle of a panorama is put there.

``blurred`` is the same room seen through a frosted surface: softer and
wider, for brushed and blasted metals.
"""
from __future__ import annotations

import os
from typing import Callable, Optional

import numpy as np

FACES = ('+x', '-x', '+y', '-y', '+z', '-z')
SIZE = 256                       # pixels on a side of each face
IMAGE_SIZE = 512                 # the same for the user's panorama
ENVIRONMENTS = ('Studio', 'Showroom', 'Loft', 'Sky', 'Your image')
DEFAULT = 'Studio'
IMAGE_FILTER = 'Panoramas (*.hdr *.jpg *.jpeg *.png)'

_EDGE = 10.0                     # how sharp the edges of a light are
_BLUR = 2.2                      # how much wider and softer when blurred
_PANORAMA_WIDTH = 1024           # a panorama is brought down to this width
_BLURRED_WIDTH = 96              # ... and to this for the blurred room


# ----------------------------------------------------------------- geometry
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


def _frame(centre: tuple) -> tuple:
    """(centre, side, up) unit vectors of a panel seen in ``centre``."""
    c = np.asarray(centre, float)
    c /= np.linalg.norm(c)
    helper = (0.0, 0.0, 1.0) if abs(c[1]) > 0.95 else (0.0, 1.0, 0.0)
    side = np.cross(helper, c)
    side /= np.linalg.norm(side)
    return c, side, np.cross(c, side)


def _panel(d: np.ndarray, centre: tuple, width: float, height: float,
           edge: float) -> tuple:
    """(mask 0..1, u, v) of a rectangle seen in ``centre``: ``u``, ``v``
    run -1..1 across it."""
    c, side, up = _frame(centre)
    u = (d @ side) / width
    v = (d @ up) / height
    facing = (d @ c) > 0.0
    inside = np.clip(1.0 - np.maximum(np.abs(u), np.abs(v)), 0.0, 1.0)
    return facing * np.clip(inside * edge, 0.0, 1.0), u, v


def _light(d: np.ndarray, centre: tuple, width: float, height: float,
           blur: float) -> np.ndarray:
    mask = _panel(d, centre, width * blur, height * blur, _EDGE / blur)[0]
    return mask / blur


def _bars(u: np.ndarray, count: int, thickness: float) -> np.ndarray:
    """1 on ``count`` evenly spaced thin bars along ``u`` (-1..1)."""
    t = (u * 0.5 + 0.5) * count
    distance = np.abs(t - np.round(t))
    return np.clip(1.0 - distance / thickness, 0.0, 1.0) ** 2


def _mix(a: np.ndarray, b: np.ndarray, t: np.ndarray) -> np.ndarray:
    t = t[..., None]
    return a * (1.0 - t) + b * t


def _colour(rgb: tuple, shape: tuple) -> np.ndarray:
    return np.broadcast_to(np.asarray(rgb, float), shape + (3,))


def _horizon(y: np.ndarray, width: float) -> np.ndarray:
    """0 below the horizon, 1 above it, a soft step ``width`` high."""
    return np.clip(y / width * 0.5 + 0.5, 0.0, 1.0)


# -------------------------------------------------------------------- rooms
def _studio(d: np.ndarray, blur: float) -> np.ndarray:
    y = d[..., 1]
    ceiling = 0.55 + 0.35 * np.clip(y, 0.0, 1.0) ** 0.7
    floor = 0.10 + 0.10 * np.clip(-y, 0.0, 1.0)
    t = _horizon(y, 0.06 * blur)
    light = floor * (1.0 - t) + ceiling * t
    for centre, width, height, power in (
            ((-0.7, 0.5, 0.6), 0.12, 0.45, 1.0),
            ((0.8, 0.45, 0.5), 0.08, 0.40, 0.8),
            ((0.0, 1.0, 0.25), 0.50, 0.10, 0.6)):
        light = light + power * _light(d, centre, width, height, blur)
    return light[..., None] * np.asarray((0.98, 1.0, 1.02))


# the rooms below are boxes around the model: walls at x and z = +-3,
# the ceiling 2 above and the floor 1 below
_WALL = 3.0
_CEILING = 2.0
_FLOOR = -1.0


def _room(d: np.ndarray) -> tuple:
    """(point, surface) where the directions ``d`` meet the room: surface
    0 / 1 the walls at +x / -x, 2 / 3 ceiling / floor, 4 / 5 the walls at
    +z (behind the camera) / -z."""
    with np.errstate(divide='ignore'):
        reach = np.stack((_WALL / np.abs(d[..., 0]),
                          np.where(d[..., 1] > 0.0, _CEILING, -_FLOOR)
                          / np.abs(d[..., 1]),
                          _WALL / np.abs(d[..., 2])), -1)
    axis = np.argmin(reach, -1)
    t = np.min(reach, -1)
    point = d * t[..., None]
    surface = axis * 2 + (np.take_along_axis(
        d, axis[..., None], -1)[..., 0] < 0.0)
    return point, surface


def _rect(a: np.ndarray, b: np.ndarray, centre: tuple, half: tuple,
          soft: float) -> np.ndarray:
    """1 inside a rectangle of the plane coordinates (a, b), soft edges."""
    across = np.clip((half[0] - np.abs(a - centre[0])) / soft + 0.5, 0, 1)
    along = np.clip((half[1] - np.abs(b - centre[1])) / soft + 0.5, 0, 1)
    return across * along


def _soft(blur: float) -> float:
    """How soft the edge of a light is, in room units."""
    return 0.015 + 0.25 * (blur - 1.0)


def _showroom(d: np.ndarray, blur: float) -> np.ndarray:
    point, surface = _room(d)
    x, y, z = point[..., 0], point[..., 1], point[..., 2]
    soft = _soft(blur)
    light = np.full(x.shape, 0.025) + 0.02 * np.clip(d[..., 1], 0.0, 1.0)
    ceiling = surface == 2
    for row in (-2.4, -1.2, 0.0, 1.2, 2.4):
        light = light + ceiling * 1.1 * _rect(x, z, (0.0, row), (2.4, 0.05),
                                              soft)
    walls = (surface == 0) | (surface == 1)
    for column in (-1.8, 0.0, 1.8):
        light = light + walls * 0.9 * _rect(z, y, (column, 0.6), (0.05, 1.0),
                                            soft)
    # the glossy black floor holds a blurred copy of the ceiling strips
    floor = surface == 3
    for row in (-2.4, -1.2, 0.0, 1.2, 2.4):
        light = light + floor * 0.12 * _rect(x, z, (0.0, row), (2.4, 0.15),
                                             soft + 0.2)
    return light[..., None] * np.asarray((0.96, 0.99, 1.04))


def _loft(d: np.ndarray, blur: float) -> np.ndarray:
    point, surface = _room(d)
    x, y, z = point[..., 0], point[..., 1], point[..., 2]
    shape = x.shape
    soft = _soft(blur)
    up = np.clip((y - _FLOOR) / (_CEILING - _FLOOR), 0.0, 1.0)
    rgb = _colour((0.58, 0.54, 0.48), shape) * (0.8 + 0.2 * up)[..., None]
    # a wooden floor in planks
    floor = surface == 3
    planks = 1.0 - 0.25 / blur ** 2 * _bars(x / _WALL, 24, 0.08)
    wood = _colour((0.40, 0.27, 0.16), shape) * planks[..., None]
    rgb = _mix(rgb, wood, floor.astype(float))
    ceiling = surface == 2
    rgb = _mix(rgb, _colour((0.78, 0.76, 0.72), shape),
               ceiling.astype(float))
    # big windows with frames: behind the camera and on the left
    sky = _colour((1.3, 1.32, 1.4), shape)
    frame = 0.02 + 0.12 * (blur - 1.0)
    for wall, a, b, columns in ((surface == 4, -x, y, 4),
                                (surface == 1, z, y, 3)):
        for start in (-2.4, 0.3):
            glass = wall * _rect(a, b, (start + 1.0, 0.55), (1.0, 1.25), soft)
            u = (a - start) / 2.0 * 2.0 - 1.0
            v = (b + 0.7) / 2.5 * 2.0 - 1.0
            bars = np.maximum(_bars(u, columns, frame * columns),
                              _bars(v, 3, frame * 3))
            glass = glass * (1.0 - 0.8 * bars / blur)
            rgb = _mix(rgb, sky, np.clip(glass, 0.0, 1.0))
    # two rows of lamps on the ceiling
    lamps = np.zeros(shape)
    for row in (-1.0, 1.0):
        for column in (-2.0, -0.7, 0.7, 2.0):
            lamps = lamps + ceiling * _rect(x, z, (row, column), (0.15, 0.15),
                                            soft)
    return rgb + (lamps / blur)[..., None] * np.asarray((1.0, 0.92, 0.8))


def _sky(d: np.ndarray, blur: float) -> np.ndarray:
    y = d[..., 1]
    shape = y.shape
    up = np.clip(y, 0.0, 1.0) ** 0.5
    sky = _mix(_colour((0.80, 0.88, 0.97), shape),
               _colour((0.28, 0.48, 0.85), shape), up)
    ground = _mix(_colour((0.42, 0.40, 0.36), shape),
                  _colour((0.22, 0.21, 0.19), shape),
                  np.clip(-y, 0.0, 1.0) ** 0.5)
    rgb = _mix(ground, sky, _horizon(y, 0.03 * blur))
    sun = np.asarray((0.45, 0.55, 0.70))
    sun /= np.linalg.norm(sun)
    cosine = np.clip(d @ sun, 0.0, 1.0)
    disc = np.clip((cosine - (1.0 - 0.0008 * blur ** 2)) * 4000.0 / blur ** 2,
                   0.0, 1.0)
    glow = 0.35 * cosine ** (60.0 / blur) + 0.15 * cosine ** 6
    return rgb + (disc / blur + glow)[..., None] * np.asarray((1.0, 0.95, 0.85))


_ROOMS: dict = {'Studio': _studio, 'Showroom': _showroom, 'Loft': _loft,
                'Sky': _sky}


def radiance(d: np.ndarray, blur: float = 1.0,
             environment: str = DEFAULT) -> np.ndarray:
    """RGB brightness (0..1) of a room in the directions ``d`` (..., 3)."""
    room = _ROOMS.get(environment, _studio)
    return np.clip(room(d, blur), 0.0, 1.0)


# ---------------------------------------------------------------- panoramas
def _read_hdr(path: str) -> np.ndarray:
    """Linear RGB float32 (rows from the top) of a Radiance ``.hdr``."""
    with open(path, 'rb') as stream:
        data = stream.read()
    if not data.startswith((b'#?RADIANCE', b'#?RGBE')):
        raise ValueError('not a Radiance HDR file')
    end = data.find(b'\n\n')
    if end < 0:
        raise ValueError('no end of header')
    header = data[:end].decode('ascii', 'replace')
    if 'FORMAT' in header and '32-bit_rle_rgbe' not in header:
        raise ValueError('only RGBE files are read (not XYZE)')
    line_end = data.find(b'\n', end + 2)
    size = data[end + 2:line_end].decode('ascii').split()
    if len(size) != 4 or size[0] != '-Y' or size[2] != '+X':
        raise ValueError('unusual orientation %s' % ' '.join(size))
    height, width = int(size[1]), int(size[3])
    pixels = np.empty((height, 4, width), np.uint8)
    position = line_end + 1
    flat = 4 * width * height
    if (width < 8 or width > 0x7fff or data[position] != 2
            or data[position + 1] != 2):
        raw = np.frombuffer(data, np.uint8, flat, position)
        pixels = raw.reshape(height, width, 4).transpose(0, 2, 1)
    else:
        for row in range(height):
            if data[position] != 2 or data[position + 1] != 2:
                raise ValueError('broken scanline %d' % row)
            position += 4
            for channel in range(4):
                out = pixels[row, channel]
                x = 0
                while x < width:
                    count = data[position]
                    if count > 128:
                        count -= 128
                        out[x:x + count] = data[position + 1]
                        position += 2
                    else:
                        out[x:x + count] = np.frombuffer(
                            data, np.uint8, count, position + 1)
                        position += 1 + count
                    x += count
    rgbe = pixels.transpose(0, 2, 1).astype(np.float32)
    scale = np.where(rgbe[..., 3] > 0,
                     np.ldexp(1.0, rgbe[..., 3].astype(np.int32) - 136),
                     0.0).astype(np.float32)
    return rgbe[..., :3] * scale[..., None]


def _tone_map(linear: np.ndarray) -> np.ndarray:
    """A HDR panorama brought to screen values: a mean grey for the
    average light, bright lamps and sun kept bright, not white walls."""
    luminance = linear @ np.asarray((0.2126, 0.7152, 0.0722), np.float32)
    key = float(np.exp(np.mean(np.log(luminance + 1e-4))))
    scaled = linear * (0.45 / max(key, 1e-6))
    mapped = scaled * (1.0 + scaled / 4.0) / (1.0 + scaled)
    return np.clip(mapped, 0.0, 1.0) ** (1.0 / 2.2)


def _read_picture(path: str) -> np.ndarray:
    """Screen RGB 0..1 (rows from the top) of a ``.jpg`` / ``.png``."""
    from PySide import QtGui
    image = QtGui.QImage(path)
    if image.isNull():
        raise ValueError('the picture cannot be read')
    image = image.convertToFormat(QtGui.QImage.Format_RGB888)
    width, height, stride = (image.width(), image.height(),
                             image.bytesPerLine())
    buffer = image.constBits()
    raw = np.frombuffer(buffer, np.uint8, stride * height)
    rows = raw.reshape(height, stride)[:, :width * 3]
    return rows.reshape(height, width, 3).astype(np.float32) / 255.0


def _shrink(picture: np.ndarray, width: int) -> np.ndarray:
    """``picture`` averaged down to about ``width`` columns."""
    step = max(1, picture.shape[1] // width)
    height = picture.shape[0] // step * step
    columns = picture.shape[1] // step * step
    cut = picture[:height, :columns]
    return cut.reshape(height // step, step, columns // step, step,
                       3).mean(axis=(1, 3))


def _soften(picture: np.ndarray, passes: int = 3) -> np.ndarray:
    """A few box blurs: round the panorama on the sides, clamp at the
    poles."""
    out = picture
    for _ in range(passes):
        out = (np.roll(out, 1, 1) + out + np.roll(out, -1, 1)) / 3.0
        padded = np.concatenate((out[:1], out, out[-1:]))
        out = (padded[:-2] + padded[1:-1] + padded[2:]) / 3.0
    return out


def read_panorama(path: str) -> tuple:
    """(sharp, blurred) screen RGB panoramas of the file at ``path``."""
    if path.lower().endswith('.hdr'):
        picture = _tone_map(_read_hdr(path))
    else:
        picture = _read_picture(path)
    sharp = _shrink(picture, _PANORAMA_WIDTH)
    blurred = _soften(_shrink(picture, _BLURRED_WIDTH))
    return sharp.astype(np.float32), blurred.astype(np.float32)


def _sample(panorama: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Bilinear look-up of an equirectangular panorama in directions ``d``.

    The middle of the picture is +z (what is behind the camera)."""
    height, width = panorama.shape[:2]
    longitude = np.arctan2(-d[..., 0], d[..., 2])
    latitude = np.arcsin(np.clip(d[..., 1], -1.0, 1.0))
    x = (0.5 + longitude / (2.0 * np.pi)) * width - 0.5
    y = (0.5 - latitude / np.pi) * height - 0.5
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]
    xa, xb = x0 % width, (x0 + 1) % width
    ya = np.clip(y0, 0, height - 1)
    yb = np.clip(y0 + 1, 0, height - 1)
    top = panorama[ya, xa] * (1.0 - fx) + panorama[ya, xb] * fx
    bottom = panorama[yb, xa] * (1.0 - fx) + panorama[yb, xb] * fx
    return top * (1.0 - fy) + bottom * fy


# -------------------------------------------------------------------- faces
def _to_bytes(rgb: np.ndarray) -> np.ndarray:
    return (np.clip(rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def _make(colour: Callable[[np.ndarray], np.ndarray], size: int) -> dict:
    return {face: _to_bytes(colour(_directions(face, size)))
            for face in FACES}


def faces(blurred: bool = False, size: int = SIZE,
          environment: str = DEFAULT,
          panorama: Optional[np.ndarray] = None) -> dict:
    """{face: RGB uint8 array (size, size, 3)}, rows from the top.

    With ``panorama`` (from ``read_panorama``) that picture is used and
    ``environment`` is not."""
    if panorama is not None:
        return _make(lambda d: _sample(panorama, d), size)
    blur = _BLUR if blurred else 1.0
    return _make(lambda d: radiance(d, blur, environment), size)


def image_faces(path: str) -> tuple:
    """(sharp, blurred) faces of the user's panorama at ``path``."""
    if not os.path.isfile(path):
        raise ValueError('no file %s' % path)
    sharp, blurred = read_panorama(path)
    ratio = sharp.shape[1] / max(1, sharp.shape[0])
    if abs(ratio - 2.0) > 0.25:
        try:
            import FreeCAD
            FreeCAD.Console.PrintWarning(
                'ShowRoom: %s is %.2f:1, a panorama is 2:1 (equirectangular);'
                ' it is stretched\n' % (os.path.basename(path), ratio))
        except ImportError:
            pass
    return (faces(size=IMAGE_SIZE, panorama=sharp),
            faces(size=SIZE // 2, panorama=blurred))
