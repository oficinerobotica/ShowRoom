# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Image textures on objects, shown in the 3D view.

An object gets three properties: ``TextureImageRef`` (where the picture is,
see ``texture_store``), ``TextureScale`` (size of one repetition) and
``TextureRotation``.  The picture is laid on the object with a *box
projection*: every triangle is textured from the axis it faces most, in real
millimetres.  No unwrapping is needed and nothing stretches, which suits
materials -- wood, brushed metal, concrete; on round shapes a seam shows where
the projection changes side.  A group of faces can instead stretch one image
over each of its faces, not repeated (a label, a photo: see ``texture_faces``).

How it is drawn
---------------
FreeCAD's own face node sends no texture coordinates, so a textured copy of
the faces is drawn on top of them: a node added to the object's view provider,
built from the very same triangles (identical vertices give identical depth,
so the copy covers the original exactly, without flicker, and the edges stay
on top).  Explicit texture coordinates also work with the shadow shader.

The textured copy cannot be picked: selection goes through to the real faces.
A PartDesign Body is textured through its Tip, following it as it changes.

Relief
------
A texture can come with a relief map (a normal map, or a height map turned
into one), found next to the image by its name -- ``Stone_normal.png`` for
``Stone.jpg``, see ``relief_maps``.  It is stored like the image
(``TextureReliefRef``), made stronger or
flatter by ``TextureReliefStrength`` (percent).  The relief is baked into the
image (shaded from the top left of the picture): Coin's ``SoBumpMap`` is drawn
by FreeCAD as a plain image and the shadow shader ignores it.
"""
import os

import FreeCAD
from pivy import coin

from Utils import view_utils

NODE_NAME = 'DisplayToolsTexture'
PROPERTIES = ('TextureImageRef', 'TextureScale', 'TextureRotation', 'TextureSource',
              'TextureReliefRef', 'TextureReliefSource', 'TextureReliefStrength',
              'TextureImage')       # older documents kept the image itself
SHADED_MODES = ('Flat Lines', 'Shaded')
MAX_TRIANGLES = 400000
# image quality (Coin's SoComplexity.textureQuality) and the largest side an image keeps,
# both ShowRoom preferences, shown in the Advanced section of the Appearance panel
QUALITY = {'Low': 0.3, 'Medium': 0.5, 'High': 1.0}
MAX_SIZES = ['1024', '2048', '4096', '8192', 'Original']
DELAY_MS = 80

_pending = set()
_textured_docs = set()
_timer = None
_bridge = None
_app_observer = None
_selection_observer = None


# ------------------------------------------------------------------ public API
def _stored(obj, ref_name, legacy_name=None):
    """Image file of a reference property, or of the copy older documents kept."""
    from SceneFX import texture_store
    ref = getattr(obj, ref_name, '') or ''
    if ref:
        return texture_store.path_of(obj.Document, ref)
    path = getattr(obj, legacy_name, '') or '' if legacy_name else ''
    return path if path and os.path.isfile(path) else ''


def image_of(obj):
    """Path of the texture image of ``obj``, or '' if it has none."""
    try:
        # an empty TextureSource marks a texture taken away in the Appearance panel
        if 'TextureSource' in obj.PropertiesList and not obj.TextureSource:
            return ''
        return _stored(obj, 'TextureImageRef', 'TextureImage')
    except Exception:
        return ''


def has_texture_properties(obj):
    return any(n in obj.PropertiesList for n in ('TextureImageRef', 'TextureImage'))


def relief_of(obj):
    """Path of the relief map of ``obj``, or '' if it has none (or no texture)."""
    if not image_of(obj):
        return ''
    try:
        if 'TextureReliefSource' in obj.PropertiesList and not obj.TextureReliefSource:
            return ''
        return _stored(obj, 'TextureReliefRef')
    except Exception:
        return ''


def relief_strength(obj):
    value = getattr(obj, 'TextureReliefStrength', 100.0)
    return max(0.0, float(getattr(value, 'Value', value)))


def _set_relief(obj, relief_path):
    """Give ``obj`` the relief map found next to its image, or mark it as having none."""
    if not relief_path:
        if 'TextureReliefSource' in obj.PropertiesList:
            obj.TextureReliefSource = ''
        return
    from SceneFX import texture_store
    pl = obj.PropertiesList
    if 'TextureReliefRef' not in pl:
        obj.addProperty("App::PropertyString", "TextureReliefRef", "Texture",
                        "Where the relief map is (see the ShowRoom textures object)")
        obj.setEditorMode('TextureReliefRef', 2)
    if 'TextureReliefStrength' not in pl:
        obj.addProperty("App::PropertyFloat", "TextureReliefStrength", "Texture",
                        "Strength of the relief in percent (0 = flat, 100 = as the map is)")
        obj.TextureReliefStrength = 100.0
    if 'TextureReliefSource' not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", "TextureReliefSource", "Texture",
                        "Name of the relief map the relief was made from")
        obj.setEditorMode('TextureReliefSource', 2)
    obj.TextureReliefRef = texture_store.ref_for(obj.Document, relief_path, relief=True)
    obj.TextureReliefSource = os.path.basename(relief_path)


def generate_relief(obj):
    """Guess a relief map from the texture image of ``obj`` (light parts stand out) and give it.

    Suits stone, brick, tiles, concrete, wood.  The map is kept in the document only."""
    import tempfile
    import numpy as np
    from PySide import QtGui
    from SceneFX import relief_maps
    path = image_of(obj)
    image = QtGui.QImage(path) if path else QtGui.QImage()
    if image.isNull():
        return False
    rgb = _pixels(image, QtGui.QImage.Format_RGBA8888)[..., :3]
    normals = relief_maps.normal_from_height(relief_maps.height_from_photo(rgb), 4.0)
    h, w = normals.shape[:2]
    data = np.ascontiguousarray(normals).tobytes()
    out = QtGui.QImage(data, w, h, w * 3, QtGui.QImage.Format_RGB888).copy()
    stem = os.path.splitext(getattr(obj, 'TextureSource', '') or os.path.basename(path))[0]
    target = os.path.join(tempfile.gettempdir(), (stem or 'texture') + '_normal.png')
    if not out.save(target):
        FreeCAD.Console.PrintWarning('ShowRoom: could not write %s\n' % target)
        return False
    _set_relief(obj, target)
    schedule(obj.Document)
    return True


def apply(obj, image_path, scale=None, rotation=None):
    """Give ``obj`` a texture (or replace the one it has)."""
    from SceneFX import texture_store
    texture_store.migrate(obj)
    pl = obj.PropertiesList
    if 'TextureImageRef' not in pl:
        obj.addProperty("App::PropertyString", "TextureImageRef", "Texture",
                        "Where the image is: stock:NAME (comes with ShowRoom) or lib:NAME "
                        "(kept once in the document, in the ShowRoom textures object)")
        obj.setEditorMode('TextureImageRef', 2)
    if 'TextureScale' not in pl:
        obj.addProperty("App::PropertyLength", "TextureScale", "Texture",
                        "Size of one repetition of the image")
        from Utils import prefs
        fixed = prefs.get('DefTileSize')
        obj.TextureScale = scale if scale else (fixed if fixed > 0 else default_scale(obj))
    elif scale:
        obj.TextureScale = scale
    if 'TextureRotation' not in pl:
        obj.addProperty("App::PropertyAngle", "TextureRotation", "Texture",
                        "Rotation of the image on the faces")
    if rotation is not None:
        obj.TextureRotation = rotation
    if 'TextureSource' not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", "TextureSource", "Texture",
                        "Name of the image the texture was made from")
        obj.setEditorMode('TextureSource', 2)       # bookkeeping: not shown
    obj.TextureImageRef = texture_store.ref_for(obj.Document, image_path)
    # the copy kept in the document may be renamed: remember where the image came from
    obj.TextureSource = os.path.basename(image_path)
    from SceneFX import relief_maps
    _set_relief(obj, relief_maps.relief_for(image_path))
    schedule(obj.Document)


def remove(obj):
    for name in PROPERTIES:
        if name in obj.PropertiesList:
            obj.removeProperty(name)
    schedule(obj.Document)


def default_scale(obj):
    """Half the size of the object, rounded to a tidy number."""
    try:
        size = obj.Shape.BoundBox.DiagonalLength / 2.0
    except Exception:
        size = 0.0
    if size <= 0 or size > 1e6:
        return 50.0
    return float('%.1g' % size)


def texture_owner(obj):
    """The object the texture properties belong on: the Body for a PartDesign feature."""
    try:
        for parent in obj.InList:
            if parent.isDerivedFrom('PartDesign::Body') and obj in parent.Group:
                return parent
    except Exception:
        pass
    return obj


# -------------------------------------------------------------------- geometry
def _source(obj):
    """The object whose faces show ``obj``: a Body is drawn by its Tip."""
    for _ in range(8):
        tip = getattr(obj, 'Tip', None)
        if tip is None or not hasattr(tip, 'ViewObject'):
            break
        obj = tip
    return obj


def _find_type(root, type_name):
    node_type = coin.SoType.fromName(type_name)
    if node_type.isBad():
        return None
    search = coin.SoSearchAction()
    search.setType(node_type)
    search.setInterest(coin.SoSearchAction.FIRST)
    search.setSearchingAll(True)
    search.apply(root)
    path = search.getPath()
    return path.getTail() if path is not None else None


def _face_nodes(root):
    """(coordinates, normals, face set) the view provider draws its faces from."""
    faces = _find_type(root, 'SoBrepFaceSet')
    coords = view_utils.find_child_of_type(root, 'Coordinate3')
    if faces is None or coords is None:
        return None
    return coords, _find_type(root, 'SoNormal'), faces


def _corners(faces):
    """(a, b, c) of each triangle of the face set, in order (a polygon with more
    corners counts as its first triangle)."""
    index = faces.coordIndex.getValues(0)
    out = []
    i, n = 0, len(index)
    while i + 2 < n:
        a, b, c = index[i], index[i + 1], index[i + 2]
        if a < 0 or b < 0 or c < 0:
            i += 1
            continue
        i += 3
        while i < n and index[i] >= 0:      # polygon with more corners: skip the rest
            i += 1
        i += 1                              # the -1 that ends the face
        out.append((a, b, c))
    return out


class _Lazy:
    """``values[i].getValue()`` of a Coin list, read only for the indices asked for."""

    def __init__(self, values):
        self.values, self.read = values, {}

    def __getitem__(self, i):
        v = self.read.get(i)
        if v is None:
            v = self.read[i] = self.values[i].getValue()
        return v


def _triangles(coords, normals, faces, wanted=None):
    """Unshared triangle vertices with box-projected texture coordinates (in mm).

    ``wanted``: only the triangles of these (first, end) ranges, in this order (a
    stretched image needs a few faces, not the whole object)."""
    raw = coords.point.getValues(0)
    corners = _corners(faces)
    if wanted is None:
        if len(corners) > MAX_TRIANGLES:
            FreeCAD.Console.PrintWarning(
                "ShowRoom: object too detailed, texture limited to %d triangles.\n"
                % MAX_TRIANGLES)
            corners = corners[:MAX_TRIANGLES]
        points = [p.getValue() for p in raw]
    else:
        corners = [corners[t] for first, last in wanted
                   for t in range(first, min(last, len(corners)))]
        points = _Lazy(raw)
    vectors = None
    if normals is not None and normals.vector.getNum() == len(raw):
        vectors = normals.vector.getValues(0)
        vectors = [v.getValue() for v in vectors] if wanted is None else _Lazy(vectors)

    out_points, out_normals, out_uv = [], [], []
    for a, b, c in corners:
        pa, pb, pc = points[a], points[b], points[c]
        ux, uy, uz = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
        vx, vy, vz = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ax, ay, az = abs(nx), abs(ny), abs(nz)
        if vectors is not None:
            # side taken from the surface normal: steadier than the triangle's on curved faces
            sx, sy, sz = vectors[a]
            if (sx * nx + sy * ny + sz * nz) < 0:
                nx, ny, nz = -nx, -ny, -nz
        for corner in (a, b, c):
            x, y, z = points[corner]
            if ax >= ay and ax >= az:
                uv = (y if nx >= 0 else -y, z)
            elif ay >= az:
                uv = (-x if ny >= 0 else x, z)
            else:
                uv = (x if nz >= 0 else -x, y)
            out_points.append((x, y, z))
            out_uv.append(uv)
            if vectors is not None:
                out_normals.append(vectors[corner])
        if vectors is None:
            length = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
            out_normals += [(nx / length, ny / length, nz / length)] * 3
    return out_points, out_normals, out_uv, len(corners)


# ----------------------------------------------------------------------- nodes
def _named(node, suffix):
    node.setName(NODE_NAME + suffix)
    return node


def _build():
    root = _named(coin.SoSeparator(), '')
    root.addChild(_named(coin.SoInfo(), 'Info'))
    switch = _named(coin.SoSwitch(), 'Switch')
    root.addChild(switch)
    body = coin.SoSeparator()
    switch.addChild(body)

    pick = coin.SoPickStyle()
    pick.style = coin.SoPickStyle.UNPICKABLE        # selection goes to the real faces
    body.addChild(pick)
    body.addChild(_named(coin.SoPolygonOffset(), 'Offset'))
    hints = coin.SoShapeHints()
    hints.vertexOrdering = coin.SoShapeHints.COUNTERCLOCKWISE
    hints.shapeType = coin.SoShapeHints.UNKNOWN_SHAPE_TYPE      # lit on both sides
    body.addChild(hints)
    style = coin.SoDrawStyle()
    style.style = coin.SoDrawStyle.FILLED
    body.addChild(style)
    material = coin.SoMaterial()
    material.diffuseColor = (1, 1, 1)               # the image gives the color
    material.ambientColor = (0.25, 0.25, 0.25)
    material.specularColor = (0.08, 0.08, 0.08)
    body.addChild(material)
    binding = coin.SoMaterialBinding()
    binding.value = coin.SoMaterialBinding.OVERALL
    body.addChild(binding)
    body.addChild(_named(coin.SoCoordinate3(), 'Points'))
    body.addChild(_named(coin.SoNormal(), 'Normals'))
    normal_binding = coin.SoNormalBinding()
    normal_binding.value = coin.SoNormalBinding.PER_VERTEX
    body.addChild(normal_binding)

    # texture coordinates of every triangle; each layer below draws some faces
    # (the object's texture, then each group of faces with its own image)
    body.addChild(_named(coin.SoTextureCoordinate2(), 'UV'))
    # Coin's default texture quality (0.5) can shrink large images and filter them
    # roughly: labels and photos look pixelated.  "High" (1.0) keeps every pixel and
    # smooths the image with mipmaps when seen from far away.
    quality = _named(coin.SoComplexity(), 'Quality')
    quality.textureQuality = 1.0
    body.addChild(quality)
    body.addChild(_named(coin.SoGroup(), 'Layers'))

    # Selected and preselected faces, drawn over the image in FreeCAD's
    # highlight colors.  They reuse the points above (same depth again), each
    # face being a run of triangles picked with SoFaceSet.startIndex.
    for suffix in ('Selected', 'Preselected'):      # the hovered face is drawn last
        highlight = coin.SoSeparator()
        highlight.addChild(_named(coin.SoMaterial(), suffix + 'Color'))
        # in front of the images, also of the stretched ones (see _set_offsets)
        highlight.addChild(_named(coin.SoPolygonOffset(), suffix + 'Offset'))
        highlight.addChild(_named(coin.SoGroup(), suffix))
        body.addChild(highlight)
    return root


def _part(root, suffix):
    search = coin.SoSearchAction()
    search.setName(coin.SbName(NODE_NAME + suffix))
    search.setInterest(coin.SoSearchAction.FIRST)
    search.setSearchingAll(True)
    search.apply(root)
    path = search.getPath()
    return path.getTail() if path is not None else None


def _set_geometry(root, nodes):
    points, normals, uv, count = _triangles(*nodes)
    for suffix, field, values in (('Points', 'point', points), ('Normals', 'vector', normals),
                                  ('UV', 'point', uv)):
        target = getattr(_part(root, suffix), field)
        target.setNum(0)
        if values:
            target.setValues(0, len(values), values)


def _triangle_count(root):
    return _part(root, 'Points').point.getNum() // 3


def _face_starts(source):
    """First triangle of each face of ``source`` (and the total at the end)."""
    starts = [0]
    faces = _find_type(source.ViewObject.RootNode, 'SoBrepFaceSet')
    field = faces.getField('partIndex') if faces is not None else None
    if field is not None:
        for count in coin.cast(field, 'SoMFInt32').getValues(0):
            starts.append(starts[-1] + count)
    return starts


def _layers(source, owner):
    """What to draw: list of (faces, image, relief, strength, scale, rotation, fit).

    ``fit`` is False for repeated tiles, else (width, height, across, up) of the
    stretched image on each face, in mm (see ``_fit_geometry``).

    ``faces`` is None for "every face not in a group"."""
    from SceneFX import texture_faces
    out = []
    taken = set()
    for g in texture_faces.groups(owner):
        faces = [f for f in g['faces'] if f not in taken]
        taken.update(faces)
        if faces:
            out.append((tuple(faces), g['image'], g['relief'],
                        g['strength'] if g['relief'] else 0.0, g['scale'], g['rotation'],
                        (g['fit_w'], g['fit_h'], g['fit_x'], g['fit_y']) if g['fit'] else False))
    image = image_of(owner)
    if image:
        relief = relief_of(owner)
        scale = getattr(owner, 'TextureScale', 50.0)
        angle = getattr(owner, 'TextureRotation', 0.0)
        out.insert(0, (None if taken else (), image, relief,
                       relief_strength(owner) if relief else 0.0,
                       max(float(getattr(scale, 'Value', scale)), 1e-6),
                       float(getattr(angle, 'Value', angle)), False))
    return out, taken


def _layer_ranges(faces, taken, starts, total):
    """[(face number, first triangle, end)] of ``faces`` (() = all, None = all but ``taken``);
    face number 0 when the faces are not known one by one."""
    if faces == () or (faces is None and not taken) or len(starts) < 2:
        return [(0, 0, total)] if faces is None or faces == () else []
    wanted = range(1, len(starts)) if faces is None else \
        [int(f[4:]) for f in faces if f[4:].isdigit()]
    ranges = []
    for face in wanted:
        if faces is None and ('Face%d' % face) in taken:
            continue
        if 1 <= face < len(starts):
            first, last = min(starts[face - 1], total), min(starts[face], total)
            if last > first:
                ranges.append((face, first, last))
    return ranges


def _triangle_index(ranges):
    """coordIndex of the triangles of ``ranges`` (see ``_layer_ranges``)."""
    index = []
    for _face, first, last in ranges:
        for t in range(first, last):
            v = 3 * t
            index += (v, v + 1, v + 2, -1)
    return index


def _fit_geometry(source, ranges, place=(0.0, 0.0, 0.0, 0.0), angle=0.0, aspect=1.0):
    """Triangles (points, normals, texture coordinates) that show the image once on
    each face of ``ranges``, cut where the image ends.

    Flat faces keep the box projection (the image stands the same way as the
    tiles).  Curved faces use the surface's own directions, so that a picture
    goes round a cylinder like a label; they are measured in mm along the surface.

    ``place``: width and height of the image in mm (width 0: the width of the face;
    height 0: from ``aspect``, the image's height / width, or the height of the face
    when the width is 0 too), and where its middle is, in mm across and up from the
    middle of the face; ``angle`` turns it (degrees) around its middle.  The
    triangles are cut along the edges of the image, so that around it the face
    shows, and at the edges of the face.

    The triangles the image covers whole come first, with the very points of the
    face (same depth: no flicker); the number of their corners is returned last.
    The cut ones follow; they are drawn a little in front (see _set_offsets)."""
    import math
    width, height, across, up = (float(v) for v in place)
    cos_a, sin_a = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    # the same triangles as the textured copy, worked out again in Python: pivy
    # cannot read a texture coordinate list (SoMFVec2f) back from Coin
    nodes = _face_nodes(source.ViewObject.RootNode)
    if nodes is None:
        return [], [], [], 0
    # only the triangles of these faces (not the whole object)
    points, normals, box, _count = _triangles(*nodes, wanted=[(f, l) for _n, f, l in ranges])
    try:
        shape = source.Shape                # not copied: only its curved faces are read
        placement = shape.Placement         # the view draws the shape in its own axes
    except Exception:
        shape = None
    whole, cut = [], []
    hi = 0
    for face, first, last in ranges:
        lo, hi = hi, hi + 3 * (last - first)
        if hi <= lo:
            continue
        values = None
        part = None
        if shape is not None and face >= 1:
            try:
                part = shape.getElement('Face%d' % face)
            except Exception:
                try:
                    part = shape.Faces[face - 1]
                except Exception:
                    part = None
        if part is not None and not _planar(part):
            located = [placement.multVec(FreeCAD.Vector(*p)) for p in points[lo:hi]]
            values = _surface_uv(part, located)
            if values is not None:
                su, sv = _mm_scales(part)
                values = [(u * su, v * sv) for u, v in values]
        if values is None:
            values = box[lo:hi]                 # already in mm
        us, vs = [u for u, _v in values], [v for _u, v in values]
        face_w, face_h = (max(us) - min(us)) or 1.0, (max(vs) - min(vs)) or 1.0
        # middle of the image, in mm, and its size
        cu = (max(us) + min(us)) / 2.0 + across
        cv = (max(vs) + min(vs)) / 2.0 + up
        w = width if width > 0 else face_w
        h = height if height > 0 else (w * aspect if width > 0 else face_h)
        uv = []
        for u, v in values:
            dx, dy = u - cu, v - cv
            # turned around its middle, in mm (so a turned label keeps its shape)
            x, y = cos_a * dx - sin_a * dy, sin_a * dx + cos_a * dy
            uv.append((x / w + 0.5, y / h + 0.5))
        for t in range(lo, hi - 2, 3):
            corners = [(points[t + k], normals[t + k] if t + k < len(normals) else (0, 0, 1),
                        uv[t - lo + k]) for k in range(3)]
            if all(-1e-9 <= c[2][0] <= 1 + 1e-9 and -1e-9 <= c[2][1] <= 1 + 1e-9
                   for c in corners):
                whole += corners                        # the face's own triangle
                continue
            polygon = _clip_to_image(corners)
            for k in range(1, len(polygon) - 1):        # a fan of triangles
                cut.extend((polygon[0], polygon[k], polygon[k + 1]))
    every = whole + cut
    return ([c[0] for c in every], [c[1] for c in every], [c[2] for c in every],
            len(whole))


def _mm_scales(face):
    """mm per unit of the surface parameters (u, v) of ``face``, measured along the
    middle of the face: on a cylinder, the radius for the angle and 1 for the height."""
    try:
        u0, u1, v0, v1 = face.ParameterRange
        surface = face.Surface

        def length(fixed_u, a, b):
            total, last = 0.0, None
            for i in range(17):
                t = a + (b - a) * i / 16.0
                p = surface.value(fixed_u, t) if fixed_u is not None else \
                    surface.value(t, (v0 + v1) / 2.0)
                if last is not None:
                    total += (p - last).Length
                last = p
            return total
        su = length(None, u0, u1) / (u1 - u0) if abs(u1 - u0) > 1e-12 else 1.0
        sv = length((u0 + u1) / 2.0, v0, v1) / (v1 - v0) if abs(v1 - v0) > 1e-12 else 1.0
        return (su or 1.0), (sv or 1.0)
    except Exception:
        return 1.0, 1.0


def _clip_to_image(polygon):
    """The part of ``polygon`` [(point, normal, (u, v))...] where 0 <= u, v <= 1."""
    def mix(a, b, f):
        return (tuple(x + (y - x) * f for x, y in zip(a[0], b[0])),
                tuple(x + (y - x) * f for x, y in zip(a[1], b[1])),
                tuple(x + (y - x) * f for x, y in zip(a[2], b[2])))
    for axis, keep_above, edge in ((0, True, 0.0), (0, False, 1.0),
                                   (1, True, 0.0), (1, False, 1.0)):
        if not polygon:
            break
        inside = (lambda c: c[2][axis] >= edge) if keep_above else \
            (lambda c: c[2][axis] <= edge)
        out = []
        for i, cur in enumerate(polygon):
            prev = polygon[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(mix(prev, cur, (edge - prev[2][axis]) /
                                   (cur[2][axis] - prev[2][axis])))
                out.append(cur)
            elif inside(prev):
                out.append(mix(prev, cur, (edge - prev[2][axis]) /
                               (cur[2][axis] - prev[2][axis])))
        polygon = out
    return polygon


def _planar(face):
    try:
        if face.Surface.TypeId == 'Part::GeomPlane':
            return True
        return bool(face.Surface.isPlanar())
    except Exception:
        return True


def _surface_uv(face, points):
    """(u, v) of ``points`` on the surface of ``face``, None if the surface cannot tell."""
    try:
        surface = face.Surface
        known = {}                          # a corner is shared by several triangles
        values = []
        for p in points:
            key = (p[0], p[1], p[2])
            uv = known.get(key)
            if uv is None:
                u, v = surface.parameter(p if hasattr(p, 'Length') else FreeCAD.Vector(*p))
                uv = known[key] = (float(u), float(v))
            values.append(uv)
        periods = []
        for periodic, period in ((surface.isUPeriodic, surface.UPeriod),
                                 (surface.isVPeriodic, surface.VPeriod)):
            periods.append(period() if periodic() else 0.0)
    except Exception:
        return None
    # a point on the seam of a closed surface may come back at either end: keep the
    # three corners of each triangle on the same side of the seam
    for axis, period in enumerate(periods):
        if period <= 0:
            continue
        for t in range(0, len(values) - 2, 3):
            tri = values[t:t + 3]
            coord = [c[axis] for c in tri]
            if max(coord) - min(coord) > period / 2:
                fixed = []
                for c in tri:
                    c = list(c)
                    if c[axis] < min(coord) + period / 2:
                        c[axis] += period
                    fixed.append(tuple(c))
                values[t:t + 3] = fixed
    if face.Orientation == 'Reversed':       # seen from outside the picture is not mirrored
        values = [(-u, v) for u, v in values]
    return values


def _new_layer():
    layer = coin.SoSeparator()
    layer.addChild(coin.SoInfo())                       # 0: what the layer holds
    layer.addChild(coin.SoTexture2Transform())          # 1
    texture = coin.SoTexture2()                         # 2
    texture.model = coin.SoTexture2.MODULATE
    layer.addChild(texture)
    fit = coin.SoSwitch()                               # 3: own triangles when stretched
    fit.addChild(coin.SoGroup())
    # 3: the face's own triangles the image covers whole, at the depth of the face;
    # 4: the cut ones (layer child 6) are not exactly the face's: a little in front
    for node in (coin.SoCoordinate3(), coin.SoNormal(), coin.SoTextureCoordinate2(),
                 coin.SoIndexedFaceSet(), coin.SoPolygonOffset()):
        fit.getChild(0).addChild(node)
    fit.whichChild = coin.SO_SWITCH_NONE
    layer.addChild(fit)
    normals = coin.SoNormalBinding()
    normals.value = coin.SoNormalBinding.PER_VERTEX_INDEXED
    layer.addChild(normals)
    uv = coin.SoTextureCoordinateBinding()
    uv.value = coin.SoTextureCoordinateBinding.PER_VERTEX_INDEXED
    layer.addChild(uv)
    layer.addChild(coin.SoIndexedFaceSet())             # 6
    return layer


def _update_layers(root, source, owner, signature):
    """Bring the layers in line with the object's texture and face groups."""
    layers, taken = _layers(source, owner)
    group = _part(root, 'Layers')
    starts, total = None, _triangle_count(root)
    limit = _size_limit()
    for i, (faces, image, relief, strength, scale, angle, fit) in enumerate(layers):
        # FreeCAD keeps a new image under the name of the old copy: compare the files too
        picture = repr((_stamp(image), _stamp(relief) if relief else None,
                        round(strength, 1), limit))
        # what the triangles depend on (a stretched image: its place, turn and proportions)
        shape_key = repr((signature, faces, sorted(taken) if faces is None else None, fit,
                          (round(angle, 4), _stamp(image)) if fit else None))
        if i < group.getNumChildren():
            layer = group.getChild(i)
        else:
            layer = _new_layer()
            group.addChild(layer)
        info = layer.getChild(0)
        old_shape, _, old_picture = info.string.getValue().getString().partition('\n')
        if (old_shape, old_picture) != (shape_key, picture):
            info.string = shape_key + '\n' + picture
        texture = layer.getChild(2)
        if old_picture != picture:
            # moving or turning a stretched image does not read the image again
            _load_image(texture, image, relief, strength, limit)
        if old_shape != shape_key:
            if starts is None:
                starts = _face_starts(source)
            ranges = _layer_ranges(faces, taken, starts, total)
            switch = layer.getChild(3)
            own = switch.getChild(0)
            for node, field in ((own.getChild(0), 'point'), (own.getChild(1), 'vector'),
                                (own.getChild(2), 'point'), (own.getChild(3), 'coordIndex')):
                getattr(node, field).setNum(0)
            if fit:
                # its own triangles, cut where the image ends (it is not repeated)
                from PySide import QtGui
                size = QtGui.QImageReader(image).size()
                aspect = size.height() / float(size.width()) \
                    if size.isValid() and size.width() > 0 else 1.0
                points, normals, uv, whole = _fit_geometry(source, ranges, fit, angle, aspect)
                for node, field, values in ((own.getChild(0), 'point', points),
                                            (own.getChild(1), 'vector', normals),
                                            (own.getChild(2), 'point', uv)):
                    if values:
                        getattr(node, field).setValues(0, len(values), values)
                inner = []
                for v in range(0, whole, 3):
                    inner += (v, v + 1, v + 2, -1)
                if inner:
                    own.getChild(3).coordIndex.setValues(0, len(inner), inner)
                index = []
                for v in range(whole, len(points), 3):
                    index += (v, v + 1, v + 2, -1)
            else:
                index = _triangle_index(ranges)
            shape = layer.getChild(6)
            shape.coordIndex.setNum(0)
            if index:
                shape.coordIndex.setValues(0, len(index), index)
            switch.whichChild = coin.SO_SWITCH_ALL if fit else coin.SO_SWITCH_NONE
            wrap = coin.SoTexture2.CLAMP if fit else coin.SoTexture2.REPEAT
            if texture.wrapS.getValue() != wrap:
                texture.wrapS = wrap
                texture.wrapT = wrap
        transform = layer.getChild(1)
        if fit:
            scale, angle = 1.0, 0.0         # turned and placed in the triangles already
        angle *= 0.017453292519943295
        now = transform.center.getValue()
        if abs(now[0]) > 1e-12 or abs(now[1]) > 1e-12:
            transform.center = (0.0, 0.0)
        if abs(transform.scaleFactor.getValue()[0] - 1.0 / scale) > 1e-12:
            transform.scaleFactor = (1.0 / scale, 1.0 / scale)
        if abs(transform.rotation.getValue() - angle) > 1e-9:
            transform.rotation = angle
    while group.getNumChildren() > len(layers):
        group.removeChild(group.getNumChildren() - 1)
    return bool(layers)


def _signature(nodes):
    coords, normals, faces = nodes
    return '%d|%d|%d' % (coords.getNodeId(), faces.getNodeId(),
                         normals.getNodeId() if normals is not None else 0)


def _update(source, owner):
    """Make the textured copy on ``source``'s view provider show ``owner``'s texture."""
    vobj = source.ViewObject
    vp_root = vobj.RootNode
    nodes = _face_nodes(vp_root)
    root = view_utils.find_child(vp_root, NODE_NAME)
    if nodes is None:
        if root is not None:
            vp_root.removeChild(root)
        return
    if root is None:
        root = _build()
        vp_root.addChild(root)

    info = view_utils.find_child(root, NODE_NAME + 'Info')
    signature = _signature(nodes)
    if info.string.getValue().getString() != signature:
        _set_geometry(root, nodes)
        info.string = signature

    drawn = _update_layers(root, source, owner, signature)
    quality = _part(root, 'Quality')
    if quality is not None:
        wanted_quality = _quality()
        if abs(quality.textureQuality.getValue() - wanted_quality) > 1e-6:
            quality.textureQuality = wanted_quality

    _watch_mode(source, vobj)
    mode = str(getattr(vobj, 'DisplayMode', 'Flat Lines'))
    # "Flat Lines" pushes its faces back to let the edges through: do the same,
    # so that the copy has exactly the depth of the faces it covers
    offset = _part(root, 'Offset')
    if bool(offset.on.getValue()) != (mode == 'Flat Lines'):
        offset.on = (mode == 'Flat Lines')
    _set_offsets(root, mode == 'Flat Lines')
    show = bool(vobj.Visibility) and mode in SHADED_MODES and drawn
    switch = view_utils.find_child(root, NODE_NAME + 'Switch')
    wanted = coin.SO_SWITCH_ALL if show else coin.SO_SWITCH_NONE
    if switch.whichChild.getValue() != wanted:
        switch.whichChild = wanted


def _set_offsets(root, flat_lines):
    """Depth of what is drawn over the faces.  The copy has exactly the depth of the
    faces (pushed back like them in Flat Lines: factor 1, units 1).  A stretched image
    has its own cut triangles, whose depth differs by a hair, more so on faces seen
    at a grazing angle: it comes clearly in front (slope and units), so that it does
    not flicker with the face.  The highlight comes further in front, so that the
    face under the mouse shows over every image."""
    base = 1.0 if flat_lines else 0.0
    wanted = []
    group = _part(root, 'Layers')
    for i in range(group.getNumChildren() if group is not None else 0):
        own = group.getChild(i).getChild(3).getChild(0)
        if own.getNumChildren() > 4:
            wanted.append((own.getChild(4), base - 1.0, base - 4.0))
    for suffix in ('Selected', 'Preselected'):
        node = _part(root, suffix + 'Offset')
        if node is not None:
            wanted.append((node, base - 2.0, base - 8.0))
    for node, factor, units in wanted:
        if abs(node.factor.getValue() - factor) > 1e-9:
            node.factor = factor
        if abs(node.units.getValue() - units) > 1e-9:
            node.units = units


_baked_cache = {}       # (image, relief, strength, limit) -> (w, h, components, bytes)


def _pixels(image, fmt):
    """numpy array (rows from the top) of a QImage converted to ``fmt`` (4 bytes a pixel)."""
    import numpy as np
    image = image.convertToFormat(fmt)
    w, h = image.width(), image.height()
    line = image.bytesPerLine()
    raw = bytes(image.constBits())
    return np.frombuffer(raw[:line * h], dtype=np.uint8).reshape(h, line)[:, :w * 4].reshape(h, w, 4)


def _quality():
    from Utils import prefs
    return QUALITY.get(prefs.get('TextureQuality'), 1.0)


def _size_limit():
    """Largest side an image keeps on the graphics card, in pixels (0 = as it is)."""
    from Utils import prefs
    value = str(prefs.get('TextureMaxSize'))
    return int(value) if value.isdigit() else 0


def _image_pixels(path, relief, strength, limit):
    """The image ready for SoSFImage (rows from the bottom): made smaller than ``limit``
    and shaded by its relief."""
    key = (_stamp(path), _stamp(relief) if relief else None, round(strength, 1), limit)
    if key in _baked_cache:
        return _baked_cache[key]
    import numpy as np
    from PySide import QtCore, QtGui
    image = QtGui.QImage(path)
    if image.isNull():
        return None
    if limit and max(image.width(), image.height()) > limit:
        image = image.scaled(limit, limit, QtCore.Qt.KeepAspectRatio,
                             QtCore.Qt.SmoothTransformation)
    alpha = image.hasAlphaChannel()
    color = _pixels(image, QtGui.QImage.Format_RGBA8888)
    rgb = color[..., :3]
    if relief and strength > 0:
        from SceneFX import relief_maps
        relief_image = QtGui.QImage(relief)
        if not relief_image.isNull():
            normals = relief_maps.relief_normals(
                _pixels(relief_image, QtGui.QImage.Format_RGBA8888)[..., :3])
            rgb = relief_maps.shade_with_relief(rgb, normals, strength / 100.0)
    out = np.dstack([rgb, color[..., 3]]) if alpha else np.asarray(rgb)
    out = out.astype(np.uint8)
    data = (out.shape[1], out.shape[0], out.shape[2],
            np.ascontiguousarray(out[::-1]).tobytes())          # Coin starts at the bottom
    if len(_baked_cache) > 6:
        _baked_cache.clear()
    _baked_cache[key] = data
    return data


def _load_image(texture, path, relief, strength, limit=0):
    """Give ``texture`` the image file, or the image made smaller or shaded by its relief
    (see the top of this module: the relief is baked, it does not follow the lights of
    the scene)."""
    relief = relief if relief and strength > 0 else ''
    if not relief:
        from PySide import QtGui
        size = QtGui.QImageReader(path).size()
        if not limit or not size.isValid() or max(size.width(), size.height()) <= limit:
            texture.filename = ''
            texture.filename = path
            return
    try:
        pixels = _image_pixels(path, relief, strength, limit)
    except Exception as e:
        FreeCAD.Console.PrintWarning('ShowRoom: image %s: %s\n' % (os.path.basename(path), e))
        pixels = None
    if pixels is None:
        texture.filename = ''
        texture.filename = path
        return
    w, h, nc, data = pixels
    texture.filename = ''
    texture.image.setValue(coin.SbVec2s(w, h), nc, data)


def reload_all():
    """Draw every texture again (after the quality or the size limit changed)."""
    for doc in FreeCAD.listDocuments().values():
        schedule(doc)


def _stamp(path):
    try:
        st = os.stat(path)
        return (path, st.st_size, st.st_mtime_ns)
    except OSError:
        return (path, 0, 0)


def clear(obj):
    """Leave the texture properties but show no image (undone with the transaction)."""
    if 'TextureSource' in obj.PropertiesList:
        obj.TextureSource = ''
        schedule(obj.Document)
    elif has_texture_properties(obj):
        remove(obj)


# ------------------------------------------------------------------ highlight
_face_ranges = {}       # (document, object) -> (signature, first triangle of each face + total)
_preselected = None     # (document, object) showing the preselection highlight


def _color(parameter, default):
    packed = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View").GetUnsigned(parameter,
                                                                                    default)
    return ((packed >> 24) & 255) / 255.0, ((packed >> 16) & 255) / 255.0, \
        ((packed >> 8) & 255) / 255.0


def _ranges(obj, root):
    """Where the triangles of each face start in the textured copy."""
    key = (obj.Document.Name, obj.Name)
    signature = view_utils.find_child(root, NODE_NAME + 'Info').string.getValue().getString()
    cached = _face_ranges.get(key)
    if cached is not None and cached[0] == signature:
        return cached[1]
    starts = _face_starts(obj)
    _face_ranges[key] = (signature, starts)
    return starts


def _show_faces(obj, suffix, subnames, color):
    """Highlight the faces ``subnames`` ('Face3', ...; '' = all) of ``obj``; None clears."""
    try:
        root = view_utils.find_child(obj.ViewObject.RootNode, NODE_NAME)
        if suffix == 'Selected' and \
                str(getattr(obj.ViewObject, 'SelectionStyle', '')) == 'BoundBox':
            subnames = None         # FreeCAD draws a box, not the faces: so do we
            # (the hovered face is still shown: the Appearance panel sets BoundBox
            # while it is open, and the face under the mouse must stay visible)
    except Exception:
        return
    if root is None:
        return
    group = _part(root, suffix)
    if group is None:
        return
    runs = []
    if subnames:
        starts = _ranges(obj, root)
        total = _triangle_count(root)
        for sub in subnames:
            if sub == '':
                runs = [(0, total)]
                break
            if not sub.startswith('Face'):
                continue
            try:
                face = int(sub[4:])
            except ValueError:
                continue
            if 1 <= face < len(starts):
                first = min(starts[face - 1], total)
                count = min(starts[face], total) - first
                if count > 0:
                    runs.append((first, count))
    current = [(group.getChild(i).startIndex.getValue() // 3, group.getChild(i).numVertices.getNum())
               for i in range(group.getNumChildren())]
    if current == runs:
        return
    group.removeAllChildren()
    if runs:
        material = _part(root, suffix + 'Color')
        material.diffuseColor = color
        material.emissiveColor = tuple(0.35 * c for c in color)
    for first, count in runs:
        faces = coin.SoFaceSet()
        faces.startIndex = 3 * first
        faces.numVertices.setValues(0, count, [3] * count)
        group.addChild(faces)


def _textured(doc_name, obj_name):
    doc = FreeCAD.listDocuments().get(doc_name)
    obj = doc.getObject(obj_name) if doc is not None else None
    if obj is None or not hasattr(obj, 'ViewObject'):
        return None
    return obj


_selection_shown = set()   # (document, object) showing the selection highlight


def refresh_selection(doc=None):
    """Show the selected faces on the textured copies.

    The selection is read resolved and from every document: a face picked on a
    part of an assembly, or on a link, belongs to an object of another document
    (the one the part comes from), and that object's copy draws the highlight."""
    global _selection_shown
    import FreeCADGui
    try:
        selected = {}
        for item in FreeCADGui.Selection.getSelectionEx('*', 1):
            obj = item.Object
            names = list(item.SubElementNames) or ['']
            # 'Pad.Face3' picked on a Body: the face of the feature drawing it
            for name in names:
                parts = name.split('.')
                target = obj
                if len(parts) > 1:
                    target = obj.Document.getObject(parts[-2]) or obj
                key = (target.Document.Name, target.Name)
                selected.setdefault(key, []).append(parts[-1])
        color = _color('SelectionColor', 0x00abffff)
        for key in set(selected) | _selection_shown:
            target = _textured(*key)
            if target is not None:
                _show_faces(target, 'Selected', selected.get(key), color)
        _selection_shown = set(selected)
    except Exception as error:
        FreeCAD.Console.PrintLog("ShowRoom: selection highlight skipped: %s\n" % error)


class _SelectionObserver:
    """Mirrors FreeCAD's face highlighting on the textured copies."""

    def setPreselection(self, doc, obj, sub):
        global _preselected
        self.removePreselection(doc, obj, sub)
        if doc not in _textured_docs:
            return
        target = _textured(doc, obj)
        if target is not None:
            _show_faces(target, 'Preselected', [sub], _color('HighlightColor', 0x0ac8ffff))
            _preselected = (doc, obj)

    def removePreselection(self, doc, obj, sub):
        global _preselected
        if _preselected is not None:
            target = _textured(*_preselected)
            _preselected = None
            if target is not None:
                _show_faces(target, 'Preselected', None, None)

    def _changed(self, doc_name):
        # the textured part may come from another document (an assembly, a link)
        if _textured_docs or _selection_shown:
            refresh_selection()

    def addSelection(self, doc, obj, sub, pos):
        self._changed(doc)

    def removeSelection(self, doc, obj, sub):
        self._changed(doc)

    def setSelection(self, doc):
        self._changed(doc)

    def clearSelection(self, doc):
        self._changed(doc)


def sync_document(doc):
    """Bring the textured copies of ``doc`` in line with the texture properties."""
    from SceneFX import texture_faces, texture_store
    if not FreeCAD.GuiUp or doc is None:
        return
    try:
        objects = doc.Objects
    except ReferenceError:
        return
    for obj in objects:
        # older documents kept a copy of the image in each object: one copy in all
        if 'TextureImage' in obj.PropertiesList:
            try:
                if texture_store.migrate(obj):
                    FreeCAD.Console.PrintLog('ShowRoom: %s now refers to its texture\n'
                                             % obj.Label)
            except Exception as error:
                FreeCAD.Console.PrintWarning('ShowRoom: texture of %s not converted: %s\n'
                                             % (obj.Label, error))
    wanted = {}
    for obj in objects:
        if image_of(obj) or texture_faces.groups(obj):
            source = _source(obj)
            wanted.setdefault(source.Name, (source, obj))
    if wanted:
        _textured_docs.add(doc.Name)
    else:
        _textured_docs.discard(doc.Name)
    for obj in objects:
        try:
            vp_root = obj.ViewObject.RootNode
        except Exception:
            continue
        if obj.Name in wanted:
            try:
                _update(*wanted[obj.Name])
            except Exception as error:
                FreeCAD.Console.PrintError("ShowRoom: texture on %s failed: %s\n"
                                           % (obj.Label, error))
        else:
            stale = view_utils.find_child(vp_root, NODE_NAME)
            if stale is not None:
                vp_root.removeChild(stale)
                _forget_mode(obj)
    if wanted:
        refresh_selection(doc)
    if _outlines:
        _sync_outlines(doc)


# ------------------------------------------------------------------ outline
# The Appearance panel keeps the faces it works on itself, so that FreeCAD does
# not paint them with the selection colour (the change would not be seen): it
# draws their edges instead, with this outline.
OUTLINE_NAME = NODE_NAME + 'Outline'
OUTLINE_WIDTH = 3.0
_outlines = {}          # (document, source object) -> [face names]


def show_outline(obj, faces):
    """Draw the edges of ``faces`` ('Face3', ...) of ``obj`` (its Tip for a Body); [] hides."""
    source = _source(obj)
    try:
        key = (source.Document.Name, source.Name)
    except Exception:
        return
    faces = sorted(set(f for f in faces if f.startswith('Face')), key=lambda n: (len(n), n))
    if faces:
        _outlines[key] = faces
    else:
        _outlines.pop(key, None)
    _draw_outline(source, faces)


def hide_outlines(doc=None):
    for key in list(_outlines):
        if doc is None or key[0] == doc.Name:
            documents = FreeCAD.listDocuments()
            d = documents.get(key[0])
            source = d.getObject(key[1]) if d is not None else None
            _outlines.pop(key, None)
            if source is not None:
                _draw_outline(source, [])


def _edge_runs(vp_root):
    """(points, [indices of Edge1], [of Edge2], ...) as the view provider draws them, or None."""
    edges = _find_type(vp_root, 'SoBrepEdgeSet')
    coords = view_utils.find_child_of_type(vp_root, 'Coordinate3')
    if edges is None or coords is None:
        return None
    runs, run = [], []
    for i in edges.coordIndex.getValues(0):
        if i < 0:
            runs.append(run)
            run = []
        else:
            run.append(i)
    if run:
        runs.append(run)
    return coords.point, runs


def _outline_points(source, faces):
    """Polylines, in the coordinates of the view provider, of the edges of ``faces``."""
    shape = getattr(source, 'Shape', None)
    if shape is None or shape.isNull():
        return []
    all_edges = shape.Edges
    index = {}
    for i, e in enumerate(all_edges):
        index.setdefault(e.hashCode(), i)
    wanted = []
    for name in faces:
        try:
            face = shape.getElement(name)
        except Exception:
            continue
        for e in face.Edges:
            i = index.get(e.hashCode())
            if i is None:
                i = next((j for j, other in enumerate(all_edges) if other.isSame(e)), None)
            if i is not None and i not in wanted:
                wanted.append(i)
    drawn = _edge_runs(source.ViewObject.RootNode)
    if drawn is not None and len(drawn[1]) == len(all_edges):
        points, runs = drawn
        count = points.getNum()
        return [[tuple(points[j].getValue()) for j in runs[i] if j < count]
                for i in wanted if len(runs[i]) > 1]
    # the view provider draws its edges another way: discretize them here
    inverse = shape.Placement.inverse()
    length = max(shape.BoundBox.DiagonalLength, 1e-6)
    lines = []
    for i in wanted:
        try:
            pts = all_edges[i].discretize(Deflection=length * 0.0005)
        except Exception:
            continue
        lines.append([tuple(inverse.multVec(p)) for p in pts])
    return [line for line in lines if len(line) > 1]


def _new_outline():
    root = coin.SoSeparator()
    root.setName(OUTLINE_NAME)
    pick = coin.SoPickStyle()
    pick.style = coin.SoPickStyle.UNPICKABLE
    root.addChild(pick)
    # with real-time shadows the shadow shader would colour the lines: as for the compass rose
    root.addChild(coin.SoShaderProgram())
    no_shadow = view_utils.new_node('SoShadowStyle')
    if no_shadow is not None:
        view_utils.set_field(no_shadow, 'style', 'NO_SHADOWING')
        root.addChild(no_shadow)
    light = coin.SoLightModel()
    light.model = coin.SoLightModel.BASE_COLOR
    root.addChild(light)
    material = coin.SoMaterial()
    material.setName(OUTLINE_NAME + 'Color')
    root.addChild(material)
    style = coin.SoDrawStyle()
    style.lineWidth = OUTLINE_WIDTH
    root.addChild(style)
    coords = coin.SoCoordinate3()
    coords.setName(OUTLINE_NAME + 'Points')
    root.addChild(coords)
    lines = coin.SoLineSet()
    lines.setName(OUTLINE_NAME + 'Lines')
    root.addChild(lines)
    return root


def _draw_outline(source, faces):
    try:
        vobj = source.ViewObject
        vp_root = vobj.RootNode
    except Exception:
        return
    root = view_utils.find_child(vp_root, OUTLINE_NAME)
    if not faces or not bool(getattr(vobj, 'Visibility', True)):
        if root is not None:
            vp_root.removeChild(root)
        return
    lines = _outline_points(source, faces)
    if not lines:
        if root is not None:
            vp_root.removeChild(root)
        return
    if root is None:
        root = _new_outline()
        vp_root.addChild(root)
    view_utils.find_child(root, OUTLINE_NAME + 'Color').diffuseColor = \
        _color('SelectionColor', 0x1cad1cff)
    points = [p for line in lines for p in line]
    coords = view_utils.find_child(root, OUTLINE_NAME + 'Points')
    coords.point.setNum(len(points))
    coords.point.setValues(0, len(points), points)
    counts = [len(line) for line in lines]
    strip = view_utils.find_child(root, OUTLINE_NAME + 'Lines')
    strip.numVertices.setNum(len(counts))
    strip.numVertices.setValues(0, len(counts), counts)


def _sync_outlines(doc):
    """The shape changed: draw the outlines of ``doc`` again."""
    for (doc_name, name), faces in list(_outlines.items()):
        if doc_name != doc.Name:
            continue
        source = doc.getObject(name)
        if source is None:
            _outlines.pop((doc_name, name), None)
        else:
            try:
                _draw_outline(source, faces)
            except Exception as error:
                FreeCAD.Console.PrintLog('ShowRoom: outline of %s skipped: %s\n'
                                         % (source.Label, error))


# ----------------------------------------------------------------------- hooks
def _run_pending():
    names = list(_pending)
    _pending.clear()
    documents = FreeCAD.listDocuments()
    for name in names:
        doc = documents.get(name)
        if doc is not None:
            sync_document(doc)


def schedule(doc):
    global _timer, _bridge
    if not FreeCAD.GuiUp or doc is None:
        return
    try:
        _pending.add(doc.Name)
    except ReferenceError:
        return
    if _bridge is None:
        import FreeCADGui
        from PySide import QtCore

        class Bridge(QtCore.QObject):
            wake = QtCore.Signal()

        _bridge = Bridge(FreeCADGui.getMainWindow())
        _timer = QtCore.QTimer(_bridge)
        _timer.setSingleShot(True)
        _timer.setInterval(DELAY_MS)
        _timer.timeout.connect(_run_pending)
        _bridge.wake.connect(_timer.start)      # also when told from a recompute thread
    _bridge.wake.emit()


class _AppObserver:
    def slotChangedObject(self, obj, prop):
        if prop in PROPERTIES or prop.startswith('TextureFaces'):
            schedule(obj.Document)
        elif prop in ('Shape', 'Tip', 'Visibility'):
            try:
                doc = obj.Document
                if doc.Name in _textured_docs or any(k[0] == doc.Name for k in _outlines):
                    schedule(doc)
            except Exception:
                pass

    def slotCreatedObject(self, obj):
        try:
            if obj.Document.Name in _textured_docs:
                schedule(obj.Document)
        except Exception:
            pass

    def slotUndoDocument(self, doc):
        schedule(doc)

    def slotRedoDocument(self, doc):
        schedule(doc)

    def slotFinishRestoreDocument(self, doc):
        schedule(doc)

    def slotDeletedDocument(self, doc):
        try:
            _textured_docs.discard(doc.Name)
            for key in [k for k in _mode_sensors if k[0] == doc.Name]:
                entry = _mode_sensors.pop(key)
                entry[1].detach()
        except Exception:
            pass


# No GUI document observer here: FreeCAD calls its slotChangedObject while a
# view provider is still being built, and handing that view provider to Python
# then gives it the generic wrapper for good (Part objects lose DiffuseColor,
# which breaks other add-ons such as SheetMetal). The display mode of a
# textured object is followed with a sensor on its mode switch instead, and
# visibility through the App observer.
_mode_sensors = {}          # (document, object) -> SoFieldSensor on the mode switch


def _watch_mode(source, vobj):
    key = (source.Document.Name, source.Name)
    try:
        switch = vobj.SwitchNode
    except Exception:
        return
    current = _mode_sensors.get(key)
    if current is not None and current[0] is switch:
        return
    doc_name = source.Document.Name

    def changed(*_):
        schedule(FreeCAD.listDocuments().get(doc_name))
    sensor = coin.SoFieldSensor(changed, None)
    sensor.attach(switch.whichChild)
    _mode_sensors[key] = (switch, sensor, changed)


def _forget_mode(source):
    try:
        key = (source.Document.Name, source.Name)
    except Exception:
        return
    entry = _mode_sensors.pop(key, None)
    if entry is not None:
        try:
            entry[1].detach()
        except Exception:
            pass


def install():
    """Start watching the documents. Called when FreeCAD starts, so that the
    textures of a document show up without opening this workbench first."""
    global _app_observer, _selection_observer
    if _app_observer is not None or not FreeCAD.GuiUp:
        return
    import FreeCADGui
    _app_observer = _AppObserver()
    FreeCAD.addDocumentObserver(_app_observer)
    try:
        _selection_observer = _SelectionObserver()
        FreeCADGui.Selection.addObserver(_selection_observer)
    except Exception:
        _selection_observer = None
    for doc in FreeCAD.listDocuments().values():
        schedule(doc)
