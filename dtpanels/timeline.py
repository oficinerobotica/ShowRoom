# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Feature timeline of a Part Design Body, along the bottom of the 3D view.

The features of the Body (``Body.Group``) in order, each with its tree
icon, as in the timeline of other CAD programs.  A sketch that a feature
uses is not a tile of its own: the feature carries a small counter, and a
click on it opens its sketches in a box above the bar (``groups``); a
sketch no feature uses stays in the row.  A click selects a
feature, a double click edits it, the right button opens a menu (edit,
roll to here, suppress), and the mouse resting on a tile draws what that
feature made (``feature_hint.py``).  The marker after the Tip can be
dragged, and the buttons on the right move it to the first solid feature,
one back, one forward or to the end: the model rolls back to the last
solid feature before it (``Body.Tip``, as Part Design's "Set tip").  The
line under the features is coloured up to the Tip; features after it are
drawn faded, suppressed ones crossed out, failed ones with a red dot.

The bar follows the active Body, or the Body of the selection, and keeps
the last one while nothing points elsewhere; the Body is folded in the
tree, since the bar shows its history.  It slides in and out (as long as
the floating panel's animation, ``PanelAnimMs``) and goes at once when
another tab, such as the Start page, covers its 3D view; not pinned, it
hides when the mouse leaves and leaves a small tab with the Body's name,
which brings it back.  It stays centred at the bottom of the view, as wide
as its features need up to the width its edges were dragged to
(preference ``TimelineWidth``), and scrolls past that; ``TimelineIcons``
sets the size of the tiles.

A light timer compares a small signature of the Body with what is drawn:
no document observer, since a GUI document observer crashed FreeCAD when
files were opened (see ``SceneFX/textures.py``).  Preference
``FeatureTimeline`` (off by default) switches the bar on; without Qt
Quick there is none.
"""
from __future__ import annotations

import contextlib
import os
from typing import Any

CURSOR_MS = 100     #: how often the mouse is looked at while the bar may hide
HIDE_DELAY_MS = 1500  #: the mouse is away this long before the bar hides
GRACE_MS = 1500     #: extra time a bar that just came back stays
EDGE_PX = 4         #: px from the bottom of the view that bring the bar back
MAX_ANIM_MS = 400   #: the bar never takes longer to slide in or out
ANIM_SLACK_MS = 40  #: the bar is hidden this long after its slide ends
POLL_MS = 400       #: how often the Body is compared with what is drawn
HINT_DELAY_MS = 120  #: the mouse rests this long on a tile before its hint
HINT_CACHE = 40     #: hints kept ready (features hovered recently)
TREE_SYNC_MS = 250  #: the tree opens to show a selection a moment later
MARGIN = 14         #: px between the bar and the edges of the 3D view
ICON_TILES = {'Small': 24, 'Medium': 30, 'Large': 38}  #: px of a feature tile
FRAME = 16          #: px of the bar around a tile (padding, counters, shadow)
DEFAULT_WIDTH = 760  #: px the bar may take until it is resized
PILL_HEIGHT = 30    #: px of the tab left by a hidden bar (with its shadow)
MIN_WIDTH = 220
TIP_TYPE = 'PartDesign::Feature'
SKETCH_TYPES = ('Sketcher::SketchObject',)
DATUM_PREFIX = 'PartDesign::'
DATUMS = ('Plane', 'Line', 'Point', 'CoordinateSystem', 'ShapeBinder',
          'SubShapeBinder')


# --------------------------------------------------------------- the body
def body_of(obj: Any) -> Any:
    """The Part Design Body ``obj`` is, or belongs to (None otherwise)."""
    if obj is None:
        return None
    if obj.TypeId == 'PartDesign::Body':
        return obj
    for parent in getattr(obj, 'InList', []):
        if parent.TypeId == 'PartDesign::Body' and obj in parent.Group:
            return parent
    return None


def features(body: Any) -> list[Any]:
    """The objects of ``body`` in timeline order (its origin left out)."""
    return [o for o in body.Group
            if not o.isDerivedFrom('App::Origin')
            and not o.isDerivedFrom('App::DatumElement')
            and not o.isDerivedFrom('App::OriginFeature')]


def kind_of(obj: Any) -> str:
    """'solid', 'sketch', 'datum' or 'other': how the bar draws ``obj``."""
    if obj.TypeId in SKETCH_TYPES:
        return 'sketch'
    if obj.isDerivedFrom(TIP_TYPE):
        return 'solid'
    if obj.TypeId.replace(DATUM_PREFIX, '') in DATUMS:
        return 'datum'
    return 'other'


SUBTRACTIVE = ('Pocket', 'Groove', 'Hole')
VOLUME_TOLERANCE = 1e-6     #: mm³ a dress-up must add or remove to count
_volume_change: dict[tuple, str] = {}   # dress-ups already measured


def _changed_volume(obj: Any) -> str:
    """'add' or 'sub': what a dress-up (fillet, chamfer...) did to the volume.

    The same dress-up adds on an inside edge and removes on an outside
    one: the two volumes tell.  Measured once per shape."""
    base = getattr(obj, 'BaseFeature', None)
    shape = obj.Shape
    if base is None or shape.isNull() or base.Shape.isNull():
        return ''
    key = (obj.Document.Name, obj.Name, shape.hashCode(),
           base.Shape.hashCode())
    if key not in _volume_change:
        if len(_volume_change) > 500:
            _volume_change.clear()
        change = shape.Volume - base.Shape.Volume
        _volume_change[key] = '' if abs(change) < VOLUME_TOLERANCE \
            else 'add' if change > 0 else 'sub'
    return _volume_change[key]


def operation_of(obj: Any) -> str:
    """'add' or 'sub' for a feature that adds or removes material, else ''."""
    if obj.isDerivedFrom('PartDesign::DressUp'):
        return _changed_volume(obj)
    if obj.isDerivedFrom('PartDesign::Transformed'):     # patterns, mirror
        originals = [o for o in getattr(obj, 'Originals', [])
                     if o is not obj]
        return operation_of(originals[0]) if originals else ''
    if not hasattr(obj, 'AddSubShape'):
        return ''
    op = getattr(obj, 'Operation', None)        # FreeCAD 26.3 and later
    if isinstance(op, str):
        return 'add' if op == 'Union' else 'sub'
    name = obj.TypeId.replace(DATUM_PREFIX, '')
    return 'sub' if name in SUBTRACTIVE or name.startswith('Subtractive') \
        else 'add'


def failed(obj: Any) -> bool:
    """True when ``obj`` failed its last recompute."""
    state = getattr(obj, 'State', [])
    return 'Invalid' in state or 'Error' in state


def tip_index(items: list[Any], tip: Any) -> int:
    """Index of the Tip in ``items``; -1 when the Body has no Tip."""
    return items.index(tip) if tip in items else -1


def tip_at(items: list[Any], slot: int) -> Any:
    """The last solid feature before ``slot`` (None: the empty Body)."""
    for obj in reversed(items[:max(slot, 0)]):
        if kind_of(obj) == 'solid':
            return obj
    return None


def groups(items: list[Any]) -> dict[str, list[int]]:
    """{feature name: indices of the sketches it uses} for ``items``.

    A sketch belongs to the first feature after it that uses it (a
    profile, a section, a spine...); a sketch no feature uses belongs to
    none and stays in the row."""
    out: dict[str, list[int]] = {}
    taken: set[int] = set()
    for obj in items:
        if kind_of(obj) == 'sketch':
            continue
        used = {o.Name for o in getattr(obj, 'OutList', [])}
        for i, other in enumerate(items):
            if i not in taken and kind_of(other) == 'sketch' \
                    and other.Name in used:
                taken.add(i)
                out.setdefault(obj.Name, []).append(i)
    return out


def rows(items: list[Any]) -> tuple[list[int], dict[str, list[int]]]:
    """(indices of the tiles of the row, groups): the sketches of a group
    are not in the row."""
    grouped = groups(items)
    inside = {i for members in grouped.values() for i in members}
    return [i for i in range(len(items)) if i not in inside], grouped


def signature(body: Any, selected: set[str]) -> tuple:
    """What the bar shows of ``body``: a change means a redraw."""
    items = features(body)
    return (body.Document.Name, body.Name, body.Label,
            getattr(body.Tip, 'Name', None),
            tuple((o.Name, o.Label, bool(getattr(o, 'Suppressed', False)),
                   failed(o), o.Name in selected) for o in items),
            tuple(sorted((k, tuple(v)) for k, v in groups(items).items())))


# --------------------------------------------------------------- the bridge
def _qt() -> tuple[Any, Any, Any]:
    from PySide import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


QtCore = _qt()[0]


class TimelineBridge(QtCore.QObject):
    """The Body as QML sees it, and what QML can ask for."""

    changed = QtCore.Signal()
    showingChanged = QtCore.Signal()
    pinnedChanged = QtCore.Signal()
    pillChanged = QtCore.Signal()

    def __init__(self, manager: _Manager) -> None:
        super().__init__()
        from dtpanels.bridge import make_theme
        self.manager = manager
        self._theme = make_theme()
        self._items: list[dict] = []
        self._title = ''
        self._body_icon = ''
        self._tip = -1
        self._row: list[int] = []       # feature index of each tile of the row
        from Utils import prefs
        self._tile = ICON_TILES.get(prefs.get('TimelineIcons'), ICON_TILES['Medium'])
        self._anim_ms = max(0, min(prefs.get('PanelAnimMs'), MAX_ANIM_MS))
        self._showing = False
        self._pill = False

    @property
    def showing(self) -> bool:
        """True while the bar is on screen or sliding in."""
        return self._showing

    def set_showing(self, on: bool) -> None:
        """Slide the bar in (True) or out (False)."""
        if on != self._showing:
            self._showing = on
            self.showingChanged.emit()

    @property
    def pill_shown(self) -> bool:
        """True while the bar is hidden and only its tab is left."""
        return self._pill

    def set_pill(self, on: bool) -> None:
        """Show (True) or remove the tab a hidden bar leaves."""
        if on != self._pill:
            self._pill = on
            self.pillChanged.emit()

    def show_body(self, body: Any, selected: set[str]) -> None:
        """Rebuild the list of items for ``body``."""
        from dtpanels.properties import _icon_file
        items = features(body)
        row, grouped = rows(items)

        def tile(i: int) -> dict:
            o = items[i]
            return dict(name=o.Name, label=o.Label, kind=kind_of(o),
                        op=operation_of(o), icon=_url(_icon_file(o)), feature=i,
                        suppressed=bool(getattr(o, 'Suppressed', False)),
                        canSuppress=hasattr(o, 'Suppressed'),
                        failed=failed(o), selected=o.Name in selected)
        self._row = row
        tip = tip_index(items, body.Tip)
        self._tip = row.index(tip) if tip in row else -1
        self._items = []
        for i in row:
            entry = tile(i)
            entry['sketches'] = [tile(j) for j in grouped.get(items[i].Name, [])]
            entry['count'] = len(entry['sketches'])
            self._items.append(entry)
        self._title = body.Label
        self._body_icon = _url(_icon_file(body))
        self.changed.emit()

    theme = QtCore.Property('QVariantMap', lambda self: self._theme,
                            constant=True)
    items = QtCore.Property('QVariantList', lambda self: self._items,
                            notify=changed)
    title = QtCore.Property(str, lambda self: self._title, notify=changed)
    bodyIcon = QtCore.Property(str, lambda self: self._body_icon,
                               notify=changed)
    tip = QtCore.Property(int, lambda self: self._tip, notify=changed)
    tile = QtCore.Property(int, lambda self: self._tile, constant=True)
    animMs = QtCore.Property(int, lambda self: self._anim_ms, constant=True)
    visible = QtCore.Property(bool, lambda self: self._showing,
                              notify=showingChanged)
    pinned = QtCore.Property(bool, lambda self: self.manager.pinned,
                             notify=pinnedChanged)
    pinIcon = QtCore.Property(str, lambda self: self._pin_icon(),
                              notify=pinnedChanged)
    pill = QtCore.Property(bool, lambda self: self._pill, notify=pillChanged)

    def _pin_icon(self) -> str:
        import base64

        from dtpanels.floating import pin_svg
        on = self.manager.pinned
        svg = pin_svg(on, self._theme['accent' if on else 'muted'])
        return 'data:image/svg+xml;base64,' + \
            base64.b64encode(svg.encode()).decode()

    @QtCore.Slot()
    def togglePin(self) -> None:  # noqa: D102,N802
        self.manager.later(
            lambda: self.manager.set_pinned(not self.manager.pinned))

    @QtCore.Slot(int)
    def select(self, index: int) -> None:  # noqa: D102
        self.manager.later(lambda: self.manager.select(index))

    @QtCore.Slot(int)
    def edit(self, index: int) -> None:  # noqa: D102
        self.manager.later(lambda: self.manager.edit(index))

    @QtCore.Slot(int)
    def menu(self, index: int) -> None:  # noqa: D102
        self.manager.later(lambda: self.manager.menu(index))

    @QtCore.Slot(int)
    def resizeTo(self, width: int) -> None:  # noqa: D102,N802
        self.manager.width = int(width)
        self.manager.place()

    @QtCore.Slot()
    def keepWidth(self) -> None:  # noqa: D102,N802
        from Utils import prefs
        if self.manager.quick is not None:     # the width asked for: the
            prefs.set('TimelineWidth',          # bar may show it narrower
                      self.manager.width or self.manager.quick.width())

    @QtCore.Slot(int)
    def rollTo(self, slot: int) -> None:  # noqa: D102,N802
        """``slot`` counts the tiles of the row, not the features."""
        row = self._row
        target = row[slot - 1] + 1 if 0 < slot <= len(row) else 0
        if slot > len(row):
            target = len(features(self.manager.body)) if self.manager.body else 0
        self.manager.later(lambda: self.manager.roll_to(target))

    closeGroup = QtCore.Signal()    #: a click outside the bar closes the group

    @QtCore.Slot(int)
    def setAbove(self, height: int) -> None:  # noqa: D102,N802
        """Room above the bar for an open group of sketches (px)."""
        if self.manager.above != int(height):
            self.manager.above = int(height)
            self.manager.watch_clicks(self.manager.above > 0)
            self.manager.place()

    @QtCore.Slot(int, int)
    def setSizes(self, natural: int, pill: int) -> None:
        """The width that shows every feature, the width of the tab (px)."""
        manager = self.manager
        if (manager.natural, manager.pill_width) != (int(natural), int(pill)):
            manager.natural, manager.pill_width = int(natural), int(pill)
            manager.later(manager.place)

    @QtCore.Slot(int)
    def step(self, direction: int) -> None:  # noqa: D102
        self.manager.later(lambda: self.manager.step(direction))

    @QtCore.Slot(int)
    def hint(self, index: int) -> None:  # noqa: D102
        self.manager.hint(index)


def _bar_widget(QtQuickWidgets: Any) -> type:  # noqa: N803
    """A QQuickWidget that lets no mouse event through to the 3D view.

    An event the QML leaves unaccepted (the release of a right click on a
    tile) goes on to the parent widget: FreeCAD's navigation opened its
    own menu too."""
    class TimelineWidget(QtQuickWidgets.QQuickWidget):
        def _swallow(self, base: Any, event: Any) -> None:
            base(self, event)
            event.accept()

        def mousePressEvent(self, event: Any) -> None:  # noqa: N802,D102
            self._swallow(QtQuickWidgets.QQuickWidget.mousePressEvent, event)

        def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802,D102
            self._swallow(QtQuickWidgets.QQuickWidget.mouseReleaseEvent,
                          event)

        def mouseDoubleClickEvent(self, event: Any) -> None:  # noqa: N802,D102
            self._swallow(QtQuickWidgets.QQuickWidget.mouseDoubleClickEvent,
                          event)

        def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802,D102
            self._swallow(QtQuickWidgets.QQuickWidget.mouseMoveEvent, event)

        def wheelEvent(self, event: Any) -> None:  # noqa: N802,D102
            self._swallow(QtQuickWidgets.QQuickWidget.wheelEvent, event)

        def contextMenuEvent(self, event: Any) -> None:  # noqa: N802,D102
            event.accept()

    return TimelineWidget


class _OutsideClick(QtCore.QObject):
    """While a group of sketches is open: a click anywhere but on the bar
    closes it (the click still does what it does)."""

    def __init__(self, manager: _Manager) -> None:
        super().__init__()
        self.manager = manager

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802,D102
        if event.type() == QtCore.QEvent.MouseButtonPress:
            quick, bridge = self.manager.quick, self.manager.bridge
            if quick is not None and bridge is not None:
                try:
                    pos = event.globalPosition().toPoint()
                except AttributeError:          # Qt 5
                    pos = event.globalPos()
                if not quick.rect().contains(quick.mapFromGlobal(pos)):
                    # later: closing removes this very filter
                    self.manager.later(bridge.closeGroup.emit)
        return False


def _retire(quick: Any) -> None:
    try:
        quick.hide()
        quick.deleteLater()
    except RuntimeError:    # its 3D view was closed with it
        pass


def _rgb(hex_colour: str) -> tuple:
    value = hex_colour.lstrip('#')
    return tuple(int(value[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _url(path: str) -> str:
    return QtCore.QUrl.fromLocalFile(path).toString() if path else ''


# --------------------------------------------------------------- manager
class _Manager:
    """Finds the Body, keeps the bar in its 3D view, does what QML asks."""

    def __init__(self) -> None:
        self.quick: Any = None
        self.host: Any = None
        self.bridge: TimelineBridge | None = None
        self.body: Any = None
        self.shown: tuple | None = None
        self.collapsed: tuple | None = None    # the Body last collapsed
        self.was_selected = False
        self.width = 0          # px asked by dragging an edge, 0: preference
        self.natural = 0        # px that show every feature (QML says)
        self.pill_width = 0     # px of the tab a hidden bar leaves
        self.bar_span: tuple[int, int] | None = None   # where the bar was
        self.mdi: Any = None
        self.body_key: tuple | None = None
        from Utils import prefs
        self.pinned = prefs.get('TimelinePinned')
        self.tucked = False     # hidden by itself until the mouse comes back
        self.outside_ms = 0
        self.cursor_timer = QtCore.QTimer()
        self.cursor_timer.setInterval(CURSOR_MS)
        self.cursor_timer.timeout.connect(self._autohide)
        self.hint_index = -1
        self.hint_shown: tuple | None = None    # (scene graph, node)
        self.hints: dict[tuple, Any] = {}
        self.hint_timer = QtCore.QTimer()
        self.hint_timer.setSingleShot(True)
        self.hint_timer.setInterval(HINT_DELAY_MS)
        self.hint_timer.timeout.connect(self._show_hint)
        self.above = 0          # px over the bar: an open group of sketches
        self.click_filter: _OutsideClick | None = None
        self.timer = QtCore.QTimer()
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self._watch)

    # ----------------------------------------------------------- following
    def start(self) -> None:
        from Utils import prefs
        self.pinned = prefs.get('TimelinePinned')
        self.tucked = False
        self.timer.start()
        self.cursor_timer.start()
        self._watch()

    def stop(self) -> None:
        """Stop following; the bar slides out, then goes."""
        self.timer.stop()
        self.cursor_timer.stop()
        self.hint(-1)
        quick, bridge = self.quick, self.bridge
        if quick is not None and bridge.showing and quick.isVisible():
            self.quick, self.bridge, self.host, self.shown = (None,) * 4
            bridge.set_showing(False)
            timer = QtCore.QTimer(quick)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: _retire(quick))
            timer.start(bridge.animMs + ANIM_SLACK_MS)
        else:
            self._drop()
        self.body = None

    def later(self, job: Any, delay_ms: int = 0) -> None:
        """Run ``job`` on a later event-loop turn, never inside QML."""
        if self.quick is None:
            return
        timer = QtCore.QTimer(self.quick)       # dies with the bar
        timer.setSingleShot(True)
        timer.timeout.connect(job)
        timer.timeout.connect(timer.deleteLater)
        timer.start(delay_ms)

    def _wanted_body(self) -> Any:
        import FreeCAD as App
        import FreeCADGui as Gui
        doc = App.ActiveDocument
        if doc is None:
            return None
        view = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
        active = None
        if hasattr(view, 'getActiveObject'):
            active = view.getActiveObject('pdbody')
        if active is not None:
            return active
        for obj in Gui.Selection.getSelection(doc.Name):
            body = body_of(obj)
            if body is not None:
                return body
        if self.body is not None and self._alive(self.body) \
                and self.body.Document == doc:
            return self.body
        return None

    @staticmethod
    def _alive(obj: Any) -> bool:
        try:
            return obj.Document.getObject(obj.Name) is obj
        except Exception:   # noqa: BLE001 - a deleted object or document
            return False

    def _watch(self) -> None:
        try:
            self._follow()
        except Exception as error:  # noqa: BLE001 - timer boundary
            import FreeCAD as App
            App.Console.PrintError('ShowRoom: feature timeline: %s\n' % error)
            self.stop()

    def _follow(self) -> None:
        import FreeCADGui as Gui
        body = self._wanted_body()
        host = self._view_widget()
        if host is not None and not self._in_front(host):
            self._conceal(animated=False)   # the Start page or another view
            return
        if body is None or host is None:
            self._conceal(animated=True)
            self.body = body
            return
        key = (body.Document.Name, body.Name)
        new_body = key != self.body_key
        self.body, self.body_key = body, key
        if host is not self.host:
            self._drop()
            if not self._make(host):
                return
            new_body = True
        if new_body and not self.pinned:
            self._untuck()          # shows what it took up, then may hide
        if self.tucked:     # its tab: at once if the bar is not sliding out
            if self.quick.isHidden() or self.bridge.pill_shown:
                self._show_pill()
        else:
            self._reveal()
        selected = {o.Name for o in Gui.Selection.getSelection()}
        body_selected = body.Name in selected
        if key != self.collapsed:
            self.hints.clear()
        if key != self.collapsed or (body_selected and not self.was_selected):
            self.collapsed = key
            collapse(body)
        self.was_selected = body_selected
        shown = signature(body, selected)
        if shown != self.shown:
            self.shown = shown
            self.bridge.show_body(body, selected)
        self.place()

    def _in_front(self, host: Any) -> bool:
        """True while ``host``'s window is the one in front.

        The bar is drawn over the whole main window (it stays on top of
        its siblings), so it must go when another tab, such as the Start
        page, is in front of its 3D view."""
        import FreeCADGui as Gui
        main = Gui.getMainWindow()
        if host.window() is not main:       # an undocked 3D view
            return True
        try:
            sub = self.mdi.currentSubWindow() if self.mdi is not None \
                else None
        except RuntimeError:
            sub = self.mdi = None
        if self.mdi is None:
            self.mdi = main.findChild(_qt()[2].QMdiArea)
            sub = self.mdi.currentSubWindow() if self.mdi is not None \
                else None
        return sub is None or sub.isAncestorOf(host)

    # ----------------------------------------------------------- autohide
    def set_pinned(self, on: bool) -> None:
        """Pinned: the bar stays; not pinned: it hides when the mouse leaves."""
        from Utils import prefs
        self.pinned = on
        prefs.set('TimelinePinned', on)
        if self.bridge is not None:
            self.bridge.pinnedChanged.emit()
        self._untuck()

    def _untuck(self) -> None:
        self.outside_ms = -GRACE_MS
        if self.tucked:
            self.tucked = False
            if self.quick is not None:
                self._reveal()

    def _autohide(self) -> None:
        """Not pinned: hide the bar when the mouse stays away from it, and
        bring it back when the mouse comes to the tab it left, or touches
        the bottom of the view under where it was."""
        if self.pinned or self.quick is None:
            return
        try:
            _, QtGui, QtWidgets = _qt()
            host, bar = self.host, self.quick.geometry()
            pos = host.mapFromGlobal(QtGui.QCursor.pos())
            if self.tucked:
                left, right = self.bar_span or (bar.left(), bar.right())
                under = left - MARGIN <= pos.x() <= right + MARGIN
                edge = host.height() - EDGE_PX <= pos.y() <= host.height()
                on_tab = self.quick.isVisible() and self.bridge.pill_shown \
                    and bar.contains(pos)
                if (on_tab or (under and edge)) and self._in_front(host):
                    self._untuck()
                return
            if self.quick.isHidden():
                return
            if bar.adjusted(-4, -4, 4, 4).contains(pos):
                self.outside_ms = 0
                return
            if QtWidgets.QApplication.activePopupWidget() is not None or \
                    QtWidgets.QApplication.mouseButtons() != QtCore.Qt.NoButton:
                return              # a menu is open, something is dragged
            self.outside_ms += CURSOR_MS
            if self.outside_ms >= HIDE_DELAY_MS:
                self.tucked = True
                self.bar_span = (bar.left(), bar.right())
                self.bridge.closeGroup.emit()
                self._conceal(animated=True)
        except RuntimeError:        # the view went away: the poll will see
            pass

    def _reveal(self) -> None:
        if self.bridge.pill_shown:
            self.bridge.set_pill(False)
            self.place()
        if self.quick.isHidden():
            self.quick.show()
            self.quick.raise_()
        self.bridge.set_showing(True)

    def _show_pill(self) -> None:
        """The bar hid by itself: leave the tab that brings it back."""
        if self.quick is None or self.bridge.showing:
            return
        if not self.bridge.pill_shown:
            self.bridge.set_pill(True)
            self.place()
        if self.quick.isHidden():
            self.quick.show()
            self.quick.raise_()

    def _conceal(self, animated: bool) -> None:
        if self.quick is None:
            return
        self.hint(-1)
        self.bridge.set_showing(False)
        if animated:
            self.later(self._hide_widget,
                       self.bridge.animMs + ANIM_SLACK_MS)
        else:
            self._hide_widget()

    def _hide_widget(self) -> None:
        """Once the bar has slid out (unless it came back): hide it, or
        leave its tab if it hid by itself."""
        if self.quick is None or self.bridge.showing:
            return
        if self.tucked and self.body is not None and self._in_front(self.host):
            self._show_pill()
        else:
            self.bridge.set_pill(False)
            self.quick.hide()

    @staticmethod
    def _view_widget() -> Any:
        import FreeCADGui as Gui
        view = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
        return view.graphicsView() if hasattr(view, 'graphicsView') else None

    # ----------------------------------------------------------- the widget
    def _make(self, host: Any) -> bool:
        import FreeCAD as App
        from dtpanels import QML
        from dtpanels.bridge import QtQuickWidgets, quick_usable
        if not quick_usable():
            self.stop()
            return False
        bridge = TimelineBridge(self)
        quick = _bar_widget(QtQuickWidgets)(host)
        quick.setAttribute(QtCore.Qt.WA_AlwaysStackOnTop, True)
        quick.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        quick.setClearColor(QtCore.Qt.transparent)
        quick.setResizeMode(QtQuickWidgets.QQuickWidget.SizeRootObjectToView)
        quick.rootContext().setContextProperty('timeline', bridge)
        quick.setSource(QtCore.QUrl.fromLocalFile(
            os.path.join(QML, 'FeatureTimeline.qml')))
        if quick.status() != QtQuickWidgets.QQuickWidget.Ready:
            for err in quick.errors():
                App.Console.PrintWarning('ShowRoom QML: %s\n' % err.toString())
            quick.deleteLater()
            self.stop()
            return False
        bridge.setParent(quick)
        self.quick, self.bridge, self.host = quick, bridge, host
        self.shown = None
        quick.show()
        quick.raise_()
        return True         # _reveal() slides it in

    def _drop(self) -> None:
        self.hint(-1)
        quick, self.quick, self.bridge, self.host = self.quick, None, None, None
        self.shown = None
        self.above = 0
        self.watch_clicks(False)
        if quick is not None:
            _retire(quick)

    def watch_clicks(self, on: bool) -> None:
        """Watch the clicks of the whole application (on) or stop."""
        _, _, QtWidgets = _qt()
        app = QtWidgets.QApplication.instance()
        if on and self.click_filter is None:
            self.click_filter = _OutsideClick(self)
            app.installEventFilter(self.click_filter)
        elif not on and self.click_filter is not None:
            app.removeEventFilter(self.click_filter)
            self.click_filter.deleteLater()     # it may be running now
            self.click_filter = None

    def place(self) -> None:
        """Centre the bar at the bottom of the view.

        The centre never moves: the floating properties panel only makes
        the bar narrower, on both sides, while it covers one of them."""
        if self.quick is None or self.bridge is None:
            return
        from Utils import prefs
        host, scale = self.host, self.bridge.theme.get('s', 1.0)
        if self.bridge.pill_shown:      # only the tab of a hidden bar
            width, height = max(self.pill_width, 40), int(PILL_HEIGHT * scale)
            geometry = QtCore.QRect(host.width() // 2 - width // 2,
                                    host.height() - height - MARGIN // 2,
                                    width, height)
            if self.quick.geometry() != geometry:
                self.quick.setGeometry(geometry)
            return
        bar = int((self.bridge.tile + FRAME) * scale)
        height = bar + self.above
        top = host.height() - height - MARGIN
        centre = host.width() // 2
        half = centre - MARGIN
        try:
            from dtpanels import floating
            panel = floating.occupied(host)
        except Exception:   # noqa: BLE001 - the panel is optional
            panel = None
        if panel is not None and panel.bottom() > top + self.above:
            if panel.center().x() > centre:
                half = min(half, panel.left() - MARGIN - centre)
            else:
                half = min(half, centre - panel.right() - MARGIN)
        wanted = self.width or prefs.get('TimelineWidth') \
            or int(DEFAULT_WIDTH * scale)
        width = max(wanted, MIN_WIDTH)
        if self.natural > 0:            # no wider than its features need
            width = min(width, self.natural)
        width = max(min(width, 2 * half), bar)
        geometry = QtCore.QRect(centre - width // 2, top, width, height)
        if self.quick.geometry() != geometry:
            self.quick.setGeometry(geometry)

    # ----------------------------------------------------------- actions
    def _feature(self, index: int) -> Any:
        items = features(self.body) if self.body is not None else []
        return items[index] if 0 <= index < len(items) else None

    @staticmethod
    def _busy() -> bool:
        import FreeCAD as App
        import FreeCADGui as Gui
        if Gui.Control.activeDialog():
            App.Console.PrintWarning(
                'ShowRoom: close the open task panel first.\n')
            return True
        return False

    def select(self, index: int) -> None:
        import FreeCADGui as Gui
        obj = self._feature(index)
        if obj is None:
            return
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(obj)
        self.later(lambda: collapse(self.body), TREE_SYNC_MS)
        self._watch()

    def edit(self, index: int) -> None:
        """What a double click on the feature in the tree does."""
        obj = self._feature(index)
        if obj is None or self._busy():
            return
        view = obj.ViewObject
        if hasattr(view, 'doubleClicked'):
            view.doubleClicked()
        else:
            from dtpanels.bridge import edit
            edit(obj)

    def roll_to(self, slot: int) -> None:
        """Move the Tip to the last solid feature before ``slot``."""
        if self.body is None or self._busy():
            return
        body, tip = self.body, tip_at(features(self.body), slot)
        if tip is body.Tip:
            self._watch()
            return
        doc = body.Document
        doc.openTransaction('Move tip to selected feature')
        try:                # as Part Design's "Set tip"
            body.Tip = tip
            if tip is not None:
                tip.Visibility = True
            doc.recompute()
        finally:
            doc.commitTransaction()
        self._watch()

    def step(self, direction: int) -> None:
        """Move the Tip to the previous (-1) or next (+1) solid feature,
        to the first one (-2) or to the end (+2)."""
        if self.body is None:
            return
        items = features(self.body)
        solids = [i for i, o in enumerate(items) if kind_of(o) == 'solid']
        tip = tip_index(items, self.body.Tip)
        if direction <= -2:
            if solids:
                self.roll_to(solids[0] + 1)
        elif direction >= 2:
            self.roll_to(len(items))
        elif direction < 0:
            before = [i for i in solids if i < tip]
            if before:
                self.roll_to(before[-1] + 1)
        else:
            after = [i for i in solids if i > tip]
            if after:
                self.roll_to(after[0] + 1)

    # ----------------------------------------------------------- hints
    def hint(self, index: int) -> None:
        """Show what the feature at ``index`` made, soon (-1: nothing)."""
        self.hint_index = index
        if index < 0:
            self.hint_timer.stop()
            self._remove_hint()
        else:
            self.hint_timer.start()

    def _remove_hint(self) -> None:
        if self.hint_shown is not None:
            scene, node = self.hint_shown
            self.hint_shown = None
            with contextlib.suppress(Exception):    # the view may be gone
                scene.removeChild(node)

    def _show_hint(self) -> None:
        try:
            self._remove_hint()
            obj = self._feature(self.hint_index)
            view = self._active_view()
            if obj is None or view is None or kind_of(obj) == 'datum':
                return
            node = self._hint_node(obj)
            if node is not None:
                scene = view.getSceneGraph()
                scene.addChild(node)
                self.hint_shown = (scene, node)
        except Exception as error:  # noqa: BLE001 - timer boundary
            import FreeCAD as App
            App.Console.PrintWarning(
                'ShowRoom: feature timeline hint: %s\n' % error)

    def _hint_node(self, obj: Any) -> Any:
        from dtpanels import feature_hint
        shape = obj.Shape
        key = (obj.Document.Name, obj.Name,
               0 if shape.isNull() else shape.hashCode())
        if key not in self.hints:
            if len(self.hints) >= HINT_CACHE:
                self.hints.clear()
            theme = self.bridge.theme
            colour = _rgb(theme[{'add': 'ok', 'sub': 'bad'}.get(
                operation_of(obj), 'accent')])
            line = tuple(0.55 * c for c in colour)
            self.hints[key] = feature_hint.make_node(obj, colour, line)
        return self.hints[key]

    @staticmethod
    def _active_view() -> Any:
        import FreeCADGui as Gui
        view = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
        return view if hasattr(view, 'getSceneGraph') else None

    def toggle_suppressed(self, index: int) -> None:
        obj = self._feature(index)
        if obj is None or not hasattr(obj, 'Suppressed') or self._busy():
            return
        doc = obj.Document
        doc.openTransaction('Suppress' if not obj.Suppressed else 'Unsuppress')
        try:
            obj.Suppressed = not obj.Suppressed
            doc.recompute()
        finally:
            doc.commitTransaction()
        self._watch()

    def menu(self, index: int) -> None:
        """A menu for the feature at ``index``; its choice runs after it."""
        _, QtGui, QtWidgets = _qt()
        obj = self._feature(index)
        if obj is None or self.quick is None:
            return
        items, tip = features(self.body), self.body.Tip
        jobs = {'Edit': lambda: self.edit(index)}
        if kind_of(obj) == 'solid' and obj is not tip:
            jobs['Roll to here'] = lambda: self.roll_to(index + 1)
        if hasattr(obj, 'Suppressed'):
            jobs['Unsuppress' if obj.Suppressed else 'Suppress'] = \
                lambda: self.toggle_suppressed(index)
        if tip_at(items, len(items)) is not tip:
            jobs['Roll to the end'] = lambda: self.roll_to(len(items))
        menu = QtWidgets.QMenu(self.quick)
        for text in jobs:
            menu.addAction(text)
        chosen = menu.exec(QtGui.QCursor.pos())
        job = jobs.get(chosen.text()) if chosen is not None else None
        menu.deleteLater()
        if job is not None:
            self.later(job)


def collapse(body: Any) -> None:
    """Fold ``body`` in FreeCAD's tree."""
    import FreeCADGui as Gui
    if body is None:
        return
    gdoc = Gui.getDocument(body.Document.Name)
    if hasattr(gdoc, 'toggleTreeItem'):
        gdoc.toggleTreeItem(body, 1)


_manager: _Manager | None = None


def manager() -> _Manager:
    """The one timeline manager."""
    global _manager
    if _manager is None:
        _manager = _Manager()
    return _manager


def enabled() -> bool:
    """True when the preference asks for the timeline."""
    from Utils import prefs
    return prefs.get('FeatureTimeline')


def apply_prefs() -> None:
    """Show or remove the timeline as the preference says."""
    if enabled():
        manager().stop()            # the bar is made again with the new sizes
        manager().start()
    elif _manager is not None:
        _manager.stop()


def toggle() -> None:
    """Switch the timeline on or off (and remember it)."""
    from Utils import prefs
    prefs.set('FeatureTimeline', not enabled())
    apply_prefs()


def install() -> None:
    """At startup: start following Bodies once the main window is up."""
    import FreeCAD as App
    if App.GuiUp and enabled() and (_manager is None
                                    or not _manager.timer.isActive()):
        QtCore.QTimer.singleShot(1500, apply_prefs)
