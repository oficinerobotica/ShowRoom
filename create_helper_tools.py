# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
import FreeCAD

from Utils.resource_utils import iconPath
from HelperTools import dynamic_grid
from create_light import createAndEdit

TOOLBAR = 'ShowRoom helpers'


class CreateDynamicGrid:
    toolbarName = TOOLBAR
    commandName = 'ShowRoom_DynamicGrid'

    def GetResources(self):
        return {'MenuText': 'Create dynamic grid',
                'ToolTip': 'Add a reference grid that follows the lowest point of the visible scene',
                'Pixmap': iconPath('CreateDynamicGrid.svg')}

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        createAndEdit(doc, "Create dynamic grid", lambda: dynamic_grid.createDynamicGrid(doc))

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


def _grids(doc):
    return [o for o in (doc.Objects if doc else []) if dynamic_grid.isGrid(o)]


class ToggleGrid:
    """Show or hide the grid (all grids of the document at once)."""
    toolbarName = TOOLBAR
    commandName = 'ShowRoom_ToggleGrid'

    def GetResources(self):
        return {'MenuText': 'Show/hide grid',
                'ToolTip': 'Show or hide the dynamic grid of the active document.\n'
                           'With no grid yet, one is created.',
                'Pixmap': iconPath('CreateDynamicGrid.svg')}

    def Activated(self):
        doc = FreeCAD.ActiveDocument
        grids = _grids(doc)
        if not grids:
            grid = dynamic_grid.createDynamicGrid(doc)
            if grid is not None:
                doc.recompute()
            return
        show = not any(g.ViewObject.Visibility for g in grids)
        for g in grids:
            g.ViewObject.Visibility = show

    def IsActive(self):
        return FreeCAD.ActiveDocument is not None


import showroom_toolbars     # noqa: E402
showroom_toolbars.toolbarManager.registerCommand(CreateDynamicGrid())
showroom_toolbars.toolbarManager.registerCommand(ToggleGrid())
