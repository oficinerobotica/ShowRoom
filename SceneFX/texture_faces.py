# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Textures on single faces: groups of faces that show their own image.

The object (the Body for a PartDesign feature) keeps its whole-object texture
(see ``textures``); a *face group* lays another image on some of its faces,
in place of that one.  Group ``k`` is a set of properties in the "Texture
faces" group of the object:

    TextureFaces<k>                 the faces: link to the object itself with
                                    'Face3', 'Face7'... -- FreeCAD keeps these
                                    names up to date as the shape changes, as it
                                    does for a sketch attached to a face
    TextureFacesImageRef<k>         where the picture is (see texture_store)
    TextureFacesSource<k>           name of the image it came from (hidden)
    TextureFacesScale<k>            size of one repetition
    TextureFacesRotation<k>         rotation of the image
    TextureFacesFit<k>              True: one image stretched over each face,
                                    not repeated (a label, a photo)
    TextureFacesFitWidth<k>         stretched image: its width in mm (0 = the face)
    TextureFacesFitHeight<k>        its height in mm (0 = from the image proportions)
    TextureFacesFitX<k>             where its middle is, in mm across and up from
    TextureFacesFitY<k>             the middle of the face
    TextureFacesReliefRef<k>        where the relief map is (optional)
    TextureFacesReliefSource<k>     its name, '' for no relief (hidden)
    TextureFacesReliefStrength<k>   relief strength in percent

Groups with the same image and settings are merged; a face is in one group
at most.
"""
import os
import re

import FreeCAD

PREFIX = 'TextureFaces'
GROUP = 'Texture faces'
_KEY_RE = re.compile(r'^' + PREFIX + r'(\d+)$')
FIT_FIELDS = (('FitWidth', 'fit_w', 'Width of the image in mm, 0 = the width of the face'),
              ('FitHeight', 'fit_h', 'Height of the image in mm, 0 = from its proportions'),
              ('FitX', 'fit_x', 'Middle of the image: mm across from the middle of the face'),
              ('FitY', 'fit_y', 'Middle of the image: mm up from the middle of the face'))
FIELDS = ('ImageRef', 'Source', 'Scale', 'Rotation', 'Fit', 'FitWidth', 'FitHeight',
          'FitX', 'FitY', 'FitSize',
          'ReliefRef', 'ReliefSource',
          'ReliefStrength', 'Names')
_UNSET = object()


def _num(value):
    return float(getattr(value, 'Value', value))


def _face_names(obj, k):
    """Face names of group ``k``: from the link, or the plain list if the link was refused."""
    names = []
    try:
        for _target, subs in getattr(obj, PREFIX + str(k)) or []:
            names += [subs] if isinstance(subs, str) else list(subs)
    except Exception:
        names = []
    if not names:
        names = list(getattr(obj, '%sNames%d' % (PREFIX, k), []) or [])
    out = []
    for n in names:
        n = n.split('.')[-1]                    # 'Pad.Face3' -> 'Face3'
        if n.startswith('Face') and n not in out:
            out.append(n)
    return out


def _all_keys(obj):
    keys = set()
    for name in obj.PropertiesList:
        match = re.match(r'^' + PREFIX + r'(?:[A-Za-z]*)(\d+)$', name)
        if match:
            keys.add(int(match.group(1)))
    return keys


def groups(obj):
    """The face groups of ``obj``: list of dicts (k, faces, image, source, scale, rotation,
    fit, relief, relief_source, strength); groups without an image file are left out."""
    from SceneFX import texture_store
    out = []
    try:
        names = obj.PropertiesList
    except Exception:
        return out
    for name in names:
        match = _KEY_RE.match(name)
        if not match:
            continue
        k = int(match.group(1))
        get = lambda field, default=None: getattr(obj, '%s%s%d' % (PREFIX, field, k), default)  # noqa
        image = texture_store.path_of(obj.Document, get('ImageRef', '') or '')
        if not image:
            continue
        relief_source = get('ReliefSource', '') or ''
        relief = texture_store.path_of(obj.Document, get('ReliefRef', '') or '')
        if not relief_source or not relief:
            relief, relief_source = '', ''
        out.append(dict(k=k, faces=_face_names(obj, k), image=image,
                        # the references as stored: kept when the faces move to another
                        # group, so that the image is not read and looked up again
                        ref=get('ImageRef', '') or '',
                        relief_ref=(get('ReliefRef', '') or '') if relief else '',
                        source=get('Source', '') or os.path.basename(image),
                        scale=max(_num(get('Scale', 50.0)), 1e-6),
                        rotation=_num(get('Rotation', 0.0)),
                        fit=bool(get('Fit', False)),
                        fit_w=max(0.0, _num(get('FitWidth', 0.0))),
                        fit_h=max(0.0, _num(get('FitHeight', 0.0))),
                        # FitSize: a first test version had percent here, not mm
                        fit_x=0.0 if get('FitSize') is not None else _num(get('FitX', 0.0)),
                        fit_y=0.0 if get('FitSize') is not None else _num(get('FitY', 0.0)),
                        relief=relief, relief_source=relief_source,
                        strength=max(0.0, float(get('ReliefStrength', 100.0)))))
    out.sort(key=lambda g: g['k'])
    return out


def group_of(obj, face):
    for g in groups(obj):
        if face in g['faces']:
            return g
    return None


def _settings_key(s):
    fit = bool(s.get('fit'))
    place = tuple(round(s.get(key, 0.0), 4) for _f, key, _d in FIT_FIELDS) if fit else None
    return (s['source'], round(s['scale'], 6), round(s['rotation'], 6), fit, place,
            s['relief_source'],
            round(s['strength'], 3))


def _add(obj, kind, name, doc, hidden=False):
    if name not in obj.PropertiesList:
        obj.addProperty(kind, name, GROUP, doc)
        if hidden:
            obj.setEditorMode(name, 2)


def _set_faces(obj, k, faces):
    """Store the faces of group ``k``: a link to the object itself, so that FreeCAD
    renames them with the shape; a plain list if this FreeCAD refuses the link."""
    faces = sorted(set(faces), key=lambda n: (len(n), n))
    name = PREFIX + str(k)
    try:
        _add(obj, 'App::PropertyLinkSubListHidden', name,
             'Faces that show this image instead of the object\'s texture')
        setattr(obj, name, [(obj, faces)])
        if '%sNames%d' % (PREFIX, k) in obj.PropertiesList:
            obj.removeProperty('%sNames%d' % (PREFIX, k))
        return
    except Exception as error:
        FreeCAD.Console.PrintLog('ShowRoom: face link refused (%s), keeping face names\n' % error)
        if name in obj.PropertiesList:
            obj.removeProperty(name)
    plain = '%sNames%d' % (PREFIX, k)
    _add(obj, 'App::PropertyStringList', plain, 'Faces that show this image')
    setattr(obj, plain, faces)


def _write(obj, k, faces, s):
    """Create or update group ``k`` with the faces and settings ``s``."""
    p = lambda field: '%s%s%d' % (PREFIX, field, k)        # noqa: E731
    _set_faces(obj, k, faces)
    from SceneFX import texture_store
    _add(obj, 'App::PropertyString', p('ImageRef'), 'Where the image of these faces is',
         hidden=True)
    _add(obj, 'App::PropertyString', p('Source'), 'Name of the image', hidden=True)
    _add(obj, 'App::PropertyLength', p('Scale'), 'Size of one repetition of the image')
    _add(obj, 'App::PropertyAngle', p('Rotation'), 'Rotation of the image on these faces')
    if getattr(obj, p('Source'), None) != s['source'] or not getattr(obj, p('ImageRef'), ''):
        setattr(obj, p('ImageRef'), s.get('ref') or texture_store.ref_for(obj.Document,
                                                                          s['image']))
        setattr(obj, p('Source'), s['source'])
    if abs(_num(getattr(obj, p('Scale'))) - s['scale']) > 1e-9:
        setattr(obj, p('Scale'), s['scale'])
    if abs(_num(getattr(obj, p('Rotation'))) - s['rotation']) > 1e-9:
        setattr(obj, p('Rotation'), s['rotation'])
    if s.get('fit'):
        _add(obj, 'App::PropertyBool', p('Fit'),
             'One image stretched over each face instead of repeated tiles')
        if not getattr(obj, p('Fit')):
            setattr(obj, p('Fit'), True)
        if p('FitSize') in obj.PropertiesList:          # percent, from a first test version
            for field in ('FitSize', 'FitX', 'FitY'):
                if p(field) in obj.PropertiesList:
                    obj.removeProperty(p(field))
        for field, key, doc in FIT_FIELDS:
            value = float(s.get(key, 0.0))
            _add(obj, 'App::PropertyDistance' if key in ('fit_x', 'fit_y') else
                 'App::PropertyLength', p(field), doc)
            if abs(_num(getattr(obj, p(field))) - value) > 1e-9:
                setattr(obj, p(field), value)
    else:
        for field in ('Fit', 'FitWidth', 'FitHeight', 'FitX', 'FitY', 'FitSize'):
            if p(field) in obj.PropertiesList:
                obj.removeProperty(p(field))
    if s['relief_source']:
        _add(obj, 'App::PropertyString', p('ReliefRef'), 'Where the relief map is',
             hidden=True)
        _add(obj, 'App::PropertyString', p('ReliefSource'), 'Name of the relief map', hidden=True)
        _add(obj, 'App::PropertyFloat', p('ReliefStrength'), 'Relief strength in percent')
        if getattr(obj, p('ReliefSource')) != s['relief_source']:
            setattr(obj, p('ReliefRef'), s.get('relief_ref') or
                    texture_store.ref_for(obj.Document, s['relief'], relief=True))
            setattr(obj, p('ReliefSource'), s['relief_source'])
        if abs(float(getattr(obj, p('ReliefStrength'))) - s['strength']) > 1e-9:
            setattr(obj, p('ReliefStrength'), s['strength'])
    elif p('ReliefSource') in obj.PropertiesList:
        setattr(obj, p('ReliefSource'), '')


def _delete(obj, k):
    for field in ('',) + FIELDS:
        name = '%s%s%d' % (PREFIX, field, k)
        if name in obj.PropertiesList:
            obj.removeProperty(name)


def _defaults(obj):
    """Settings a face starts from: the object's texture, else ShowRoom's defaults."""
    from SceneFX import textures
    image = textures.image_of(obj)
    scale = getattr(obj, 'TextureScale', None)
    if scale is None:
        from Utils import prefs
        fixed = prefs.get('DefTileSize')
        scale = fixed if fixed > 0 else textures.default_scale(obj)
    relief = textures.relief_of(obj)
    return dict(image=image, source=getattr(obj, 'TextureSource', '') or os.path.basename(image),
                scale=max(_num(scale), 1e-6), rotation=_num(getattr(obj, 'TextureRotation', 0.0)),
                fit=False, fit_w=0.0, fit_h=0.0, fit_x=0.0, fit_y=0.0, relief=relief,
                ref=getattr(obj, 'TextureImageRef', '') or '',
                relief_ref=(getattr(obj, 'TextureReliefRef', '') or '') if relief else '',
                relief_source=os.path.basename(relief) if relief else '',
                strength=textures.relief_strength(obj) if relief else 100.0)


def settings_of(obj, face):
    """What ``face`` shows: its group's settings, else the object's (``image`` '' if none)."""
    g = group_of(obj, face)
    return dict(g) if g is not None else _defaults(obj)


def set_faces(obj, faces, image=_UNSET, scale=_UNSET, rotation=_UNSET, strength=_UNSET,
              relief=_UNSET, fit=_UNSET, fit_w=_UNSET, fit_h=_UNSET, fit_x=_UNSET,
              fit_y=_UNSET):
    """Change what ``faces`` ('Face3', ...) of ``obj`` show.

    ``image``: a picture path, or '' to give the faces back to the object's texture.
    The other values change only the given faces, splitting their groups if needed."""
    from SceneFX import relief_maps, textures
    faces = set(faces)
    if not faces:
        return
    existing = groups(obj)
    # what each face shows now, then what it will show
    wanted = {}
    for face in faces:
        s = settings_of(obj, face)
        if image is not _UNSET:
            if not image:
                s = None
            else:
                s['image'], s['source'] = image, os.path.basename(image)
                s['ref'] = s['relief_ref'] = ''         # a new image: look it up
                found = relief_maps.relief_for(image)
                s['relief'], s['relief_source'] = found, os.path.basename(found) if found else ''
                if found:
                    s['strength'] = 100.0
        if s is not None:
            if not s.get('image'):
                continue                        # nothing to change the scale of
            if scale is not _UNSET:
                s['scale'] = max(float(scale), 1e-6)
            if rotation is not _UNSET:
                s['rotation'] = float(rotation)
            if fit is not _UNSET:
                s['fit'] = bool(fit)
            for key, value in (('fit_w', fit_w), ('fit_h', fit_h), ('fit_x', fit_x),
                               ('fit_y', fit_y)):
                if value is not _UNSET:
                    s[key] = float(value)
            if strength is not _UNSET:
                s['strength'] = max(0.0, float(strength))
            if relief is not _UNSET:
                s['relief'], s['relief_source'] = relief, os.path.basename(relief) if relief else ''
                s['relief_ref'] = ''
        wanted[face] = s

    # take the faces out of their groups, then put them where their settings are
    members = {g['k']: set(g['faces']) - set(wanted) for g in existing}
    by_key = {_settings_key(g): g['k'] for g in existing}
    settings = {g['k']: g for g in existing}
    new = {}
    for face, s in wanted.items():
        if s is None:
            continue
        k = by_key.get(_settings_key(s))
        if k is None:
            k = new.get(_settings_key(s))
        if k is None:
            k = max([0] + list(_all_keys(obj)) + list(members) + list(new.values())) + 1
            new[_settings_key(s)] = k
            members[k] = set()
            settings[k] = s
        members[k].add(face)
    for g in existing:
        k = g['k']
        if not members[k]:
            _delete(obj, k)
        elif members[k] != set(g['faces']):
            _set_faces(obj, k, members[k])
    for k in new.values():
        _write(obj, k, members[k], settings[k])
    textures.schedule(obj.Document)
