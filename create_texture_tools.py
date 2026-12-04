# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
import FreeCAD
import FreeCADGui

from Utils.resource_utils import iconPath

TOOLBAR = 'ShowRoom appearance'


def _linked(obj):
    """The object a link shows (the link itself for anything else).

    A link has no colour of its own unless it overrides the material: changes made on
    it did not show.  The panel works on the part the link shows, in its own file; a link
    that overrides the material keeps its own look."""
    if not (obj.isDerivedFrom('App::Link') or obj.isDerivedFrom('App::LinkElement')):
        return obj
    if getattr(getattr(obj, 'ViewObject', None), 'OverrideMaterial', False):
        return obj
    try:
        linked = obj.getLinkedObject(True)
    except Exception:
        return obj
    return linked if linked is not None else obj


def _owners():
    """The selected objects, a link standing for the part it shows and a PartDesign
    feature for its Body."""
    from SceneFX import textures
    owners = []
    for obj in FreeCADGui.Selection.getSelection():
        owner = textures.texture_owner(_linked(obj))
        if owner not in owners and getattr(owner, 'ViewObject', None) is not None:
            owners.append(owner)
    return owners


def open_appearance_panel(owners):
    """Appearance panel (colour, lines, points, texture) for ``owners``."""
    from dtpanels import bridge, models
    owners = [o for o in owners if hasattr(o, 'Shape') or hasattr(o, 'Tip')]
    if not owners:
        FreeCAD.Console.PrintWarning("ShowRoom: select the objects first.\n")
        return None
    if FreeCADGui.Control.activeDialog():
        FreeCAD.Console.PrintWarning("ShowRoom: close the open task panel first.\n")
        return None
    return bridge.open_panel(models.AppearanceModel(owners))


open_texture_panel = open_appearance_panel      # older name, kept for scripts


class AppearanceCommand:
    toolbarName = TOOLBAR
    commandName = 'ShowRoom_Appearance'

    def GetResources(self):
        return {'MenuText': "Appearance…",
                'ToolTip': "Color, transparency, lines, points and texture (wood, metal, ...) of "
                           "the selected objects, in the task panel.\n"
                           "Texture images are stored in the document",
                'Pixmap': iconPath('Appearance.svg')}

    def Activated(self):
        open_appearance_panel(_owners())

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None and bool(FreeCADGui.Selection.getSelection())


import showroom_toolbars     # noqa: E402
showroom_toolbars.toolbarManager.registerCommand(AppearanceCommand())
