# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""What a Part Design feature did, drawn over the model (feature timeline).

The faces a feature made are the faces of its shape that lie on a
surface its base feature's shape doesn't have.  Both shapes are already
in the document, so nothing is recomputed.  A face is recognised by its
surface (a plane by its normal and distance, a cylinder by its axis and
radius...), not by its outline: a face that a chamfer or a hole only
trims keeps its surface and is not one of the faces the feature made.
Faces on other kinds of surface are recognised by area and centre.

The faces are drawn in green or red (adds or removes material, else the
accent colour), with the profile sketch of the feature (Pad, Pocket...)
as lines, in an SoAnnotation at the end of the frame: unpickable and out
of the shadow and ambient occlusion passes.  Faces behind the model show
through it, fainter than the ones in sight.  Features after the Tip are
drawn as they were when they were made.
"""
from __future__ import annotations

from typing import Any

ROUNDING = 4            #: decimals of the numbers that identify a surface
TOLERANCE_SHARE = 300   #: tessellation tolerance = shape size / this
FACE_ALPHA = 0.45       #: opacity of the faces in sight
HIDDEN_ALPHA = 0.22     #: opacity of the faces behind the model
LINE_WIDTH = 3.0        #: px of the profile sketch
NODE_NAME = 'ShowRoomFeatureHint'


def _r(*values: float) -> tuple:
    return tuple(round(v, ROUNDING) for v in values)


def _point(p: Any) -> tuple:
    return _r(p.x, p.y, p.z)


def _direction(d: Any) -> tuple:
    """A direction and its opposite give the same key."""
    v = (d.x, d.y, d.z)
    first = next((c for c in v if abs(c) > 10 ** -ROUNDING), 1.0)
    return _r(*(c if first > 0 else -c for c in v))


def _on_axis(point: Any, axis: tuple) -> tuple:
    """The foot of ``axis`` (through ``point``) nearest the origin."""
    along = point.x * axis[0] + point.y * axis[1] + point.z * axis[2]
    return _r(point.x - along * axis[0], point.y - along * axis[1],
              point.z - along * axis[2])


def surface_key(face: Any) -> tuple:
    """What identifies the surface ``face`` lies on (not its outline)."""
    surface = face.Surface
    kind = surface.__class__.__name__
    if kind == 'Plane':
        normal = _direction(surface.Axis)
        p = surface.Position
        return (kind, normal, _r(p.x * normal[0] + p.y * normal[1]
                                 + p.z * normal[2]))
    if kind == 'Cylinder':
        axis = _direction(surface.Axis)
        return (kind, axis, _on_axis(surface.Center, axis),
                _r(surface.Radius))
    if kind == 'Cone':
        return (kind, _direction(surface.Axis), _point(surface.Apex),
                _r(abs(surface.SemiAngle)))
    if kind == 'Sphere':
        return (kind, _point(surface.Center), _r(surface.Radius))
    if kind == 'Toroid':
        return (kind, _direction(surface.Axis), _point(surface.Center),
                _r(surface.MajorRadius, surface.MinorRadius))
    centre = face.CenterOfMass
    return (kind, _r(face.Area), _point(centre))


def new_faces(obj: Any) -> list[Any]:
    """The faces of ``obj``'s shape that its base feature didn't have."""
    shape = getattr(obj, 'Shape', None)
    if shape is None or shape.isNull():
        return []
    base = getattr(obj, 'BaseFeature', None)
    old = set()
    if base is not None and not base.Shape.isNull():
        old = {surface_key(f) for f in base.Shape.Faces}
    return [f for f in shape.Faces if surface_key(f) not in old]


def profile(obj: Any) -> Any:
    """The sketch ``obj`` is made from (``obj`` itself for a sketch)."""
    if obj.TypeId == 'Sketcher::SketchObject':
        return obj
    link = getattr(obj, 'Profile', None)
    sketch = link[0] if isinstance(link, tuple) and link else link
    shape = getattr(sketch, 'Shape', None)
    return None if shape is None or shape.isNull() else sketch


def _to_global(obj: Any) -> Any:
    """Matrix from the coordinates of ``obj``'s shape to the document's."""
    return (obj.getGlobalPlacement() * obj.Placement.inverse()).toMatrix()


def _depth(test: bool) -> Any:
    from pivy import coin
    node = coin.SoDepthBuffer()
    node.test = test
    node.write = False
    return node


def _matrix(matrix: Any) -> Any:
    from pivy import coin
    node = coin.SoMatrixTransform()
    node.matrix.setValue(coin.SbMatrix(*[matrix.A[i] for i in range(16)])
                         .transpose())
    return node


def _faces_node(faces: list[Any], tolerance: float) -> Any:
    from pivy import coin
    points, indices = [], []
    for face in faces:
        verts, tris = face.tessellate(tolerance)
        start = len(points)
        points += [(v.x, v.y, v.z) for v in verts]
        for a, b, c in tris:
            indices += [start + a, start + b, start + c, -1]
    sep = coin.SoSeparator()
    hints = coin.SoShapeHints()
    hints.vertexOrdering = coin.SoShapeHints.UNKNOWN_ORDERING
    offset = coin.SoPolygonOffset()
    offset.factor, offset.units = -1.0, -1.0
    coords = coin.SoCoordinate3()
    coords.point.setValues(0, len(points), points)
    mesh = coin.SoIndexedFaceSet()
    mesh.coordIndex.setValues(0, len(indices), indices)
    for node in (hints, offset, coords, mesh):
        sep.addChild(node)
    return sep


def _material(colour: tuple, alpha: float) -> Any:
    from pivy import coin
    material = coin.SoMaterial()
    material.diffuseColor = colour
    material.emissiveColor = tuple(0.35 * c for c in colour)
    material.transparency = 1.0 - alpha
    return material


def _lines_node(edges: list[Any], colour: tuple, tolerance: float) -> Any:
    from pivy import coin
    sep = coin.SoSeparator()
    material = coin.SoMaterial()
    material.diffuseColor = colour
    style = coin.SoDrawStyle()
    style.lineWidth = LINE_WIDTH
    sep.addChild(material)
    sep.addChild(style)
    for edge in edges:
        pts = [(p.x, p.y, p.z) for p in edge.discretize(Deflection=tolerance)]
        if len(pts) < 2:
            continue
        coords = coin.SoCoordinate3()
        coords.point.setValues(0, len(pts), pts)
        line = coin.SoLineSet()
        line.numVertices = len(pts)
        sep.addChild(coords)
        sep.addChild(line)
    return sep


def make_node(obj: Any, colour: tuple, line_colour: tuple) -> Any:
    """The hint of feature ``obj`` as a Coin node (None: nothing to show)."""
    from pivy import coin
    faces = [] if obj.TypeId == 'Sketcher::SketchObject' else new_faces(obj)
    sketch = profile(obj)
    edges = list(sketch.Shape.Edges) if sketch is not None else []
    if not faces and not edges:
        return None
    box = obj.Shape.BoundBox if not obj.Shape.isNull() else None
    size = box.DiagonalLength if box is not None and box.isValid() else 1.0
    tolerance = max(size / TOLERANCE_SHARE, 1e-3)
    root = coin.SoAnnotation()          # end of the frame, out of the effects
    root.setName(NODE_NAME)
    pick = coin.SoPickStyle()
    pick.style = coin.SoPickStyle.UNPICKABLE
    root.addChild(pick)
    light = coin.SoLightModel()
    light.model = coin.SoLightModel.BASE_COLOR
    root.addChild(light)
    # off then on: SoAnnotation switches depth testing off behind Coin's
    # back, a change of value makes Coin switch it on again for real
    root.addChild(_depth(False))
    root.addChild(_depth(True))
    if faces:
        # drawn twice: faint through the model, stronger where in sight
        mesh = _faces_node(faces, tolerance)
        part = coin.SoSeparator()
        part.addChild(_matrix(_to_global(obj)))
        for test, alpha in ((False, HIDDEN_ALPHA), (True, FACE_ALPHA)):
            layer = coin.SoSeparator()
            layer.addChild(_depth(test))
            layer.addChild(_material(colour, alpha))
            layer.addChild(mesh)
            part.addChild(layer)
        root.addChild(part)
    if edges:
        part = coin.SoSeparator()
        part.addChild(_depth(False))    # the profile shows through the model
        part.addChild(_matrix(_to_global(sketch)))
        part.addChild(_lines_node(edges, line_colour, tolerance))
        root.addChild(part)
    return root
