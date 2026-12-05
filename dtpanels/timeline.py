# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Feature timeline of a Part Design Body, along the bottom of the 3D view.

The features of the Body (``Body.Group``) in order, each with its tree
icon, as in the timeline of other CAD programs.  A click selects a
feature, a double click edits it, the right button opens a menu (edit,
roll back to here, suppress).  The marker after the Tip can be dragged:
the model rolls back to the last solid feature before it (``Body.Tip``,
as Part Design's "Set tip").  Features after the Tip are drawn faded,
suppressed ones crossed out, failed ones underlined in red.

The bar follows the active Body, or the Body of the selection, and keeps
the last one while nothing points elsewhere.  It is refreshed by a light
timer that compares a small signature of the Body: no document observer,
since a GUI document observer crashed FreeCAD when files were opened (see
``SceneFX/textures.py``).  Preference ``FeatureTimeline`` (off by
default) switches it on; without Qt Quick there is none.
"""
from __future__ import annotations

import os
from typing import Any

POLL_MS = 400       #: how often the Body is compared with what is drawn
MARGIN = 14         #: px between the bar and the edges of the 3D view
HEIGHT = 78         #: px of the bar at font scale 1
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


def signature(body: Any, selected: set[str]) -> tuple:
    """What the bar shows of ``body``: a change means a redraw."""
    items = features(body)
    return (body.Document.Name, body.Name, body.Label,
            getattr(body.Tip, 'Name', None),
            tuple((o.Name, o.Label, bool(getattr(o, 'Suppressed', False)),
                   failed(o), o.Name in selected) for o in items))


# --------------------------------------------------------------- the bridge
def _qt() -> tuple[Any, Any, Any]:
    from PySide import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


QtCore = _qt()[0]


class TimelineBridge(QtCore.QObject):
    """The Body as QML sees it, and what QML can ask for."""

    changed = QtCore.Signal()

    def __init__(self, manager: _Manager) -> None:
        super().__init__()
        from dtpanels.bridge import make_theme
        self.manager = manager
        self._theme = make_theme()
        self._items: list[dict] = []
        self._title = ''
        self._tip = -1

    def show_body(self, body: Any, selected: set[str]) -> None:
        """Rebuild the list of items for ``body``."""
        from dtpanels.properties import _icon_file
        items = features(body)
        self._tip = tip_index(items, body.Tip)
        self._items = [dict(name=o.Name, label=o.Label, kind=kind_of(o),
                            icon=_url(_icon_file(o)),
                            suppressed=bool(getattr(o, 'Suppressed', False)),
                            canSuppress=hasattr(o, 'Suppressed'),
                            failed=failed(o), selected=o.Name in selected)
                       for o in items]
        self._title = body.Label
        self.changed.emit()

    theme = QtCore.Property('QVariantMap', lambda self: self._theme,
                            constant=True)
    items = QtCore.Property('QVariantList', lambda self: self._items,
                            notify=changed)
    title = QtCore.Property(str, lambda self: self._title, notify=changed)
    tip = QtCore.Property(int, lambda self: self._tip, notify=changed)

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
    def rollTo(self, slot: int) -> None:  # noqa: D102,N802
        self.manager.later(lambda: self.manager.roll_to(slot))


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
        self.timer = QtCore.QTimer()
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self._watch)

    # ----------------------------------------------------------- following
    def start(self) -> None:
        self.timer.start()
        self._watch()

    def stop(self) -> None:
        self.timer.stop()
        self._drop()
        self.body = None

    def later(self, job: Any) -> None:
        """Run ``job`` on a later event-loop turn, never inside QML."""
        if self.quick is None:
            return
        timer = QtCore.QTimer(self.quick)       # dies with the bar
        timer.setSingleShot(True)
        timer.timeout.connect(job)
        timer.timeout.connect(timer.deleteLater)
        timer.start(0)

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
        if body is None or host is None:
            self._drop()
            self.body = body
            return
        self.body = body
        if host is not self.host:
            self._drop()
            if not self._make(host):
                return
        selected = {o.Name for o in Gui.Selection.getSelection()}
        shown = signature(body, selected)
        if shown != self.shown:
            self.shown = shown
            self.bridge.show_body(body, selected)
        self._place()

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
        quick = QtQuickWidgets.QQuickWidget(host)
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
        return True

    def _drop(self) -> None:
        quick, self.quick, self.bridge, self.host = self.quick, None, None, None
        self.shown = None
        if quick is not None:
            try:
                quick.hide()
                quick.deleteLater()
            except RuntimeError:    # its 3D view was closed with it
                pass

    def _place(self) -> None:
        host, theme = self.host, self.bridge.theme
        height = int(HEIGHT * theme.get('s', 1.0))
        left, right = MARGIN, host.width() - MARGIN
        try:                # leave room for the floating properties panel
            from dtpanels import floating
            panel = floating.occupied(host)
        except Exception:   # noqa: BLE001 - the panel is optional
            panel = None
        top = host.height() - height - MARGIN
        if panel is not None and panel.bottom() > top:
            if panel.center().x() > host.width() / 2:
                right = min(right, panel.left() - MARGIN)
            else:
                left = max(left, panel.right() + MARGIN)
        geometry = QtCore.QRect(left, top, max(right - left, height), height)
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
        self._watch()

    def edit(self, index: int) -> None:
        from dtpanels.bridge import edit
        obj = self._feature(index)
        if obj is not None:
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
