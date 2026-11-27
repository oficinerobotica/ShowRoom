# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Where texture images live, so that the saved file stays small.

An object does not keep its own copy of its image: it keeps a *reference*,
a short text:

    stock:Wood.jpg          an image that comes with ShowRoom (Resources/Textures):
                            nothing is stored in the document
    lib:Img_3f9a0c21b4d7    an image kept once in the document, in the hidden
                            "ShowRoom textures" object, whatever the number of
                            objects and faces that use it

Library images are named by the hash of their content: the same picture
given to twenty objects is stored once.  Relief maps that are not ShowRoom's
are stored as JPEG (at most 2048 px): a lossless PNG normal map weighs five
times more, for a difference nobody sees.  Images nobody uses any more are
taken out when the Appearance panel is closed with OK.
"""
import hashlib
import os
import tempfile

import FreeCAD

STOCK_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         'Resources', 'Textures')
LIBRARY_NAME = 'ShowRoomTextures'
LIBRARY_GROUP = 'Images'
RELIEF_MAX_SIZE = 2048
RELIEF_QUALITY = 90


# ------------------------------------------------------------------- references
def is_stock(path):
    try:
        return os.path.normcase(os.path.normpath(os.path.dirname(os.path.abspath(path)))) == \
            os.path.normcase(os.path.normpath(STOCK_DIR))
    except Exception:
        return False


def library(doc, create=False):
    obj = doc.getObject(LIBRARY_NAME)
    if obj is None and create:
        obj = doc.addObject('App::FeaturePython', LIBRARY_NAME)
        obj.Label = 'ShowRoom textures'
        try:
            obj.ViewObject.ShowInTree = False
        except Exception:
            pass
    return obj


def path_of(doc, ref):
    """The image file of a reference ('' if it cannot be found)."""
    if not ref:
        return ''
    kind, _, name = ref.partition(':')
    path = ''
    if kind == 'stock':
        path = os.path.join(STOCK_DIR, name)
    elif kind == 'lib':
        lib = library(doc)
        if lib is not None and name in lib.PropertiesList:
            path = getattr(lib, name) or ''
    elif kind == 'file':                    # not stored (kept for scripts)
        path = name
    return path if path and os.path.isfile(path) else ''


def _hash(path):
    digest = hashlib.sha1()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()[:16]


def _lighter_relief(path):
    """A relief map at most RELIEF_MAX_SIZE px, in JPEG: a temporary file (or ``path``)."""
    from PySide import QtCore, QtGui
    image = QtGui.QImage(path)
    if image.isNull():
        return path
    big = max(image.width(), image.height()) > RELIEF_MAX_SIZE
    if not big and path.lower().endswith(('.jpg', '.jpeg')):
        return path
    if big:
        image = image.scaled(RELIEF_MAX_SIZE, RELIEF_MAX_SIZE, QtCore.Qt.KeepAspectRatio,
                             QtCore.Qt.SmoothTransformation)
    image = image.convertToFormat(QtGui.QImage.Format_RGB888)
    stem = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(tempfile.mkdtemp(prefix='showroom_'), stem + '.jpg')
    if not image.save(out, 'JPG', RELIEF_QUALITY):
        return path
    # keep the lighter file only if it really is lighter
    return out if os.path.getsize(out) < os.path.getsize(path) else path


def ref_for(doc, path, relief=False):
    """A reference for the image ``path``, storing it in the document if needed."""
    if not path or not os.path.isfile(path):
        return ''
    if is_stock(path):
        return 'stock:' + os.path.basename(path)
    if relief:
        path = _lighter_relief(path)
    name = 'Img_' + _hash(path)
    lib = library(doc, create=True)
    if name not in lib.PropertiesList:
        lib.addProperty('App::PropertyFileIncluded', name, LIBRARY_GROUP,
                        'Texture image ' + os.path.basename(path))
        setattr(lib, name, path)
    return 'lib:' + name


# ------------------------------------------------------------------- housekeeping
REF_PROPERTIES = ('TextureImageRef', 'TextureReliefRef')


def _refs_in(obj):
    refs = set()
    for name in obj.PropertiesList:
        if name in REF_PROPERTIES or (name.startswith('TextureFaces') and
                                      ('ImageRef' in name or 'ReliefRef' in name)):
            value = getattr(obj, name, '')
            if isinstance(value, str) and value:
                refs.add(value)
    return refs


def collect_garbage(doc):
    """Take out of the library the images no object refers to."""
    lib = library(doc)
    if lib is None:
        return
    used = set()
    for obj in doc.Objects:
        if obj is not lib:
            used |= _refs_in(obj)
    for name in list(lib.PropertiesList):
        if name.startswith('Img_') and ('lib:' + name) not in used:
            lib.removeProperty(name)
    if not any(n.startswith('Img_') for n in lib.PropertiesList):
        doc.removeObject(lib.Name)


def migrate(obj):
    """Move the copies an object kept itself (older ShowRoom) into references.

    Returns True if something changed."""
    changed = False
    doc = obj.Document
    pl = obj.PropertiesList
    for old, new, relief, source in (('TextureImage', 'TextureImageRef', False, 'TextureSource'),
                                     ('TextureRelief', 'TextureReliefRef', True,
                                      'TextureReliefSource')):
        if old not in pl or obj.getTypeIdOfProperty(old) != 'App::PropertyFileIncluded':
            continue
        path = getattr(obj, old, '') or ''
        ref = ''
        if path and os.path.isfile(path):
            # a ShowRoom image with the same content: refer to it by name
            stock = os.path.join(STOCK_DIR, getattr(obj, source, '') or os.path.basename(path))
            if os.path.isfile(stock) and _hash(stock) == _hash(path):
                ref = 'stock:' + os.path.basename(stock)
            else:
                ref = ref_for(doc, path, relief=relief)
        if new not in obj.PropertiesList:
            obj.addProperty('App::PropertyString', new, 'Texture', 'Where the image is (see '
                            'the ShowRoom textures object)')
            obj.setEditorMode(new, 2)
        setattr(obj, new, ref)
        obj.removeProperty(old)
        changed = True
    return changed
