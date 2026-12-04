# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Pauses the viewport effects while the view is being navigated.

Ambient occlusion has to be recomputed for every frame the camera moves, and
on a heavy model or a modest GPU that is what makes orbiting sluggish.  So
while the camera of a view moves the effects of that view are switched off,
and switched back on a moment after it stops ("adaptive degradation" in
other CAD programs).

* Movement is detected with a sensor on the camera node: it fires whatever
  moves the camera (mouse, SpaceMouse, navigation cube, animations) and does
  not fire when something else changes -- dragging a light keeps its shadows
  live.
* Pausing only flips a switch (ambient occlusion) and the ``isActive`` flag of
  the shadow group: nothing is rebuilt, so resuming is instant.
* "Reduce ambient occlusion" keeps it, at a cheaper level of detail (half the
  resolution, fewer samples) built next to the full one, and flips back to the
  full one when the view stops (as in obelisk79's realtime AO pull request);
  the shadows pause as with "Pause all effects".
* Dragging the parts of an assembly redraws every frame just like orbiting:
  the effects pause the same way while the parts move (``parts_moving``), and
  for as long as the mouse button stays down, so that holding a part still for
  a moment does not bring them back in the middle of the drag.  The shadow
  catcher keeps its last stain meanwhile instead of drawing the model again at
  every step, and catches up when the parts stop.
"""
from pivy import coin

from SceneFX import ambient_occlusion
from Utils import view_utils

MODE_FULL = 'Keep effects'
MODE_REDUCE_AO = 'Reduce ambient occlusion'
MODE_NO_AO = 'Pause ambient occlusion'
MODE_NONE = 'Pause all effects'
MODES = [MODE_FULL, MODE_REDUCE_AO, MODE_NO_AO, MODE_NONE]
DEFAULT_MODE = MODE_NONE
DEFAULT_DELAY_MS = 250

_states = {}        # address of a view's scene graph -> _ViewState
_hold = 0           # > 0: something (e.g. a turntable) wants the effects kept on


class _ViewState:
    def __init__(self, parent):
        from PySide import QtCore
        self.mode = DEFAULT_MODE
        self.delay = DEFAULT_DELAY_MS
        self.paused = False
        self.ao_switch = None
        self.shadow_group = None
        self.catcher = None         # the scene texture of the shadow catcher
        self.camera_address = 0
        self.pose = None
        self.sensor = coin.SoNodeSensor(self._camera_changed, None)
        self.timer = QtCore.QTimer(parent)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._stopped)

    # ------------------------------------------------------------- sensing
    def watch(self, camera):
        address = view_utils.node_address(camera)
        if address == self.camera_address:
            return
        self.sensor.detach()
        self.camera_address = address
        self.pose = self._pose(camera)
        if camera is not None:
            self.sensor.attach(camera)

    @staticmethod
    def _pose(camera):
        """What navigation changes.  The clipping planes are left out: FreeCAD
        re-fits them whenever the model changes, which is not navigation."""
        if camera is None:
            return None
        pose = list(camera.position.getValue().getValue())
        pose += list(camera.orientation.getValue().getValue())
        for name in ('height', 'heightAngle'):
            field = camera.getField(name)
            if field is not None:
                pose.append(coin.cast(field, 'SoSFFloat').getValue())
        return tuple(round(value, 6) for value in pose)

    def _camera_changed(self, data, sensor):
        pose = self._pose(self.sensor.getAttachedNode())
        if pose == self.pose:
            return
        self.pose = pose
        if self.mode == MODE_FULL or _hold > 0:
            return
        if not self._has_effects():
            return
        self.timer.start(max(int(self.delay), 0))
        if not self.paused:
            self.paused = True
            self.apply()

    def _stopped(self):
        if self.paused:
            self.paused = False
            self.apply()

    # ------------------------------------------------------------ applying
    def _has_effects(self):
        return self.ao_switch is not None or self.shadow_group is not None

    def apply(self):
        """Put the effect nodes in the state ``paused`` and ``mode`` call for."""
        # parts of an assembly being dragged count as navigation for the occlusion
        moving = self.paused or (_moving and self.mode != MODE_FULL and _hold == 0)
        ao_on = not (moving and self.mode in (MODE_NO_AO, MODE_NONE))
        # "Reduce ambient occlusion" is there for a fluid view: the shadows,
        # which draw the model once more per light, pause as with "Pause all"
        shadows_on = not (self.paused and self.mode in (MODE_NONE, MODE_REDUCE_AO)) \
            and not _editing \
            and not _moving
        if self.ao_switch is not None:
            wanted = coin.SO_SWITCH_ALL if ao_on else coin.SO_SWITCH_NONE
            if self.ao_switch.whichChild.getValue() != wanted:
                self.ao_switch.whichChild.setValue(wanted)
            # the cheaper level, where the effect has one
            level = view_utils.find_child(self.ao_switch, ambient_occlusion.LEVEL_SWITCH_NAME)
            if level is not None:
                wanted = 1 if moving and self.mode == MODE_REDUCE_AO else 0
                if level.whichChild.getValue() != wanted:
                    level.whichChild.setValue(wanted)
        if self.shadow_group is not None:
            field = self.shadow_group.getField('isActive')
            if field is not None:
                field = coin.cast(field, 'SoSFBool')
                if bool(field.getValue()) != shadows_on:
                    field.setValue(shadows_on)
        if self.catcher is not None:
            # the texture is drawn again whenever its scene notifies a change:
            # while parts move it keeps its last stain, and is drawn once when
            # they stop
            frozen = _moving and self.mode != MODE_FULL and _hold == 0
            field = self.catcher.scene
            if bool(field.isNotifyEnabled()) == frozen:
                field.enableNotify(not frozen)
                if not frozen:
                    field.touch()

    def set_nodes(self, ao_switch, shadow_group, catcher=None):
        """Remember the effect nodes, keeping them alive for as long as we do.

        A Python wrapper is not always a reference to its Coin node (see
        view_utils.new_node): without the explicit ref a node taken out of the
        scene graph would be freed under our feet.
        """
        for name, node in (('ao_switch', ao_switch), ('shadow_group', shadow_group),
                           ('catcher', catcher)):
            old = getattr(self, name)
            if view_utils.same_node(old, node):
                continue
            if node is not None:
                node.ref()
            setattr(self, name, node)
            if old is not None:
                if name == 'catcher' and not old.scene.isNotifyEnabled():
                    old.scene.enableNotify(True)    # a catcher replaced while frozen
                old.unref()

    def release(self):
        """Forget everything; the view is gone, there is nothing to restore."""
        self.timer.stop()
        self.sensor.detach()
        self.camera_address = 0
        self.paused = False
        self.set_nodes(None, None, None)


def update(view, mode, delay, ao_switch, shadow_group, parent, catcher=None):
    """Tell the navigation watcher what a view contains now (called at every sync)."""
    key = view_utils.node_address(view.getSceneGraph())
    state = _states.get(key)
    if state is None:
        if ao_switch is None and shadow_group is None and catcher is None:
            return
        state = _states[key] = _ViewState(parent)
    state.mode = mode if mode in MODES else DEFAULT_MODE
    state.delay = delay
    state.set_nodes(ao_switch, shadow_group, catcher)
    state.watch(view.getCameraNode())
    if state.mode == MODE_FULL:
        state.paused = False
    state.apply()


def forget_except(views):
    """Drop the state of the views that no longer exist."""
    alive = set()
    for view in views:
        try:
            alive.add(view_utils.node_address(view.getSceneGraph()))
        except Exception:
            pass
    for key in list(_states):
        if key not in alive:
            _states.pop(key).release()


_editing = False


def editing(on):
    """Shadows off while an object is edited (a sketch, a feature): Coin's shadow
    pass crashes on the nodes edit modes add and remove in the scene."""
    global _editing
    _editing = bool(on)
    for state in _states.values():
        state.apply()


_moving = False         # parts of an assembly are being dragged
_move_timer = None


def parts_moving():
    """Parts of an assembly being edited moved: shadows off until they stop for a
    moment with the mouse button up.  Coin's shadow pass crashes while the Assembly workbench drags a part
    (FreeCAD 1.1); only the ``isActive`` flag changes, so they come back at once.
    The ambient occlusion pauses too, as the "while navigating" setting says."""
    global _moving, _move_timer
    if _move_timer is None:
        import FreeCADGui
        from PySide import QtCore
        _move_timer = QtCore.QTimer(FreeCADGui.getMainWindow())
        _move_timer.setSingleShot(True)
        _move_timer.timeout.connect(_parts_stopped)
    _move_timer.start(DEFAULT_DELAY_MS)
    if not _moving:
        _moving = True
        for state in _states.values():
            state.apply()


def _parts_stopped():
    global _moving
    if _button_down():
        _move_timer.start(DEFAULT_DELAY_MS)     # still dragging, held still
        return
    _moving = False
    for state in _states.values():
        state.apply()
    for callback in list(_on_parts_stopped):
        try:
            callback()
        except Exception:
            pass


def _button_down():
    """A mouse button is held down: the drag goes on, the part is only held still."""
    try:
        from PySide import QtCore, QtWidgets
        return QtWidgets.QApplication.mouseButtons() != QtCore.Qt.NoButton
    except Exception:
        return False


_on_parts_stopped = []      # called once the parts stop (view_rig: sync the effects)


def on_parts_stopped(callback):
    if callback not in _on_parts_stopped:
        _on_parts_stopped.append(callback)


def moving():
    """Parts of an assembly are being dragged right now."""
    return _moving


def busy():
    """Something redraws every frame now (parts dragged, a view navigated with
    its effects paused): the periodic checks of view_rig can wait."""
    return _moving or any(state.paused for state in _states.values())


def hold(on):
    """Keep the effects on although the camera moves (used by the turntable)."""
    global _hold
    _hold = max(0, _hold + (1 if on else -1))
    if _hold:
        for state in _states.values():
            if state.paused:
                state.timer.stop()
                state.paused = False
                state.apply()

