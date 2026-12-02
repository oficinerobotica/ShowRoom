# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Commands switching the viewport effects of the active document on and off.

The settings themselves are properties of the scene configuration object, so
they are saved with the document and can be fine tuned in the property editor.
"""
import FreeCAD

from Utils.resource_utils import iconPath
import create_scene_config
from create_light import inTransaction

TOOLBAR = 'ShowRoom effects'


def _castingLights(doc):
    return [o for o in doc.Objects
            if getattr(getattr(o, 'Proxy', None), 'isDisplayToolsLight', False)
            and getattr(o, 'CastShadows', False)]


def toggleShadows(doc):
    from SceneFX import shadows
    from CoinLights import directional_light
    if not shadows.available():
        FreeCAD.Console.PrintError("ShowRoom: this FreeCAD build has no Coin shadow support.\n")
        return
    cfg = create_scene_config.getSceneFolder(doc, create=True)
    cfg.Shadows = not cfg.Shadows
    if cfg.Shadows and not _castingLights(doc):
        # shadows need a light to be cast by
        sun = directional_light.createDirectionalLight(doc, "Sun")
        sun.Intensity = 0.4      # on top of FreeCAD's headlight: more would burn the picture out
        FreeCAD.Console.PrintMessage(
            "ShowRoom: added the directional light 'Sun' to cast the shadows.\n")


def toggleAmbientOcclusion(doc):
    from SceneFX import ambient_occlusion
    if not ambient_occlusion.available():
        FreeCAD.Console.PrintError("ShowRoom: ambient occlusion needs a newer pivy/Coin.\n")
        return
    cfg = create_scene_config.getSceneFolder(doc, create=True)
    cfg.AmbientOcclusion = not cfg.AmbientOcclusion


def _scene(doc):
    """The scene configuration of ``doc``, or None: looked up among the
    Python groups only, as the buttons ask for it at every refresh."""
    if doc is None:
        return None
    try:
        for obj in doc.findObjects(Type='App::DocumentObjectGroupPython'):
            if create_scene_config.isSceneFolder(obj):
                return obj
    except Exception:
        pass
    return None


def _effect_on(prop):
    return bool(getattr(_scene(FreeCAD.ActiveDocument), prop, False))


def _show_state(command_name, state):
    """Show a state on a command's toolbar button and menu entry.

    The state belongs to the active document and can also change from the
    property editor, the scene panel, undo or another document becoming
    active: the buttons are brought in line every time FreeCAD refreshes
    its commands (IsActive), not only when they are clicked."""
    try:
        import FreeCADGui
        for action in FreeCADGui.Command.get(command_name).getAction():
            if action.isCheckable() and action.isChecked() != state:
                blocked = action.blockSignals(True)
                action.setChecked(state)
                action.blockSignals(blocked)
    except Exception:
        pass


class _EffectToggle:
    """Checkable command: checked = the effect is on in the active document."""
    toolbarName = TOOLBAR
    prop = None

    def resources(self, text, tip, icon):
        return {'MenuText': text, 'ToolTip': tip, 'Pixmap': iconPath(icon),
                'Checkable': _effect_on(self.prop)}

    def IsActive(self):
        active = FreeCAD.ActiveDocument is not None
        _show_state(self.commandName, active and _effect_on(self.prop))
        return active


class ToggleShadowsCommand(_EffectToggle):
    commandName = 'ShowRoom_ToggleShadows'
    prop = 'Shadows'

    def GetResources(self):
        return self.resources(
            "Toggle shadows",
            "Switch real-time shadows on or off in the 3D views of this document.\n"
            "Shadows are cast by the directional and spot lights with CastShadows "
            "enabled; the settings are in the scene configuration",
            'ToggleShadows.svg')

    def Activated(self, checked=None):
        doc = FreeCAD.ActiveDocument
        inTransaction(doc, "Toggle shadows", lambda: toggleShadows(doc))
        _show_state(self.commandName, _effect_on(self.prop))


class ToggleAmbientOcclusionCommand(_EffectToggle):
    commandName = 'ShowRoom_ToggleAmbientOcclusion'
    prop = 'AmbientOcclusion'

    def GetResources(self):
        return self.resources(
            "Toggle ambient occlusion",
            "Switch screen space ambient occlusion on or off in the 3D views of "
            "this document: creases, holes and contact areas get darker.\n"
            "The settings are in the scene configuration",
            'ToggleAmbientOcclusion.svg')

    def Activated(self, checked=None):
        doc = FreeCAD.ActiveDocument
        inTransaction(doc, "Toggle ambient occlusion", lambda: toggleAmbientOcclusion(doc))
        _show_state(self.commandName, _effect_on(self.prop))


def toggleShadowCatcher(doc):
    cfg = create_scene_config.getSceneFolder(doc, create=True)
    cfg.ShadowCatcher = not cfg.ShadowCatcher


class ToggleShadowCatcherCommand(_EffectToggle):
    commandName = 'ShowRoom_ToggleShadowCatcher'
    prop = 'ShadowCatcher'

    def GetResources(self):
        return self.resources(
            "Toggle shadow catcher",
            "Show the soft shadow of the model on an invisible ground, at the "
            "lowest point of the scene.\nIt follows the first light that casts "
            "shadows and costs nothing while navigating",
            'ToggleShadowCatcher.svg')

    def Activated(self, checked=None):
        doc = FreeCAD.ActiveDocument
        inTransaction(doc, "Toggle shadow catcher", lambda: toggleShadowCatcher(doc))
        _show_state(self.commandName, _effect_on(self.prop))


class TurntableCommand:
    toolbarName = TOOLBAR
    commandName = 'ShowRoom_Turntable'

    def GetResources(self):
        return {'MenuText': "Toggle turntable",
                'ToolTip': "Start or stop a slow rotation of the view around the model, with "
                           "the effects kept on. Handy for screen recordings.\nThe speed is "
                           "TurntablePeriod in the scene configuration",
                'Pixmap': iconPath('Turntable.svg'),
                'Checkable': False}

    def Activated(self, checked=None):
        import FreeCADGui
        from SceneFX import turntable
        from Utils import view_utils
        if turntable.is_running():
            turntable.stop()
        else:
            doc = FreeCAD.ActiveDocument
            view = FreeCADGui.ActiveDocument.ActiveView
            if not hasattr(view, 'getCameraNode'):
                view = view_utils.first_view(doc)       # the active tab is not a 3D view
            if view is not None:
                turntable.start(view, doc)
        _show_state(self.commandName, turntable.is_running())

    def IsActive(self):
        from SceneFX import turntable
        # it also stops by itself, when its view or document is closed
        _show_state(self.commandName, turntable.is_running())
        return FreeCAD.ActiveDocument is not None


import showroom_toolbars     # noqa: E402
_manager = showroom_toolbars.toolbarManager
_manager.registerCommand(ToggleShadowsCommand())
_manager.registerCommand(ToggleShadowCatcherCommand())
_manager.registerCommand(ToggleAmbientOcclusionCommand())
_manager.addSeparator(TOOLBAR)
_manager.registerCommand(TurntableCommand())
