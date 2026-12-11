# SPDX-License-Identifier: LGPL-2.1-or-later
"""Reflections for FreeCAD material cards.

ShowRoom draws a studio in shiny parts only when they carry a ``Reflection``
(see ``reflections``), which its own Appearance presets set.  A material
picked in FreeCAD's Appearance or Material panel (the built-in cards or the
libraries in <config>/Material) only changes the colours, so a polished
metal stayed a flat grey.  Here the appearance of a part is matched to the
cards; a metal, glossy or clear card sets the reflection it calls for.
A reflection set by hand is kept until the appearance changes again.
"""
import glob
import os
import re

import FreeCAD
import FreeCADGui

METALS = ('steel', 'alumin', 'brass', 'copper', 'gold', 'silver', 'chrome', 'pewter', 'titan',
          'gunmetal', 'galvan', 'anodised', 'anodized', 'iron', 'bronze', 'metal', 'knurl',
          'checker plate')

_cards = None
_observer = None


def _read(fn):
    try:
        txt = open(fn, encoding='utf-8').read()
    except Exception:
        return None

    def get(key):
        m = re.search(r'^\s+%s:\s*"?([^"\n]*)"?' % key, txt, re.M)
        return m.group(1).strip() if m else None

    def colour(key):
        m = re.search(r'\(([^)]*)\)', get(key) or '')
        return [float(x) for x in m.group(1).split(',')[:3]] if m else None
    dif = colour('DiffuseColor')
    if dif is None:
        return None
    return dict(name=get('Name') or os.path.splitext(os.path.basename(fn))[0], diffuse=dif,
                shin=float(get('Shininess') or 0), transp=float(get('Transparency') or 0))


def cards():
    global _cards
    if _cards is None:
        roots = [os.path.join(FreeCAD.getResourceDir(), 'Mod', 'Material', 'Resources', 'Materials', 'Appearance'),
                 os.path.join(FreeCAD.getUserAppDataDir(), 'Material')]
        _cards = [c for r in roots for fn in glob.glob(os.path.join(r, '**', '*.FCMat'), recursive=True)
                  for c in [_read(fn)] if c]
    return _cards


def card_of(material):
    d = material.DiffuseColor[:3]
    for c in cards():
        if (max(abs(a - b) for a, b in zip(d, c['diffuse'])) < .006
                and abs(material.Shininess - c['shin']) < .006
                and abs(material.Transparency - c['transp']) < .006):
            return c
    return None


def reflection_for(card):
    """Percent of the studio a card shows, as ShowRoom's own presets do."""
    name, sh = card['name'].lower(), card['shin']
    if card['transp'] >= .5:
        return 30
    if any(k in name for k in METALS) and 'paint' not in name:
        if 'anodis' in name or 'brushed' in name or 'cast' in name or sh < .5:
            return 25
        return 60 if sh >= .8 else 45
    if sh >= .85:
        return 15            # gloss paint, silk filament, acrylic, ceramic
    return 0


def update(obj):
    vo = getattr(obj, 'ViewObject', None)
    try:
        apps = list(vo.ShapeAppearance)
    except Exception:
        return
    if not apps:
        return
    c = card_of(apps[0])
    if c is None:
        return
    from SceneFX import reflections
    reflections.set_strength(obj, reflection_for(c))


class _Observer:
    def slotChangedObject(self, vp, prop):
        if prop != 'ShapeAppearance':
            return
        try:
            obj = vp.Object
        except Exception:
            return
        from PySide import QtCore
        doc, name = obj.Document.Name, obj.Name

        def later():
            d = FreeCAD.listDocuments().get(doc)
            o = d.getObject(name) if d else None
            if o is not None:
                update(o)
        QtCore.QTimer.singleShot(0, later)


def install():
    global _observer
    if _observer is None and FreeCAD.GuiUp:
        _observer = _Observer()
        FreeCADGui.addDocumentObserver(_observer)
