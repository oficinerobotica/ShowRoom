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


def _triangles(coords, normals, faces):
    """Unshared triangle vertices with box-projected texture coordinates (in mm)."""
    points = [p.getValue() for p in coords.point.getValues(0)]
    index = faces.coordIndex.getValues(0)
    vectors = None
    if normals is not None and normals.vector.getNum() == len(points):
        vectors = [n.getValue() for n in normals.vector.getValues(0)]

    out_points, out_normals, out_uv = [], [], []
    count = 0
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
        count += 1
        if count >= MAX_TRIANGLES:
            FreeCAD.Console.PrintWarning(
                "ShowRoom: object too detailed, texture limited to %d triangles.\n"
                % MAX_TRIANGLES)
            break
    return out_points, out_normals, out_uv, count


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
    body.addChild(_named(coin.SoGroup(), 'Layers'))

    # Selected and preselected faces, drawn over the image in FreeCAD's
    # highlight colors.  They reuse the points above (same depth again), each
    # face being a run of triangles picked with SoFaceSet.startIndex.
    for suffix in ('Selected', 'Preselected'):      # the hovered face is drawn last
        highlight = coin.SoSeparator()
        highlight.addChild(_named(coin.SoMaterial(), suffix + 'Color'))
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
                        g['fit']))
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


def _fit_uv(source, root, ranges):
    """Texture coordinates (0..1) that stretch the image once over each face of ``ranges``.

    Flat faces keep the box projection (the image stands the same way as the
    tiles), scaled to the face.  Curved faces use the surface's own directions,
    so that a picture goes round a cylinder like a label.  The list covers all
    the triangles (other faces get 0, 0), as the layer's faces index it."""
    # the same triangles as the textured copy, worked out again in Python: pivy
    # cannot read a texture coordinate list (SoMFVec2f) back from Coin
    nodes = _face_nodes(source.ViewObject.RootNode)
    if nodes is None:
        return []
    points, _normals, box, _count = _triangles(*nodes)
    total = len(box)
    uv = [(0.0, 0.0)] * total
    shape = None
    try:
        shape = source.Shape.copy()
        shape.Placement = FreeCAD.Placement()   # the view draws the shape in its own axes
    except Exception:
        shape = None
    for face, first, last in ranges:
        lo, hi = 3 * first, min(3 * last, total)
        if hi <= lo:
            continue
        values = None
        part = None
        if shape is not None and face >= 1:
            try:
                part = shape.Faces[face - 1]
            except Exception:
                part = None
        if part is not None and not _planar(part):
            values = _surface_uv(part, points[lo:hi])
        if values is None:
            values = box[lo:hi]
        us, vs = [u for u, _v in values], [v for _u, v in values]
        u0, v0 = min(us), min(vs)
        du, dv = (max(us) - u0) or 1.0, (max(vs) - v0) or 1.0
        uv[lo:hi] = [((u - u0) / du, (v - v0) / dv) for u, v in values]
    return uv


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
        values = [surface.parameter(FreeCAD.Vector(*p)) for p in points]
        values = [(float(u), float(v)) for u, v in values]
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
    fit = coin.SoSwitch()                               # 3: own coordinates when stretched
    fit.addChild(coin.SoTextureCoordinate2())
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
    for i, (faces, image, relief, strength, scale, angle, fit) in enumerate(layers):
        # FreeCAD keeps a new image under the name of the old copy: compare the files too
        key = repr((signature, faces, sorted(taken) if faces is None else None, fit,
                    _stamp(image), _stamp(relief) if relief else None, round(strength, 1)))
        if i < group.getNumChildren():
            layer = group.getChild(i)
        else:
            layer = _new_layer()
            group.addChild(layer)
        info = layer.getChild(0)
        if info.string.getValue().getString() != key:
            info.string = key
            if starts is None:
                starts = _face_starts(source)
            ranges = _layer_ranges(faces, taken, starts, total)
            index = _triangle_index(ranges)
            shape = layer.getChild(6)
            shape.coordIndex.setNum(0)
            if index:
                shape.coordIndex.setValues(0, len(index), index)
            switch, own = layer.getChild(3), layer.getChild(3).getChild(0)
            own.point.setNum(0)
            if fit:
                uv = _fit_uv(source, root, ranges)
                if uv:
                    own.point.setValues(0, len(uv), uv)
            switch.whichChild = coin.SO_SWITCH_ALL if fit else coin.SO_SWITCH_NONE
            texture = layer.getChild(2)
            # stretched: the image is not repeated past the edges of the face
            wrap = coin.SoTexture2.CLAMP if fit else coin.SoTexture2.REPEAT
            texture.wrapS = wrap
            texture.wrapT = wrap
            _load_image(texture, image, relief, strength)
        transform = layer.getChild(1)
        angle *= 0.017453292519943295
        if fit:
            scale = 1.0                         # 0..1 already covers the face
        center = (0.5, 0.5) if fit else (0.0, 0.0)
        now = transform.center.getValue()
        if abs(now[0] - center[0]) > 1e-12 or abs(now[1] - center[1]) > 1e-12:
            transform.center = center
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

    _watch_mode(source, vobj)
    mode = str(getattr(vobj, 'DisplayMode', 'Flat Lines'))
    # "Flat Lines" pushes its faces back to let the edges through: do the same,
    # so that the copy has exactly the depth of the faces it covers
    offset = _part(root, 'Offset')
    if bool(offset.on.getValue()) != (mode == 'Flat Lines'):
        offset.on = (mode == 'Flat Lines')
    show = bool(vobj.Visibility) and mode in SHADED_MODES and drawn
    switch = view_utils.find_child(root, NODE_NAME + 'Switch')
    wanted = coin.SO_SWITCH_ALL if show else coin.SO_SWITCH_NONE
    if switch.whichChild.getValue() != wanted:
        switch.whichChild = wanted


_baked_cache = {}       # (image stamp, relief stamp, strength) -> (w, h, components, bytes)


def _pixels(image, fmt):
    """numpy array (rows from the top) of a QImage converted to ``fmt`` (4 bytes a pixel)."""
    import numpy as np
    image = image.convertToFormat(fmt)
    w, h = image.width(), image.height()
    line = image.bytesPerLine()
    raw = bytes(image.constBits())
    return np.frombuffer(raw[:line * h], dtype=np.uint8).reshape(h, line)[:, :w * 4].reshape(h, w, 4)


def _baked(path, relief, strength):
    """The image shaded by its relief map, ready for SoSFImage (rows from the bottom)."""
    key = (_stamp(path), _stamp(relief), round(strength, 1))
    if key in _baked_cache:
        return _baked_cache[key]
    import numpy as np
    from PySide import QtGui
    from SceneFX import relief_maps
    color_image, relief_image = QtGui.QImage(path), QtGui.QImage(relief)
    if color_image.isNull() or relief_image.isNull():
        return None
    alpha = color_image.hasAlphaChannel()
    color = _pixels(color_image, QtGui.QImage.Format_RGBA8888)
    normals = relief_maps.relief_normals(_pixels(relief_image, QtGui.QImage.Format_RGBA8888)[..., :3])
    rgb = relief_maps.shade_with_relief(color[..., :3], normals, strength / 100.0)
    out = np.dstack([rgb, color[..., 3]]) if alpha else rgb
    data = (out.shape[1], out.shape[0], out.shape[2],
            np.ascontiguousarray(out[::-1]).tobytes())          # Coin starts at the bottom
    if len(_baked_cache) > 6:
        _baked_cache.clear()
    _baked_cache[key] = data
    return data


def _load_image(texture, path, relief, strength):
    """Give ``texture`` the image file, or the image shaded by its relief (see the top
    of this module: the relief is baked, it does not follow the lights of the scene)."""
    if relief and strength > 0:
        try:
            pixels = _baked(path, relief, strength)
        except Exception as e:
            FreeCAD.Console.PrintWarning('ShowRoom: relief map %s: %s\n' % (relief, e))
            pixels = None
        if pixels is not None:
            w, h, nc, data = pixels
            texture.image.setValue(coin.SbVec2s(w, h), nc, data)
            return
    texture.filename = ''
    texture.filename = path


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


def refresh_selection(doc):
    """Show the selected faces of the textured objects of ``doc``."""
    import FreeCADGui
    try:
        selected = {}
        for item in FreeCADGui.Selection.getSelectionEx(doc.Name):
            names = list(item.SubElementNames) or ['']
            selected.setdefault(item.ObjectName, []).extend(names)
        color = _color('SelectionColor', 0x00abffff)
        for obj in doc.Objects:
            _show_faces(obj, 'Selected', selected.get(obj.Name), color)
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
        if doc_name in _textured_docs:
            doc = FreeCAD.listDocuments().get(doc_name)
            if doc is not None:
                refresh_selection(doc)

    def addSelection(self, doc, obj, sub, pos):
        self._changed(doc)

    def removeSelection(self, doc, obj, sub):
        self._changed(doc)

    def setSelection(self, doc):
        self._changed(doc)

    def clearSelection(self, doc):
        for name in ([doc] if doc else list(_textured_docs)):
            self._changed(name)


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
