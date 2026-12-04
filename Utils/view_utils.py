# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Helpers to reach the 3D views and the Coin scene graph of a document.

Nothing in here relies on ``FreeCADGui.ActiveDocument`` / ``ActiveView``:
view providers are attached while documents are being loaded, when the active
document may be another one (or none at all) and the active view may not be a
3D view (TechDraw page, spreadsheet, ...).
"""
import math

import FreeCAD
from pivy import coin

VIEW_TYPE = 'Gui::View3DInventor'
SELECTION_ROOT_TYPE = 'SoFCUnifiedSelection'


def gui_up():
    return bool(FreeCAD.GuiUp)


def gui_document(doc):
    """Gui document of an App document (or None)."""
    if not gui_up() or doc is None:
        return None
    import FreeCADGui
    try:
        return FreeCADGui.getDocument(doc.Name)
    except Exception:
        return None


def views_of(doc):
    """All the 3D views showing ``doc``."""
    gdoc = gui_document(doc)
    if gdoc is None:
        return []
    try:
        return list(gdoc.mdiViewsOfType(VIEW_TYPE))
    except Exception:
        return []


def first_view(doc):
    views = views_of(doc)
    return views[0] if views else None


def new_node(type_name, keep=False):
    """Create a Coin node from its type name, or None if the type is unknown.

    Used for the nodes pivy has no Python class for (the shadow nodes) and for
    FreeCAD's own node types.

    Mind the ownership: unlike ``coin.SoSomething()``, the Python object
    returned here does *not* hold a reference to the node.  The node lives as
    long as it is the child of some group.  Pass ``keep=True`` for a node that
    has to survive being taken out of the scene graph (it is then never freed).
    """
    node_type = coin.SoType.fromName(type_name)
    if node_type.isBad() or not node_type.canCreateInstance():
        return None
    node = node_type.createInstance()
    if node is not None and keep:
        node.ref()
    return node


def set_field(node, name, value):
    """Set a field by name using Coin's text syntax; works for unwrapped node types."""
    field = node.getField(name)
    if field is None:
        return False
    return bool(field.set(str(value)))


def type_name(node):
    return node.getTypeId().getName().getString()


def find_child(group, name):
    """Direct child of ``group`` with the given node name."""
    for i in range(group.getNumChildren()):
        child = group.getChild(i)
        if child.getName().getString() == name:
            return child
    return None


def find_child_of_type(group, wanted):
    for i in range(group.getNumChildren()):
        child = group.getChild(i)
        if type_name(child) == wanted:
            return child
    return None


def skip_bounding_group():
    """Group whose content is ignored by "fit all" and by bounding box queries."""
    node = new_node('SoSkipBoundingGroup')
    if node is None:
        return coin.SoGroup()
    set_field(node, 'mode', 'EXCLUDE_BBOX')
    return node


class SceneParts:
    """The parts of a view's scene graph the workbench hooks into.

    FreeCAD 26.3:    getSceneGraph() -> Separator [ Group(view lights), SoFCUnifiedSelection ]
    FreeCAD 1.0/1.1: getSceneGraph() -> SoFCUnifiedSelection

    Never rely on child positions: look the nodes up.
    """

    def __init__(self, view):
        self.view = view
        self.scene = view.getSceneGraph()
        self.selection = None      # SoFCUnifiedSelection: holds every view provider
        self.parent = None         # direct parent of the selection root (possibly our shadow group)

        if type_name(self.scene) == SELECTION_ROOT_TYPE:
            self.selection = self.scene
            self.parent = self._parent_of(self.selection)
            return

        search = coin.SoSearchAction()
        search.setType(coin.SoType.fromName(SELECTION_ROOT_TYPE))
        search.setInterest(coin.SoSearchAction.FIRST)
        search.apply(self.scene)
        path = search.getPath()
        if path is None:
            return
        self.selection = path.getTail()
        self.parent = path.getNodeFromTail(1)

    @property
    def light_host(self):
        """Group our lights are added to, as its first child.

        It is the selection root itself, in front of every view provider: a
        light only affects what comes after it, and this is also the node
        FreeCAD renders for saved images and thumbnails.
        """
        return self.selection

    def _parent_of(self, node):
        try:
            root = self.view.getViewer().getSoRenderManager().getSceneGraph()
        except Exception:
            return None
        search = coin.SoSearchAction()
        search.setNode(node)
        search.setInterest(coin.SoSearchAction.FIRST)
        search.apply(root)
        path = search.getPath()
        if path is None or path.getLength() < 2:
            return None
        return path.getNodeFromTail(1)

    def valid(self):
        return self.selection is not None


def node_address(node):
    """C++ address of a Coin node, usable to tell whether two wrappers are the same node."""
    if node is None:
        return 0
    try:
        return int(node.this)
    except Exception:
        return id(node)


def same_node(a, b):
    return node_address(a) == node_address(b)


def set_children(group, nodes):
    """Make ``nodes`` the children of ``group``; leaves the graph untouched if already so."""
    current = [group.getChild(i) for i in range(group.getNumChildren())]
    if len(current) == len(nodes) and all(same_node(a, b) for a, b in zip(current, nodes)):
        return False
    for node in nodes:      # keep alive the ones only this group was holding
        node.ref()
    group.removeAllChildren()
    for node in nodes:
        group.addChild(node)
        node.unref()
    return True


def viewport_size(view):
    """Viewport size in device pixels."""
    try:
        size = view.getViewer().getSoRenderManager().getViewportRegion().getViewportSizePixels()
        return int(size[0]), int(size[1])
    except Exception:
        w, h = view.getSize()
        return int(w), int(h)


# Children of FreeCAD's selection root that are not model geometry.  Besides
# not being "the scene", the first one holds nodes that make Coin draw paths
# *after* the frame (selection drawn on top): such nodes must never be traversed
# by an off-screen pass, see SceneFX/ambient_occlusion.py.
NON_GEOMETRY_NAMES = ('GroupOnTop', 'EditingRoot', 'RootDimensions',
                      'DisplayToolsLights')
OBJECT_GROUP_NAME = 'ObjectGroup'
NON_GEOMETRY_TYPES = ('EventCallback', 'TransformSeparator', 'Environment',
                      'DirectionalLight', 'PointLight', 'SpotLight', 'ShadowDirectionalLight',
                      'ShadowSpotLight')


def helper_roots(doc):
    """Addresses of the root nodes of this workbench's helpers (lights, grids) in ``doc``."""
    roots = {}
    if doc is None:
        return roots
    try:
        objects = doc.Objects
    except ReferenceError:
        return roots
    for obj in objects:
        proxy = getattr(obj, 'Proxy', None)
        kind = None
        if getattr(proxy, 'isDisplayToolsLight', False):
            kind = 'light'
        elif getattr(proxy, 'type', None) == 'DynamicGrid':
            kind = 'grid'
        if kind is None:
            continue
        try:
            roots[node_address(obj.ViewObject.RootNode)] = kind
        except Exception:
            pass
    return roots


# Display modes that draw no faces: Transparency has no effect on them.
_FACELESS_MODES = ('Wireframe', 'Points')


def _shows_faces(obj, vo):
    """``obj`` draws faces, the only thing its Transparency acts on.

    A sketch (or any wire, or an object shown as wireframe / points) can carry a
    Transparency left over from an old file: it changes nothing on screen, so it
    must not take its Body out of the ambient occlusion."""
    if getattr(vo, 'DisplayMode', '') in _FACELESS_MODES:
        return False
    try:
        if obj.isDerivedFrom('Sketcher::SketchObject'):
            return False
    except Exception:
        pass
    shape = getattr(obj, 'Shape', None)
    if shape is None:
        return True                     # meshes, points...: keep the old rule
    try:
        if shape.isNull():
            return False
        try:
            return shape.countElement('Face') > 0
        except Exception:
            return len(shape.Faces) > 0
    except Exception:
        return True


def _see_through(obj):
    """``obj`` itself is shown transparent (its own faces, not those of what it holds)."""
    try:
        vo = obj.ViewObject
        return bool(vo is not None and vo.Visibility and getattr(vo, 'Transparency', 0) > 0
                    and _shows_faces(obj, vo))
    except Exception:
        return False


def transparent_switches():
    """Addresses of the display-mode switches of the see-through objects, in every
    document: a link shows the switch of the object it links to (often in another
    file), so this finds a transparent part wherever it is drawn."""
    switches = set()
    for doc in list(FreeCAD.listDocuments().values()):
        try:
            objects = doc.Objects
        except ReferenceError:
            continue
        for obj in objects:
            if _see_through(obj):
                try:
                    switches.add(node_address(obj.ViewObject.SwitchNode))
                except Exception:
                    pass
    return switches


def _groups_above(root, wrapper):
    """Addresses of the groups on every path from ``root`` down to ``wrapper``.

    Read while the search action is still alive: the paths belong to it, and
    once it is gone they are empty (pivy does not keep them)."""
    search = coin.SoSearchAction()
    search.setNode(wrapper)
    search.setInterest(coin.SoSearchAction.ALL)
    search.setSearchingAll(True)
    search.apply(root)
    paths = search.getPaths()
    groups = set()
    for i in range(paths.getLength()):
        path = paths[i]
        for j in range(path.getLength() - 1):
            groups.add(node_address(path.getNode(j)))
    return groups


def without(root, switches, annotations=False):
    """``root``, or a copy of the groups above the nodes ``switches`` (addresses) with
    those nodes left out: the rest of the scene is shared, not copied.  Used to take a
    transparent part out of a pass without taking out the Part / assembly holding it.
    With ``annotations`` the SoAnnotation nodes are left out too (see
    ``geometry_nodes``).  Returns None when nothing is left.

    Polled several times a second (view_rig._watch): the search of the whole tree runs
    again only when the document changed (``forget_copies``) or a group on the way to a
    transparent part changed its children; hovering a face changes neither."""
    if not switches and not annotations:
        return root
    address = node_address(root)
    key = (address, bool(annotations))
    stamp = (_generation, frozenset(switches))
    known = _seen.get(key)
    if known is not None and known[0] == stamp and known[2] == _describe(root, known[1]):
        return known[3]
    found, above = _search(root, switches, annotations)
    if not found:
        result = root
    elif address in found:
        result = None
    else:
        result = _copy(root, found, above)
    _seen[key] = (stamp, above, _describe(root, above), result)
    return result


def forget_copies():
    """The document changed (objects added, removed, regrouped, undo...): search again."""
    global _generation
    _generation += 1
    _seen.clear()


def generation():
    """Bumped whenever the document changed in a way ``forget_copies`` is told about."""
    return _generation


def _search(root, switches, annotations=False):
    """The switches of ``switches`` (and the annotations, if asked) under ``root``
    and the groups above them."""
    found = {}                          # address -> wrapper
    kinds = []
    if switches:
        kinds.append((coin.SoSwitch, lambda node: node_address(node) in switches))
    if annotations:
        kinds.append((coin.SoAnnotation, lambda node: True))
    for kind, wanted in kinds:
        # annotations can sit inside a node kit (the lock of a grounded joint is in
        # FreeCAD's SoShapeScale): searched there too, and the whole kit is left out,
        # since a kit's parts cannot be copied like the children of a group
        into_kits = kind is coin.SoAnnotation
        searching_kits = coin.SoBaseKit.isSearchingChildren()
        search = coin.SoSearchAction()
        search.setType(kind.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.setSearchingAll(True)
        if into_kits:
            coin.SoBaseKit.setSearchingChildren(True)
        try:
            search.apply(root)
        finally:
            coin.SoBaseKit.setSearchingChildren(searching_kits)
        paths = search.getPaths()
        for i in range(paths.getLength()):
            path = paths[i]
            tail = path.getTail()
            if not wanted(tail):
                continue
            if into_kits:
                for j in range(path.getLength()):
                    if path.getNode(j).isOfType(coin.SoBaseKit.getClassTypeId()):
                        tail = path.getNode(j)
                        break
            found[node_address(tail)] = tail
    above = set()
    for wrapper in found.values():
        above |= _groups_above(root, wrapper)
    return found, above


def _describe(root, above):
    """What the groups in ``above`` hold and show now: cheap, it walks only them."""
    key = []

    def walk(node):
        if node_address(node) not in above:
            return
        children = [node.getChild(i) for i in range(node.getNumChildren())]
        which = node.whichChild.getValue() \
            if node.isOfType(coin.SoSwitch.getClassTypeId()) else None
        key.append((node_address(node), which, tuple(node_address(c) for c in children)))
        for child in children:
            walk(child)
    walk(root)
    return tuple(key)


def _copy(node, found, above):
    address = node_address(node)
    if address in found:
        return None
    if address not in above:
        return node                     # shared as it is
    if node.isOfType(coin.SoSwitch.getClassTypeId()):
        group = coin.SoGroup()          # keep what the switch shows now
        which = node.whichChild.getValue()
        if which == coin.SO_SWITCH_ALL:
            children = range(node.getNumChildren())
        elif 0 <= which < node.getNumChildren():
            children = [which]
        else:
            children = []
    else:
        group = coin.SoSeparator() if node.isOfType(coin.SoSeparator.getClassTypeId()) \
            else coin.SoGroup()
        children = range(node.getNumChildren())
    for i in children:
        child = _copy(node.getChild(i), found, above)
        if child is not None:
            group.addChild(child)
    return group


_seen = {}          # (root address, annotations) -> (stamp, groups above, their description, result)
_generation = 0     # bumped by forget_copies


def geometry_nodes(view, doc=None, skip=('light', 'grid'), skip_transparent=False,
                   skip_annotations=False):
    """The view provider roots under the selection root: what the model is made of.

    ``skip`` lists the kinds of helpers of this workbench to leave out;
    ``skip_transparent`` leaves out the objects shown see-through, and only them: a
    Part or an assembly holding one keeps its other parts (see ``without``).

    ``skip_annotations`` leaves out the SoAnnotation nodes (the joint markers of an
    assembly, for one) for the passes drawn in the middle of the frame, like the
    shadow maps.  An annotation met there queues a path to be drawn at the end of
    the frame that starts at the pass's own scene instead of at the root of the
    view; Coin replays all queued paths from the root of the first one, so the
    other queued paths (light gizmos, shadow catcher) are lost or, in other
    cases, FreeCAD crashes (see "Crash to avoid" in ambient_occlusion.py).
    """
    parts = SceneParts(view)
    if parts.selection is None:
        return []
    helpers = helper_roots(doc)
    clear = transparent_switches() if skip_transparent else set()
    nodes = []

    def collect(group):
        for i in range(group.getNumChildren()):
            child = group.getChild(i)
            name = child.getName().getString()
            if name == OBJECT_GROUP_NAME:
                collect(child)          # FreeCAD 26.3+: view providers live in here
                continue
            if name in NON_GEOMETRY_NAMES or type_name(child) in NON_GEOMETRY_TYPES:
                continue
            address = node_address(child)
            if helpers.get(address) in skip:
                continue
            if clear or skip_annotations:
                child = without(child, clear, skip_annotations)
                if child is None:
                    continue
            nodes.append(child)

    collect(parts.selection)
    return nodes


def part_sizes(view, doc=None, limit=500):
    """Diagonals of the faces of every part of the model shown by the view (one
    value per face set: a solid, a mesh...), where the part really is drawn, so
    the parts inside an assembly or a link count one by one.  Like
    ``scene_bound_box``, the lights and grids of this workbench are left out.
    At most ``limit`` parts are measured, spread over the model."""
    w, h = viewport_size(view)
    region = coin.SbViewportRegion(max(w, 1), max(h, 1))
    sizes = []
    for node in geometry_nodes(view, doc):
        search = coin.SoSearchAction()
        search.setType(coin.SoIndexedFaceSet.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.apply(node)
        paths = search.getPaths()       # read while the search is alive
        count = paths.getLength()
        step = max(1, count // max(limit - len(sizes), 1))
        for i in range(0, count, step):
            action = coin.SoGetBoundingBoxAction(region)
            action.apply(paths[i])
            box = action.getBoundingBox()
            if box.isEmpty():
                continue
            lo = box.getMin()
            hi = box.getMax()
            size = math.sqrt(sum((hi[k] - lo[k]) ** 2 for k in range(3)))
            if math.isfinite(size) and 0 < size < 1e30:
                sizes.append(size)
        if len(sizes) >= limit:
            break
    return sizes


def scene_bound_box(view, doc=None):
    """Bounding box (xmin, ymin, zmin, xmax, ymax, zmax) of the model shown by the view.

    Measured on the Coin scene graph, so it is exactly what is on screen:
    hidden objects do not count, objects inside Parts / Bodies / Links are
    taken where they really are, and meshes, points, etc. are included.
    The lights and grids of this workbench (in ``doc``) are left out.
    Returns None for an empty scene.
    """
    w, h = viewport_size(view)
    region = coin.SbViewportRegion(max(w, 1), max(h, 1))
    total = coin.SbBox3f()
    for node in geometry_nodes(view, doc):
        action = coin.SoGetBoundingBoxAction(region)
        action.apply(node)
        box = action.getBoundingBox()
        if not box.isEmpty():
            total.extendBy(box)
    if total.isEmpty():
        return None
    lo = total.getMin()
    hi = total.getMax()
    values = (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])
    if any(abs(v) > 1e30 for v in values):
        return None
    return values
