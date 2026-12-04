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


# Nodes drawn over the model that the passes drawing the model again (shadow
# maps, ambient occlusion) leave out: {address: node}.  The reflections
# blend a shaded copy over the faces; in a pass that writes depths their
# shader would write colours.
_overlays = {}


def add_overlay(node):
    """Leave ``node`` out of the shadow and ambient occlusion passes."""
    _overlays[node_address(node)] = node
    forget_copies()


def drop_overlay(node):
    if _overlays.pop(node_address(node), None) is not None:
        forget_copies()


def transparent_switches():
    """The display-mode switches of the see-through objects, in every document, as
    {address: node}: a link shows the switch of the object it links to (often in
    another file), so this finds a transparent part wherever it is drawn."""
    switches = {}
    for doc in list(FreeCAD.listDocuments().values()):
        try:
            objects = doc.Objects
        except ReferenceError:
            continue
        for obj in objects:
            if _see_through(obj):
                try:
                    node = obj.ViewObject.SwitchNode
                    switches[node_address(node)] = node
                except Exception:
                    pass
    return switches


def without(root, switches, annotations=False, scaled=False):
    """``root``, or a copy of the groups above the nodes ``switches`` ({address: node})
    with those nodes left out: the rest of the scene is shared, not copied.  Used to
    take a transparent part out of a pass without taking out the Part / assembly
    holding it.  With ``annotations`` the SoAnnotation nodes are left out too, and
    with ``scaled`` the nodes that size themselves for the view (see
    ``geometry_nodes``).  Returns None when nothing is left.

    Transparent parts and scaled nodes are looked for only where the switches show
    them now, as Coin draws them: an assembly hides thousands of scaled nodes (the
    Origin of every part).  Annotations are looked for behind hidden switches too:
    a part shared as it is would show a hidden one as soon as its switch turns,
    before the next check, and an annotation in a shadow pass crashes Coin.

    Polled several times a second (view_rig._watch), so the answer is kept and
    checked again cheaply: Coin gives a node a new id whenever anything below it
    changes, and only the parts with a new id are looked at again (hovering a face
    changes a few).  The whole tree is searched again when the document changed
    (``forget_copies``), when a group copied here changed its children or what it
    shows, or when a part shared as it is now holds something to leave out (a link
    that shows its object only once drawn, for one)."""
    if not switches and not annotations and not scaled:
        return root
    key = (node_address(root), bool(annotations), bool(scaled))
    stamp = (_generation, frozenset(switches))
    targets = _targets(switches, annotations, scaled)
    known = _seen.get(key)
    if known is not None and known.stamp == stamp and known.matches(root, targets):
        return known.result
    copy = _Copy(stamp)
    for target in targets:
        copy.found |= _chains(root, *target)
    for chain in copy.found:
        copy.above.update(chain[:i] for i in range(len(chain)))
    copy.result = copy.build(root, ())
    _seen[key] = copy
    return copy.result


def forget_copies():
    """The document changed (objects added, removed, regrouped, undo...): search again."""
    global _generation
    _generation += 1
    _seen.clear()


def generation():
    """Bumped whenever the document changed in a way ``forget_copies`` is told about."""
    return _generation


def _shape_scale_type():
    """FreeCAD's SoShapeScale (a node kit), or None where there is none."""
    try:
        kind = coin.SoType.fromName(coin.SbName('SoShapeScale'))
        return None if kind.isBad() else kind
    except Exception:
        return None


def _targets(switches, annotations, scaled):
    """What to look for, as (type, node, look inside node kits, look behind hidden
    switches too) for ``_chains``."""
    targets = [(None, node, False, False) for node in switches.values()]
    if annotations:
        # annotations can sit inside a node kit (the lock of a grounded joint is
        # in FreeCAD's SoShapeScale): searched there too, and the whole kit is
        # left out, since a kit's parts cannot be copied like a group's children
        targets.append((coin.SoAnnotation.getClassTypeId(), None, True, True))
    shape_scale = _shape_scale_type() if scaled else None
    if shape_scale is not None:
        # inside kits too: the axes and planes of an Origin are SoShapeScale kits
        # inside FreeCAD's SoFCPlacementIndicatorKit
        targets.append((shape_scale, None, True, False))
    return targets


def _search(root, kind, node, into_kits, hidden, every=True):
    """Coin's search for ``node`` or the nodes of type ``kind`` under ``root`` (with
    ``hidden``, also behind the switches that hide them; ``every`` place, or the
    first).  Returns the action: the paths found belong to it."""
    search = coin.SoSearchAction()
    if node is not None:
        search.setNode(node)
    else:
        search.setType(kind)
    search.setInterest(coin.SoSearchAction.ALL if every else coin.SoSearchAction.FIRST)
    search.setSearchingAll(hidden)
    searching_kits = coin.SoBaseKit.isSearchingChildren()
    coin.SoBaseKit.setSearchingChildren(into_kits)
    try:
        search.apply(root)
    finally:
        coin.SoBaseKit.setSearchingChildren(searching_kits)
    return search


def _chains(root, kind, node, into_kits, hidden):
    """Where the nodes looked for are under ``root``, each place as the chain of
    child indices leading there.  A path into a node kit ends at the outermost kit
    (Coin hides the parts of a kit in a path).  Indices, not nodes: asking pivy for
    a node costs about 70 us, for an index well under 1 us, and a large assembly
    has thousands of places, each some 25 levels deep."""
    search = _search(root, kind, node, into_kits, hidden)
    paths = search.getPaths()
    chains = set()
    for i in range(paths.getLength()):
        path = paths[i]
        chains.add(tuple(path.getIndex(j) for j in range(1, path.getLength())))
    return chains


def _holds(node, targets):
    """Something of ``targets`` is under ``node``."""
    for kind, wanted, into_kits, hidden in targets:
        if _search(node, kind, wanted, into_kits, hidden, False).getPath() is not None:
            return True
    return False


def _shown(node, count):
    """Indices of the children of ``node`` Coin draws now."""
    if not node.isOfType(coin.SoSwitch.getClassTypeId()):
        return range(count)
    which = node.whichChild.getValue()
    if which == coin.SO_SWITCH_ALL:
        return range(count)
    return [which] if 0 <= which < count else []


class _Copy:
    """A copy made by ``without`` and what is needed to check it against the scene."""

    def __init__(self, stamp):
        self.stamp = stamp
        self.found = set()      # chains of the nodes left out
        self.above = set()      # chains of the groups on the way to them: copied
        self.ids = {}           # chain -> node id when last seen (groups above, shared parts)
        self.listing = {}       # chain of a group above -> (whichChild, child addresses)
        self.result = None

    def _list(self, node):
        children = [node.getChild(i) for i in range(node.getNumChildren())]
        which = node.whichChild.getValue() \
            if node.isOfType(coin.SoSwitch.getClassTypeId()) else None
        return children, (which, tuple(node_address(child) for child in children))

    def build(self, node, chain):
        if chain in self.found:
            return None
        self.ids[chain] = node.getNodeId()
        if chain not in self.above:
            return node                     # shared as it is
        children, self.listing[chain] = self._list(node)
        # a switch becomes a group holding what it shows now
        group = coin.SoSeparator() if node.isOfType(coin.SoSeparator.getClassTypeId()) \
            else coin.SoGroup()
        for i in _shown(node, len(children)):
            child = self.build(children[i], chain + (i,))
            if child is not None:
                group.addChild(child)
        return group

    def matches(self, node, targets, chain=()):
        """The copy still matches the scene under ``node``."""
        if chain in self.found:
            return True
        node_id = node.getNodeId()
        if self.ids.get(chain) == node_id:
            return True                     # nothing below changed
        if chain not in self.above:
            if _holds(node, targets):
                return False
        else:
            children, listing = self._list(node)
            if listing != self.listing.get(chain):
                return False
            for i in _shown(node, len(children)):
                if not self.matches(children[i], targets, chain + (i,)):
                    return False
        self.ids[chain] = node_id
        return True


_seen = {}          # (root address, annotations, scaled) -> _Copy
_generation = 0     # bumped by forget_copies


def geometry_nodes(view, doc=None, skip=('light', 'grid'), skip_transparent=False,
                   skip_annotations=False, skip_scaled=False):
    """The view provider roots under the selection root: what the model is made of.

    ``skip`` lists the kinds of helpers of this workbench to leave out;
    ``skip_transparent`` leaves out the objects shown see-through, and only them: a
    Part or an assembly holding one keeps its other parts (see ``without``).

    ``skip_scaled`` leaves out FreeCAD's SoShapeScale kits, which keep a constant
    size on screen (the axes and planes of an Origin, the markers of a joint).
    Each time one is drawn it sets its scale for the view it is drawn in; drawn
    again by a pass with another camera or viewport (shadow maps, the shadow
    catcher, the occlusion's depth) it sets another one, and every change asks
    the view for a new frame: the view redrew without end while still.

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
    clear = transparent_switches() if skip_transparent else {}
    clear.update(_overlays)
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
            if clear or skip_annotations or skip_scaled:
                child = without(child, clear, skip_annotations, skip_scaled)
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
