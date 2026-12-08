# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Reflections of a studio on shiny parts (metals, glass, glossy plastic).

An object with a ``Reflection`` property above 0 (percent, set by the
materials of the Appearance panel) shows a studio room in its surface: a
bright ceiling, a dark floor and soft boxes (``environment_map``).  Without
it a polished metal is only a dark grey with a few bright spots.

How it is drawn
---------------
Like a texture (see ``textures``), a copy of the object's faces is drawn
over them, built from the very same triangles, a hair in front.  The
copy samples a cube map with a small shader of our own: the reflected view
direction picks the colour, tinted by the highlight colour of the material
(brass reflects yellow), and blends it over the faces: ``Reflection`` of it
when the face looks at the camera, more at grazing angles (Fresnel).
Coin's own reflection texture coordinates are not used: with them the
studio did not follow the normals of the faces.

The room is in eye space: it turns with the camera, like the light of a
studio that follows the photographer.  Rough surfaces (a low shininess)
reflect a blurred copy of the room.  Which room (Studio, Showroom, Loft,
Sky or a panorama of the user's) is a ShowRoom setting
(``ReflectionEnvironment``, ``ReflectionImage``).  With an orthographic
camera the faces are seen as from a near eye, so that a flat face shows
the room sliding across it and not one flat colour.

The copy is see-through (it blends), and is kept out of the shadow maps
and the ambient occlusion pass (``view_utils.add_overlay``): its shader
would write colours where those passes write depths.
"""
from __future__ import annotations

from typing import Any, Optional

import FreeCAD
import numpy as np
from pivy import coin

from Utils import view_utils

PROPERTY = 'Reflection'
NODE_NAME = 'ShowRoomReflection'
SHADED_MODES = ('Flat Lines', 'Shaded')
DELAY_MS = 80
SHARP_SHININESS = 0.35      # below this the blurred room is reflected
GRAZING = 0.85              # how much of the rest a grazing angle adds

_VERTEX = """#version 120
varying vec3 vN;
varying vec3 vV;
void main() {
    vN = gl_NormalMatrix * gl_Normal;
    vec4 p = gl_ModelViewMatrix * gl_Vertex;
    // an orthographic camera looks the same way everywhere: a flat face
    // would reflect one colour.  Seen from an eye twice as far as the view
    // is high instead, the room slides over it as in a perspective view.
    vV = gl_ProjectionMatrix[3][3] > 0.5
        ? vec3(p.xy, -2.0 / gl_ProjectionMatrix[1][1]) : p.xyz;
    gl_Position = ftransform();
}
"""

_FRAGMENT = """#version 120
uniform samplerCube studio;
uniform float strength;
uniform float grazing;
uniform vec3 tint;
varying vec3 vN;
varying vec3 vV;
void main() {
    vec3 n = normalize(vN);
    if (!gl_FrontFacing) n = -n;
    vec3 v = normalize(vV);
    float facing = clamp(dot(-v, n), 0.0, 1.0);
    float amount = strength + (grazing - strength) * pow(1.0 - facing, 5.0);
    vec3 colour = textureCube(studio, reflect(v, n)).rgb * tint;
    gl_FragColor = vec4(colour, clamp(amount, 0.0, 1.0));
}
"""

_cubes: dict = {}       # (room, blurred) -> SoTextureCubeMap (shared, kept)
_pending: set = set()
_reflective_docs: set = set()
_timer = None
_bridge = None
_app_observer = None
_mode_sensors: dict = {}    # (doc, object) -> (switch, sensor, callback)


# ------------------------------------------------------------------ public API
def strength_of(obj: Any) -> float:
    """How much ``obj`` reflects, 0..1."""
    try:
        return max(0.0, min(1.0, float(getattr(obj, PROPERTY, 0)) / 100.0))
    except Exception:
        return 0.0


def set_strength(obj: Any, percent: float) -> None:
    """Give ``obj`` its reflection (percent); 0 takes the property away."""
    percent = int(round(max(0.0, min(100.0, float(percent)))))
    if PROPERTY not in obj.PropertiesList:
        if not percent:
            return
        obj.addProperty('App::PropertyPercent', PROPERTY, 'Appearance',
                        'How much the studio shows in the surface '
                        '(ShowRoom reflections)')
    if not percent:
        obj.removeProperty(PROPERTY)
    elif obj.getPropertyByName(PROPERTY) != percent:
        setattr(obj, PROPERTY, percent)
    schedule(obj.Document)


# --------------------------------------------------------------------- studio
def environment() -> tuple:
    """(name, image path) of the room chosen in the ShowRoom settings."""
    from SceneFX import environment_map
    from Utils import prefs
    name = prefs.get('ReflectionEnvironment')
    if name not in environment_map.ENVIRONMENTS:
        name = environment_map.DEFAULT
    image = prefs.get('ReflectionImage') if name == 'Your image' else ''
    return name, image


def _pictures(room: tuple) -> tuple:
    """(sharp, blurred) faces of ``room``; Studio if the image fails."""
    from SceneFX import environment_map
    name, image = room
    if name == 'Your image':
        try:
            return environment_map.image_faces(image)
        except Exception as error:
            FreeCAD.Console.PrintWarning(
                'ShowRoom: reflected image %r not used (%s); the studio is '
                'reflected instead\n' % (image, error))
            name = environment_map.DEFAULT
    return (environment_map.faces(False, environment=name),
            environment_map.faces(True, environment=name))


def _cube(blurred: bool) -> Any:
    room = environment()
    cube = _cubes.get((room, blurred))
    if cube is None:
        for picture_blurred, pictures in zip((False, True), _pictures(room)):
            made = coin.SoTextureCubeMap()
            made.ref()
            made.model = coin.SoTextureCubeMap.REPLACE
            for field, face in (('imagePosX', '+x'), ('imageNegX', '-x'),
                                ('imagePosY', '+y'), ('imageNegY', '-y'),
                                ('imagePosZ', '+z'), ('imageNegZ', '-z')):
                picture = np.ascontiguousarray(pictures[face][::-1])
                height, width = picture.shape[:2]
                # Coin's images start at the bottom row
                getattr(made, field).setValue(coin.SbVec2s(width, height),
                                              3, picture.tobytes())
            _cubes[(room, picture_blurred)] = made
        cube = _cubes[(room, blurred)]
    return cube


def apply_prefs() -> None:
    """Show the room chosen in the settings in every open document."""
    room = environment()
    for key in [key for key in _cubes if key[0] != room]:
        # the copies still hold the old cube until they are synced again
        _cubes.pop(key).unref()
    for doc in FreeCAD.listDocuments().values():
        schedule(doc)


def _look(source: Any) -> tuple:
    """(tint, sharp) from the material ``source`` is drawn with: a metal's
    tinted highlight tints what it reflects, a rough one reflects blurred."""
    try:
        material = source.ViewObject.ShapeAppearance[0]
        specular = tuple(material.SpecularColor)[:3]
        shininess = float(material.Shininess)
    except Exception:
        return (1.0, 1.0, 1.0), True
    top = max(specular)
    tint = tuple(c / top for c in specular) if top > 1e-3 else (1.0, 1.0, 1.0)
    return tint, shininess >= SHARP_SHININESS


# ---------------------------------------------------------------------- nodes
def _named(node: Any, suffix: str) -> Any:
    node.setName(NODE_NAME + suffix)
    return node


def _parameter(kind: str, name: str, value: Any) -> Any:
    parameter = getattr(coin, kind)()
    parameter.name = name
    parameter.value = value
    return parameter


def _build() -> Any:
    root = _named(coin.SoSeparator(), '')
    root.addChild(_named(coin.SoInfo(), 'Info'))
    switch = _named(coin.SoSwitch(), 'Switch')
    root.addChild(switch)
    body = coin.SoSeparator()
    switch.addChild(body)
    pick = coin.SoPickStyle()
    pick.style = coin.SoPickStyle.UNPICKABLE     # selection: the real faces
    body.addChild(pick)
    body.addChild(_named(coin.SoPolygonOffset(), 'Offset'))
    hints = coin.SoShapeHints()
    hints.vertexOrdering = coin.SoShapeHints.COUNTERCLOCKWISE
    hints.shapeType = coin.SoShapeHints.UNKNOWN_SHAPE_TYPE
    body.addChild(hints)
    # blended over the faces, after them: Coin draws it with the see-through
    # objects, which takes a transparency (the shader gives the real amount)
    blend = coin.SoTransparencyType()
    blend.value = coin.SoTransparencyType.DELAYED_BLEND
    body.addChild(blend)
    material = coin.SoMaterial()
    material.transparency = 0.5
    body.addChild(material)
    smooth = coin.SoComplexity()        # the room filtered, not in squares
    smooth.textureQuality = 0.5
    body.addChild(smooth)
    body.addChild(_named(coin.SoGroup(), 'Studio'))     # the shared cube map
    vertex = coin.SoVertexShader()
    vertex.sourceType = coin.SoShaderObject.GLSL_PROGRAM
    vertex.sourceProgram = _VERTEX
    fragment = coin.SoFragmentShader()
    fragment.sourceType = coin.SoShaderObject.GLSL_PROGRAM
    fragment.sourceProgram = _FRAGMENT
    # in this order: see _parameters
    for i, parameter in enumerate((
            _parameter('SoShaderParameter1i', 'studio', 0),
            _parameter('SoShaderParameter1f', 'strength', 0.0),
            _parameter('SoShaderParameter1f', 'grazing', 0.0),
            _parameter('SoShaderParameter3f', 'tint',
                       coin.SbVec3f(1.0, 1.0, 1.0)))):
        fragment.parameter.set1Value(i, parameter)
    program = _named(coin.SoShaderProgram(), 'Program')
    program.shaderObject.set1Value(0, vertex)
    program.shaderObject.set1Value(1, fragment)
    body.addChild(program)
    body.addChild(_named(coin.SoCoordinate3(), 'Points'))
    body.addChild(_named(coin.SoNormal(), 'Normals'))
    binding = coin.SoNormalBinding()
    binding.value = coin.SoNormalBinding.PER_VERTEX
    body.addChild(binding)
    body.addChild(_named(coin.SoFaceSet(), 'Faces'))
    return root


def _part(root: Any, suffix: str) -> Any:
    search = coin.SoSearchAction()
    search.setName(coin.SbName(NODE_NAME + suffix))
    search.setInterest(coin.SoSearchAction.FIRST)
    search.setSearchingAll(True)
    search.apply(root)
    path = search.getPath()
    return path.getTail() if path is not None else None


def _parameters(root: Any) -> tuple:
    """(strength, grazing, tint) parameters of the shader (a search does not
    look into the fields of a shader program)."""
    program = _part(root, 'Program')
    fragment = coin.cast(program.shaderObject[1], 'SoFragmentShader')
    return tuple(fragment.parameter[i] for i in (1, 2, 3))


def _smooth_triangles(coords: Any, faces: Any) -> tuple:
    """(points, normals, count): the triangles of the face set, each corner
    with the normal of the surface there.

    The normals FreeCAD draws with often do not match its points one to one,
    and a flat normal per triangle made a curved mirror a row of flat
    stripes.  The normal of a corner is the mean of the triangles around
    it, weighted by their area: FreeCAD gives every face its own points, so
    the edges between faces stay sharp."""
    import numpy as np
    from SceneFX import textures
    corners = textures._corners(faces)[:textures.MAX_TRIANGLES]
    if not corners:
        return [], [], 0
    points = np.array([p.getValue() for p in coords.point.getValues(0)],
                      dtype=float)
    index = np.array(corners, dtype=np.int64)
    a, b, c = (points[index[:, i]] for i in range(3))
    area = np.cross(b - a, c - a)           # length = twice the area
    normals = np.zeros_like(points)
    for i in range(3):
        np.add.at(normals, index[:, i], area)
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.where(length > 1e-12, length, 1.0)
    flat = index.reshape(-1)
    return (points[flat].tolist(), normals[flat].tolist(), len(corners))


def _set_geometry(root: Any, nodes: tuple) -> None:
    points, normals, count = _smooth_triangles(nodes[0], nodes[2])
    for suffix, field, values in (('Points', 'point', points),
                                  ('Normals', 'vector', normals)):
        target = getattr(_part(root, suffix), field)
        target.setNum(0)
        if values:
            target.setValues(0, len(values), values)
    faces = _part(root, 'Faces').numVertices
    faces.setNum(0)
    if count:
        faces.setValues(0, count, [3] * count)


def _set(field: Any, value: float) -> None:
    if abs(field.getValue() - value) > 1e-6:
        field.setValue(value)


def _set_offset(offset: Any, flat_lines: bool) -> None:
    """A little in front of the faces it covers, behind their edges.

    The same depth as the faces is not enough: the faces are drawn by other
    shaders (FreeCAD's, the shadows'), whose depths differ from ours by a
    rounding, and the copy then went behind them in streaks along the
    triangles.  "Flat Lines" pushes the faces back (factor 1, units 1) to let
    the edges through: the copy sits between the two."""
    factor, units = (0.5, -0.5) if flat_lines else (-1.0, -2.0)
    if not offset.on.getValue():
        offset.on = True
    if abs(offset.factor.getValue() - factor) > 1e-9:
        offset.factor = factor
    if abs(offset.units.getValue() - units) > 1e-9:
        offset.units = units


def _update(source: Any, owner: Any) -> None:
    """Make the reflecting copy on ``source``'s view provider show
    ``owner``'s reflection."""
    from SceneFX import textures
    vobj = source.ViewObject
    vp_root = vobj.RootNode
    nodes = textures._face_nodes(vp_root)
    root = view_utils.find_child(vp_root, NODE_NAME)
    if nodes is None:
        if root is not None:
            _remove(vp_root, root)
        return
    if root is None:
        root = _build()
        vp_root.addChild(root)
        view_utils.add_overlay(_part(root, 'Switch'))
    info = _part(root, 'Info')
    signature = textures._signature(nodes)
    if info.string.getValue().getString() != signature:
        _set_geometry(root, nodes)
        info.string = signature

    tint, sharp = _look(source)
    studio = _part(root, 'Studio')
    cube = _cube(not sharp)
    if (studio.getNumChildren() != 1 or view_utils.node_address(
            studio.getChild(0)) != view_utils.node_address(cube)):
        studio.removeAllChildren()
        studio.addChild(cube)
    strength = strength_of(owner)
    strength_parameter, grazing, tint_parameter = _parameters(root)
    _set(coin.cast(strength_parameter, 'SoShaderParameter1f').value, strength)
    _set(coin.cast(grazing, 'SoShaderParameter1f').value,
         strength + (1.0 - strength) * GRAZING)
    tint_field = coin.cast(tint_parameter, 'SoShaderParameter3f').value
    if any(abs(a - b) > 1e-4 for a, b in zip(tint_field.getValue(), tint)):
        tint_field.setValue(coin.SbVec3f(*tint))

    _watch_mode(source, vobj)
    mode = str(getattr(vobj, 'DisplayMode', 'Flat Lines'))
    _set_offset(_part(root, 'Offset'), mode == 'Flat Lines')
    show = bool(vobj.Visibility) and mode in SHADED_MODES and strength > 0.0
    switch = _part(root, 'Switch')
    wanted = coin.SO_SWITCH_ALL if show else coin.SO_SWITCH_NONE
    if switch.whichChild.getValue() != wanted:
        switch.whichChild = wanted


def _remove(vp_root: Any, root: Any) -> None:
    switch = _part(root, 'Switch')
    if switch is not None:
        view_utils.drop_overlay(switch)
    vp_root.removeChild(root)


def sync_document(doc: Any) -> None:
    """Bring the reflecting copies of ``doc`` in line with their objects."""
    from SceneFX import textures
    if not FreeCAD.GuiUp or doc is None:
        return
    try:
        objects = doc.Objects
    except ReferenceError:
        return
    wanted = {}
    for obj in objects:
        if strength_of(obj) > 0.0:
            source = textures._source(obj)
            wanted.setdefault(source.Name, (source, obj))
    if wanted:
        _reflective_docs.add(doc.Name)
    else:
        _reflective_docs.discard(doc.Name)
    for obj in objects:
        try:
            vp_root = obj.ViewObject.RootNode
        except Exception:
            continue
        if obj.Name in wanted:
            try:
                _update(*wanted[obj.Name])
            except Exception as error:
                FreeCAD.Console.PrintError(
                    'ShowRoom: reflection on %s failed: %s\n'
                    % (obj.Label, error))
        else:
            stale = view_utils.find_child(vp_root, NODE_NAME)
            if stale is not None:
                _remove(vp_root, stale)
                _forget_mode(obj)


# ---------------------------------------------------------------------- hooks
def _run_pending() -> None:
    names = list(_pending)
    _pending.clear()
    documents = FreeCAD.listDocuments()
    for name in names:
        doc = documents.get(name)
        if doc is not None:
            sync_document(doc)


def schedule(doc: Optional[Any]) -> None:
    """Sync ``doc`` a moment later (several changes at once: one sync)."""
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
        _bridge.wake.connect(_timer.start)   # also from a recompute thread
    _bridge.wake.emit()


class _AppObserver:
    def slotChangedObject(self, obj: Any, prop: str) -> None:
        if prop == PROPERTY:
            schedule(obj.Document)
        elif prop in ('Shape', 'Tip', 'Visibility'):
            try:
                if obj.Document.Name in _reflective_docs:
                    schedule(obj.Document)
            except Exception:
                pass

    def slotUndoDocument(self, doc: Any) -> None:
        schedule(doc)

    def slotRedoDocument(self, doc: Any) -> None:
        schedule(doc)

    def slotFinishRestoreDocument(self, doc: Any) -> None:
        schedule(doc)

    def slotDeletedDocument(self, doc: Any) -> None:
        _reflective_docs.discard(getattr(doc, 'Name', ''))


# The display mode is followed with a sensor on the mode switch (no GUI
# document observer: see the note in textures.py).
def _watch_mode(source: Any, vobj: Any) -> None:
    key = (source.Document.Name, source.Name)
    try:
        switch = vobj.SwitchNode
    except Exception:
        return
    current = _mode_sensors.get(key)
    if current is not None and current[0] is switch:
        return
    doc_name = source.Document.Name

    def changed(*_: Any) -> None:
        schedule(FreeCAD.listDocuments().get(doc_name))
    sensor = coin.SoFieldSensor(changed, None)
    sensor.attach(switch.whichChild)
    _mode_sensors[key] = (switch, sensor, changed)


def _forget_mode(source: Any) -> None:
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


def install() -> None:
    """Start watching the documents (at FreeCAD's start, so that a saved
    document shows its reflections without opening this workbench)."""
    global _app_observer
    if _app_observer is not None or not FreeCAD.GuiUp:
        return
    _app_observer = _AppObserver()
    FreeCAD.addDocumentObserver(_app_observer)
    for doc in FreeCAD.listDocuments().values():
        schedule(doc)
