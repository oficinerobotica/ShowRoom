# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""What each ShowRoom panel shows and edits (see bridge.py for the format)."""
import math
import os

import FreeCAD as App

from Utils import view_utils
from Utils.resource_utils import iconPath, resources_path

TEXTURES_DIR = os.path.join(resources_path, 'Textures')

LIGHT_COLORS = ['#ffffff', '#fff2dc', '#ffe0b3', '#dce8ff', '#ffd2a6']
GRID_COLORS = ['#808080', '#b0b0b0', '#5a5a5a', '#3d7bd6']
GROUND_COLORS = ['#d9d9d9', '#f2f2f2', '#9a9a9a', '#e8e0d0']


# ------------------------------------------------------------------------------ helpers
def _navigation_labels(cfg):
    """Short labels of the navigation modes, in the order the property lists them."""
    from SceneFX import navigation
    short = {navigation.MODE_FULL: 'Keep',
             navigation.MODE_REDUCE_AO: 'Reduce AO',
             navigation.MODE_NO_AO: 'Pause AO',
             navigation.MODE_NONE: 'Pause all'}
    try:
        modes = cfg.getEnumerationsOfProperty('WhileNavigating')
    except Exception:
        modes = navigation.MODES
    return [short.get(mode, mode) for mode in modes]


def num(obj, name):
    value = getattr(obj, name)
    return float(getattr(value, 'Value', value))


def hex_color(color):
    return '#%02x%02x%02x' % tuple(int(round(max(0.0, min(1.0, c)) * 255)) for c in color[:3])


def rgb(hex_text):
    hex_text = hex_text.lstrip('#')
    return tuple(int(hex_text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def nice(value):
    """Round up to 1, 2 or 5 times a power of ten."""
    if value <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(value))
    for step in (1, 2, 5, 10):
        if value <= step * power + 1e-9:
            return step * power
    return 10 * power


def param(name, label, kind, section, get, set, **extra):
    p = dict(name=name, label=label, kind=kind, section=section, get=get, set=set)
    p.update(extra)
    return p


def prop(obj, name, label, kind, section, **extra):
    """A parameter bound to the property ``name`` of ``obj``."""
    if kind == 'color':
        def get():
            return hex_color(getattr(obj, name))

        def put(value):
            setattr(obj, name, rgb(value))
    elif kind in ('number', 'int', 'compass'):
        def get():
            return num(obj, name)

        def put(value):
            if abs(num(obj, name) - float(value)) > 1e-9:
                setattr(obj, name, value)
    else:
        def get():
            value = getattr(obj, name)
            return str(value) if kind == 'enum' else value

        def put(value):
            if getattr(obj, name) != value:
                setattr(obj, name, value)
    if kind == 'enum' and 'options' not in extra:
        extra['options'] = list(obj.getEnumerationsOfProperty(name))
    extra.setdefault('tip', obj.getDocumentationOfProperty(name))
    return param(name, label, kind, section, get, put, **extra)


def scene_extent(doc):
    """(center, size, lowest z) of the model shown in the first view of ``doc``."""
    view = view_utils.first_view(doc)
    box = view_utils.scene_bound_box(view, doc) if view is not None else None
    if box is None:
        return App.Vector(0, 0, 0), 0.0, 0.0
    center = App.Vector((box[0] + box[3]) / 2, (box[1] + box[4]) / 2, (box[2] + box[5]) / 2)
    size = App.Vector(box[3] - box[0], box[4] - box[1], box[5] - box[2]).Length
    return center, size, box[2]


def view_axes(doc):
    """(direction the view looks in, up direction of the view)."""
    view = view_utils.first_view(doc)
    forward, up = App.Vector(-1, 1, -1), App.Vector(0, 0, 1)
    if view is not None:
        try:
            forward = App.Vector(view.getViewDirection())
            up = view.getCameraOrientation().multVec(App.Vector(0, 1, 0))
        except Exception:
            pass
    forward.normalize()
    return forward, up


def fmt_len(value):
    return ('%.1f mm' % value) if abs(value) < 1000 else ('%.2f m' % (value / 1000.0))


class Model:
    """Common defaults."""
    title = ''
    icon = ''
    transaction = 'Edit'
    edited = None
    request_refresh = None      # set by the panel: call it when something not watched changed

    def __init__(self, doc):
        self.doc = doc

    def alive(self):
        return self.doc is not None and self.doc.Name in App.listDocuments()

    def subtitle(self):
        return ''

    def hidden(self):
        return []

    def info(self):
        return []

    def actions(self):
        return []

    def active_actions(self):
        return []

    def hint(self):
        return ''

    def galleries(self):
        return {}

    def watched(self):
        return []

    def structure(self):
        return None

    def trigger(self, name):
        return None

    def browse(self, name):
        return None

    def edit(self, name):
        return None

    def on_close(self, accepted):
        pass


def _object_alive(obj):
    try:
        return obj.Document is not None and obj.Name is not None and \
            obj.Document.getObject(obj.Name) is obj
    except Exception:
        return False


# ------------------------------------------------------------------------------ effects
def lights_of(doc):
    return [o for o in doc.Objects if getattr(getattr(o, 'Proxy', None), 'isDisplayToolsLight', False)]


class EffectsModel(Model):
    title = 'Scene settings'
    icon = iconPath('CreateCustomScene.svg')
    transaction = 'Edit scene settings'

    def __init__(self, cfg):
        super().__init__(cfg.Document)
        self.cfg = cfg
        self.edited = cfg

    def alive(self):
        return _object_alive(self.cfg)

    def subtitle(self):
        return self.doc.Label

    def structure(self):
        return tuple(o.Name for o in lights_of(self.doc))

    def watched(self):
        return [self.cfg] + lights_of(self.doc)

    def params(self):
        c = self.cfg
        _, size, _ = scene_extent(self.doc)
        ps = [
            prop(c, 'Shadows', 'Real-time shadows', 'bool', 'Shadows'),
            prop(c, 'ShadowCatcher', 'Shadow on an invisible ground', 'bool', 'Shadows'),
            prop(c, 'ShadowDarkness', 'Darkness', 'number', 'Shadows', min=0, max=1, step=0.05,
                 hardMin=0, hardMax=1),
            prop(c, 'ShadowSoftness', 'Softness', 'number', 'Shadows', min=0, max=1, step=0.05,
                 hardMin=0, hardMax=1),
            prop(c, 'ShadowQuality', 'Quality', 'enum', 'Shadows'),
            prop(c, 'AmbientOcclusion', 'Ambient occlusion', 'bool', 'Ambient occlusion'),
            prop(c, 'AOIntensity', 'Intensity', 'number', 'Ambient occlusion', min=0, max=4, step=0.1,
                 hardMin=0, hardMax=4),
            prop(c, 'AORadius', 'Radius', 'number', 'Ambient occlusion', min=0,
                 max=nice(max(size, 1.0) * 0.25), step=nice(max(size, 1.0) * 0.25) / 100,
                 unit='mm', special='Auto', hardMin=0),
            prop(c, 'AOQuality', 'Quality', 'enum', 'Ambient occlusion'),
        ]
        if hasattr(c, 'AOFromViewDepth'):
            ps.append(prop(c, 'AOFromViewDepth', 'From the view depth (experimental)', 'bool',
                           'Ambient occlusion'))
        lights = lights_of(self.doc)
        if lights:
            for light in lights:
                ps.append(self._light_row(light))
        else:
            ps.append(param('nolights', 'No lights yet: add a rig with the buttons above, or a '
                            'single light from the toolbar.', 'note', 'Lights', None, None))
        ps += [
            prop(c, 'WhileNavigating', 'While navigating', 'enum', 'Performance and turntable',
                 optionLabels=_navigation_labels(c)),
            prop(c, 'NavigationResumeDelay', 'Resume after', 'number', 'Performance and turntable',
                 min=0, max=2000, step=50, unit='ms', decimals=0, cast='int', hardMin=0, hardMax=5000),
            prop(c, 'TurntablePeriod', 'One turn in', 'number', 'Performance and turntable',
                 min=-60, max=60, step=1, unit='s', decimals=0),
        ]
        return ps

    def _light_row(self, light):
        def get():
            return dict(on=bool(light.ViewObject.Visibility), intensity=float(light.Intensity),
                        cast=bool(getattr(light, 'CastShadows', False)),
                        canCast=hasattr(light, 'CastShadows'), color=hex_color(light.Color))

        def put(value, field):
            if field == 'on':
                light.ViewObject.Visibility = bool(value)
            elif field == 'intensity':
                light.Intensity = max(0.0, min(1.0, float(value)))
            elif field == 'cast' and hasattr(light, 'CastShadows'):
                light.CastShadows = bool(value)
        return param('light:' + light.Name, light.Label, 'light', 'Lights', get, put,
                     tip='Light on/off, intensity, shadows. "…" edits the light.')

    def hidden(self):
        c = self.cfg
        out = []
        if not (c.Shadows or c.ShadowCatcher):
            out += ['ShadowDarkness', 'ShadowSoftness', 'ShadowQuality']
        if not c.AmbientOcclusion:
            out += ['AOIntensity', 'AORadius', 'AOQuality', 'AOFromViewDepth']
        return out

    def info(self):
        lights = lights_of(self.doc)
        on = [l for l in lights if l.ViewObject.Visibility]
        casters = [l for l in on if getattr(l, 'CastShadows', False)]
        shadow_status = 'none'
        if self.cfg.Shadows:
            shadow_status = 'ok' if casters else 'warn'
        return [dict(label='Lights on', value='%d of %d' % (len(on), len(lights)), status='none', gauge=-1),
                dict(label='Shadow casters', value=str(len(casters)) if casters or not self.cfg.Shadows
                     else 'none: no shadows', status=shadow_status, gauge=-1)]

    def actions(self):
        return [dict(name='rig:three', label='Three-point lights'),
                dict(name='rig:studio', label='Studio lights'),
                dict(name='rig:sun', label='Sun'),
                dict(name='turntable', label='Turntable')]

    def active_actions(self):
        from SceneFX import turntable
        return ['turntable'] if turntable.is_running() else []

    def hint(self):
        return 'OK keeps the changes, Cancel puts everything back as it was.'

    def trigger(self, name):
        from CoinLights import rigs
        if name == 'rig:three':
            rigs.createThreePoint(self.doc)
        elif name == 'rig:studio':
            rigs.createStudio(self.doc)
        elif name == 'rig:sun':
            rigs.createSun(self.doc)
        elif name == 'turntable':
            from SceneFX import turntable
            view = view_utils.first_view(self.doc)
            if view is not None:
                turntable.toggle(view, self.doc)
        return None

    def edit(self, name):
        light = self.doc.getObject(name.partition(':')[2])
        return ('edit', light) if light is not None else None


# ------------------------------------------------------------------------------- lights
class LightModel(Model):
    transaction = 'Edit light'

    TITLES = {'PointLight': 'Point light', 'DirectionalLight': 'Directional light',
              'SpotLight': 'Spot light'}
    ICONS = {'PointLight': 'CreatePointLight.svg', 'DirectionalLight': 'CreateDirectionalLight.svg',
             'SpotLight': 'CreateSpotLight.svg'}

    def __init__(self, obj):
        super().__init__(obj.Document)
        self.obj = obj
        self.edited = obj
        self.kind = obj.Proxy.type
        self.title = self.TITLES.get(self.kind, 'Light')
        self.icon = iconPath(self.ICONS.get(self.kind, 'CreatePointLight.svg'))

    def alive(self):
        return _object_alive(self.obj)

    def subtitle(self):
        return self.obj.Label

    def watched(self):
        import create_scene_config
        cfg = create_scene_config.getSceneFolder(self.doc)
        return [self.obj] + ([cfg] if cfg is not None else [])

    def params(self):
        o = self.obj
        ps = [prop(o, 'Color', 'Color', 'color', 'Light', presets=LIGHT_COLORS),
              prop(o, 'Intensity', 'Intensity', 'number', 'Light', min=0, max=1, step=0.05,
                   hardMin=0, hardMax=1)]
        if hasattr(o, 'CastShadows'):
            ps.append(prop(o, 'CastShadows', 'Casts shadows', 'bool', 'Light'))
        if self.kind == 'DirectionalLight':
            ps += [prop(o, 'Azimuth', 'Comes from (azimuth)', 'number', 'Direction', min=0, max=360,
                        step=1, unit='°', decimals=0),
                   prop(o, 'Elevation', 'Height above horizon', 'number', 'Direction', min=-90,
                        max=90, step=1, unit='°', decimals=0, hardMin=-90, hardMax=90)]
        if hasattr(o, 'Location'):
            def get_loc():
                v = o.Location
                return [round(v.x, 4), round(v.y, 4), round(v.z, 4)]

            def set_loc(value):
                o.Location = App.Vector(*value)
            ps.append(param('Location', 'Position', 'vector', 'Position', get_loc, set_loc,
                            unit='mm', decimals=1, tip=o.getDocumentationOfProperty('Location')))
        if self.kind == 'SpotLight':
            from CoinLights.directional_light import DirectionalLight as D

            def angles():
                a = D.anglesOf(o.Direction) or (0.0, 0.0)
                return (a[0] if a[0] is not None else 0.0), a[1]

            def set_aim(which):
                def put(value):
                    az, el = angles()
                    if which == 'az':
                        az = float(value)
                    else:
                        el = max(-90.0, min(90.0, float(value)))
                    o.Direction = D.directionOf(az, el)
                return put
            ps += [param('AimAzimuth', 'Comes from (azimuth)', 'number', 'Aim',
                         lambda: angles()[0] % 360.0, set_aim('az'), min=0, max=360, step=1,
                         unit='°', decimals=0, tip='Compass direction the spot shines from'),
                   param('AimElevation', 'Height above horizon', 'number', 'Aim',
                         lambda: angles()[1], set_aim('el'), min=-90, max=90, step=1, unit='°',
                         decimals=0, tip='How steeply the spot shines down'),
                   prop(o, 'CutOffAngle', 'Cone half angle', 'number', 'Cone', min=1, max=90,
                        step=1, unit='°', decimals=0, hardMin=1, hardMax=90),
                   prop(o, 'DropOffRate', 'Fade towards the border', 'number', 'Cone', min=0,
                        max=1, step=0.05, hardMin=0, hardMax=1)]
        ps.append(prop(o, 'ShowManipulator', 'Show the gizmo in the 3D view', 'bool', 'Gizmo'))
        return ps

    def hidden(self):
        return []

    def info(self):
        import create_scene_config
        cfg = create_scene_config.getSceneFolder(self.doc)
        if not hasattr(self.obj, 'CastShadows'):
            shadows = dict(label='Shadows', value='not for point lights', status='none', gauge=-1)
        elif not self.obj.CastShadows:
            shadows = dict(label='Shadows', value='off', status='none', gauge=-1)
        elif cfg is not None and cfg.Shadows:
            shadows = dict(label='Shadows', value='cast', status='ok', gauge=-1)
        else:
            shadows = dict(label='Shadows', value='scene shadows off', status='warn', gauge=-1)
        state = 'on' if self.obj.ViewObject.Visibility else 'off (hidden)'
        return [dict(label='Light', value=state, status='none' if self.obj.ViewObject.Visibility else 'warn',
                     gauge=-1), shadows]

    SUN = {'morning': (100.0, 18.0), 'noon': (180.0, 62.0), 'evening': (260.0, 14.0)}

    def actions(self):
        acts = [dict(name='view', label='From the view', primary=True)]
        if self.kind == 'SpotLight':
            acts.append(dict(name='aim', label='Aim at the model'))
        elif self.kind == 'DirectionalLight':
            acts += [dict(name='morning', label='Morning'), dict(name='noon', label='Noon'),
                     dict(name='evening', label='Evening')]
        return acts

    def active_actions(self):
        if self.kind != 'DirectionalLight':
            return []
        az, el = num(self.obj, 'Azimuth') % 360.0, num(self.obj, 'Elevation')
        return [n for n, (a, e) in self.SUN.items() if abs(a - az) < 0.5 and abs(e - el) < 0.5]

    def hint(self):
        if self.kind == 'SpotLight':
            return 'In the 3D view: drag the blue target onto the model, the orange grip opens the cone.'
        if self.kind == 'DirectionalLight':
            return 'In the 3D view: drag the blue grip around the compass and the orange one up the arc.'
        return 'In the 3D view: drag the icon, or an arrow to move along one axis.'

    def trigger(self, name):
        o = self.obj
        if name in self.SUN and self.kind == 'DirectionalLight':
            o.Azimuth, o.Elevation = self.SUN[name]
            return None
        center, size, _ = scene_extent(self.doc)
        forward, up = view_axes(self.doc)
        if name == 'view':
            if self.kind == 'DirectionalLight':
                o.Direction = forward
            else:
                distance = max(size, 10.0)
                o.Location = center - forward * distance + up * (0.4 * distance)
                if self.kind == 'SpotLight':
                    o.Target = center
        elif name == 'aim' and self.kind == 'SpotLight':
            if (center - o.Location).Length > 1e-9:
                o.Target = center
        return None


# --------------------------------------------------------------------------------- grid
class GridModel(Model):
    title = 'Dynamic grid'
    icon = iconPath('CreateDynamicGrid.svg')
    transaction = 'Edit grid'

    def __init__(self, obj):
        super().__init__(obj.Document)
        self.obj = obj
        self.edited = obj

    def alive(self):
        return _object_alive(self.obj)

    def subtitle(self):
        return self.obj.Label

    def watched(self):
        return [self.obj]

    def params(self):
        o = self.obj
        size = max(num(o, 'Size'), 10)

        def get_z():
            return o.Placement.Base.z

        def set_z(value):
            pl = o.Placement
            pl.Base.z = float(value)
            o.Placement = pl
        return [
            prop(o, 'Size', 'Size', 'number', 'Grid', min=10, max=max(1000, nice(size * 2)), step=10,
                 unit='mm', decimals=0, cast='int', hardMin=1),
            prop(o, 'Spacing', 'Spacing', 'number', 'Grid', min=1, max=max(100, nice(size / 5)), step=1,
                 unit='mm', decimals=0, cast='int', hardMin=1),
            prop(o, 'Style', 'Style', 'enum', 'Grid', tip='The compass rose has north on +Y, '
                 'like the sun compass of the lights'),
            prop(o, 'Color', 'Line color', 'color', 'Grid', presets=GRID_COLORS),
            prop(o, 'Dynamic', 'Follow the bottom of the model', 'bool', 'Placement'),
            prop(o, 'ZOffset', 'Gap below the model', 'number', 'Placement', min=-50, max=50, step=0.5,
                 unit='mm', decimals=1, tip='Negative = below the lowest point'),
            prop(o, 'CenterOnScene', 'Centered under the model', 'bool', 'Placement'),
            param('Height', 'Height', 'number', 'Placement', get_z, set_z, min=-500, max=500, step=1,
                  unit='mm', decimals=1, tip='Height of the grid when it does not follow the model'),
            prop(o, 'GroundPlane', 'Solid ground (receives shadows)', 'bool', 'Ground'),
            prop(o, 'GroundColor', 'Ground color', 'color', 'Ground', presets=GROUND_COLORS),
        ]

    def hidden(self):
        out = ['Height'] if self.obj.Dynamic else ['ZOffset', 'CenterOnScene']
        if not self.obj.GroundPlane:
            out.append('GroundColor')
        return out

    def info(self):
        center, size, bottom = scene_extent(self.doc)
        if size <= 0:
            return []
        return [dict(label='Model bottom', value=fmt_len(bottom), status='none', gauge=-1),
                dict(label='Model size', value=fmt_len(size), status='none', gauge=-1)]

    def actions(self):
        return [dict(name='fit', label='Fit to the model', primary=True)]

    def hint(self):
        return 'The grid cannot be picked in the 3D view: select it in the tree.'

    def trigger(self, name):
        if name == 'fit':
            from HelperTools import dynamic_grid
            dynamic_grid.fit_to_model(self.obj)
        return None


# ----------------------------------------------------------------------------- textures
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff', '.webp')


def _images_in(folder):
    out = []
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().endswith(IMAGE_EXT))
    except OSError:
        names = []
    from SceneFX import relief_maps
    for name in names:
        if relief_maps.is_relief_map(name):
            continue                    # Stone_normal.png is the relief of Stone.jpg
        stem = os.path.splitext(name)[0].replace('_', ' ').replace('-', ' ')
        label = ''.join((' ' + ch if ch.isupper() and i and stem[i - 1].islower() else ch)
                        for i, ch in enumerate(stem))
        out.append((os.path.join(folder, name), label))
    return out


def user_texture_dir():
    return App.ParamGet('User parameter:BaseApp/Preferences/Mod/ShowRoom').GetString('UserTextureDir', '')


def bundled_textures():
    """ShowRoom's textures, then the ones in the user's own folder (Settings, Textures)."""
    out = _images_in(TEXTURES_DIR)
    folder = user_texture_dir()
    if folder and os.path.isdir(folder) and os.path.normpath(folder) != os.path.normpath(TEXTURES_DIR):
        out += _images_in(folder)
    # textures of the material libraries in the user's config folder (the same
    # images FreeCAD's Appearance cards and the LuxCore renders use)
    import glob
    seen = {os.path.normcase(p) for p, _ in out}
    for d in sorted(glob.glob(os.path.join(App.getUserAppDataDir(), 'Material', '*', 'Textures'))):
        out += [(p, l) for p, l in _images_in(d) if os.path.normcase(p) not in seen]
    return out


VIEW_PROPERTIES = ('DisplayMode', 'ShapeAppearance', 'ShapeColor', 'Transparency', 'Lighting',
                   'DrawStyle', 'LineColor', 'LineWidth', 'PointColor', 'PointSize')


# Shininess: Coin raises the cosine to 128 x shininess. The highlight shrinks very fast on
# the first values (from all the face to a spot at 0.05), then hardly moves: the slider
# goes through the exponent on a log scale, so that each step changes it about as much.
_SHINE_BASE = 128.0


def _shine_to_slider(value):
    value = min(max(float(value), 0.0), 1.0)
    return 100.0 * math.log(1.0 + (_SHINE_BASE - 1.0) * value) / math.log(_SHINE_BASE)


def _slider_to_shine(percent):
    s = min(max(float(percent), 0.0), 100.0) / 100.0
    return (_SHINE_BASE ** s - 1.0) / (_SHINE_BASE - 1.0)


# A low shininess alone does not look matte: the exponent near 0 spreads the highlight
# over the whole face, which then looks brighter, not duller.  In the panel the slider is
# a gloss: the highlight also gets weaker towards 0 (SpecularColor), so that left is
# matte and right is glossy.  FreeCAD's own Shininess property is left as it is.
GLOSS_SPECULAR = 0.9
_TINT_TOLERANCE = 0.01          # a highlight greyer than this is grey


def _gloss_specular(percent, old):
    """The highlight of a gloss: grey, or as tinted as before (a metal keeps its colour)."""
    level = GLOSS_SPECULAR * min(max(float(percent), 0.0), 100.0) / 100.0
    old = tuple(old)
    top = max(old[:3])
    if top > 0.0 and top - min(old[:3]) > _TINT_TOLERANCE:
        return tuple(level * c / top for c in old[:3]) + (old[3:4] or (1.0,))
    return (level, level, level) + (old[3:4] or (1.0,))


# Materials: a look in one click, like the appearances of other CAD programs.  Each one
# has its usual colour and a character that the colour does not change: how dark the
# colour is drawn (kd: metals are mostly their highlight), how strong and how small the
# highlight is, whether the highlight takes the colour (tint: metals), the light it
# takes everywhere (ambient), its transparency and how much of the studio it reflects
# (see SceneFX.reflections).  Only FreeCAD's own material fields are written, and the
# reflection; the material of a part is read back from those values.
MATERIALS = (
    dict(name='matte_plastic', label='Matte plastic', color=(0.24, 0.49, 0.79), kd=0.95,
         specular=0.06, tint=0.0, shininess=0.05, ambient=0.2, transparency=0, reflection=0,
         tip='Matte plastic: the colour as it is, a faint wide sheen.'),
    dict(name='glossy_plastic', label='Glossy plastic', color=(0.75, 0.15, 0.12), kd=0.9,
         specular=0.75, tint=0.0, shininess=0.55, ambient=0.2, transparency=0, reflection=10,
         tip='Glossy plastic: small bright white highlights.'),
    dict(name='abs', label='ABS', color=(0.16, 0.16, 0.17), kd=1.0, specular=0.22, tint=0.0,
         shininess=0.10, ambient=0.2, transparency=0, reflection=0,
         tip='ABS: satin, a soft white sheen.'),
    dict(name='rubber', label='Rubber', color=(0.09, 0.09, 0.09), kd=1.0, specular=0.06,
         tint=0.0, shininess=0.02, ambient=0.1, transparency=0, reflection=0,
         tip='Rubber: dark and dull, almost no highlight.'),
    dict(name='matte_metal', label='Matte metal', color=(0.78, 0.79, 0.80), kd=0.55,
         specular=0.55, tint=0.6, shininess=0.10, ambient=0.25, transparency=0, reflection=25,
         tip='Matte metal: brushed or blasted, a wide sheen and a blurred reflection.'),
    dict(name='polished_metal', label='Polished metal', color=(0.78, 0.79, 0.80), kd=0.42,
         specular=1.0, tint=0.3, shininess=0.85, ambient=0.35, transparency=0, reflection=60,
         tip='Polished metal: the room around shows in it.'),
    dict(name='anodized', label='Anodized', color=(0.20, 0.40, 0.75), kd=0.55, specular=0.6,
         tint=0.8, shininess=0.20, ambient=0.25, transparency=0, reflection=15,
         tip='Anodized aluminium: a coloured metal with a soft sheen.'),
    dict(name='brass', label='Brass', color=(0.85, 0.68, 0.32), kd=0.55, specular=1.0,
         tint=1.0, shininess=0.6, ambient=0.3, transparency=0, reflection=50,
         tip='Brass: highlights and reflections take the colour of the metal.'),
    dict(name='copper', label='Copper', color=(0.85, 0.48, 0.32), kd=0.5, specular=1.0,
         tint=1.0, shininess=0.6, ambient=0.3, transparency=0, reflection=50,
         tip='Copper: a warm metal, tinted reflections.'),
    dict(name='glass', label='Glass', color=(0.75, 0.88, 0.92), kd=0.6, specular=1.0,
         tint=0.0, shininess=0.9, ambient=0.2, transparency=75, reflection=30,
         tip='Glass: see-through, very glossy, reflects the room.'),
)
_MATERIAL = {m['name']: m for m in MATERIALS}
MATERIALS_DIR = os.path.join(resources_path, 'Materials')
_MATERIAL_TOLERANCE = 0.02      # float32 in FreeCAD's material, rounding of the colour
MATERIAL_TEXTURE_NOTE = ('The material does not show on the image of a texture, only on '
                         'the faces without one.')
MATERIAL_FACES_NOTE = 'Reflections show on whole bodies only, not on single faces.'


def _material_fields(material, base):
    """FreeCAD's material fields for ``material`` in the colour ``base`` (r, g, b)."""
    base = tuple(min(max(float(c), 0.0), 1.0) for c in tuple(base)[:3])
    top = max(base) or 1.0
    tint = material['tint']
    specular = tuple(material['specular'] * ((1.0 - tint) + tint * c / top) for c in base)
    ambient = (tuple(material['ambient'] * c for c in base) if tint
               else (material['ambient'],) * 3)
    return dict(DiffuseColor=tuple(material['kd'] * c for c in base),
                SpecularColor=specular, AmbientColor=ambient,
                Shininess=material['shininess'], Transparency=material['transparency'] / 100.0)


def _default_fields(color):
    """The material FreeCAD gives a new shape (its "Default" appearance), in ``color``
    (the colour is the user's preference, the rest is fixed: FreeCAD 1.0 to 26.3)."""
    fields = dict(AmbientColor=(0.333, 0.333, 0.333), SpecularColor=(0.533, 0.533, 0.533),
                  Shininess=0.9, Transparency=0.0)
    fields['DiffuseColor'] = tuple(color)[:3]
    return fields


def _apply_material(m, material, base=None):
    """``material`` on the FreeCAD material ``m``, in its usual colour or in ``base``."""
    _set_fields(m, _material_fields(material, base if base is not None
                                    else material['color']))


def _set_fields(m, fields):
    for name, value in fields.items():
        if name.endswith('Color'):
            alpha = tuple(getattr(m, name))[3:4] or (1.0,)
            value = tuple(value) + alpha
        setattr(m, name, value)


def _material_of(m):
    """The material ``m`` shows, or None for a look of its own."""
    diffuse = tuple(m.DiffuseColor)[:3]
    for material in MATERIALS:
        base = tuple(min(c / material['kd'], 1.0) for c in diffuse)
        wanted = _material_fields(material, base)
        if abs(float(m.Shininess) - wanted['Shininess']) > _MATERIAL_TOLERANCE:
            continue
        if abs(float(m.Transparency) - wanted['Transparency']) > _MATERIAL_TOLERANCE:
            continue
        if all(abs(a - b) <= _MATERIAL_TOLERANCE
               for name in ('SpecularColor', 'AmbientColor')
               for a, b in zip(tuple(getattr(m, name))[:3], wanted[name])):
            return material
    return None


def _base_color(m):
    """The colour the Color row shows: the material's own colour, before it is darkened."""
    material = _material_of(m)
    diffuse = tuple(m.DiffuseColor)[:3]
    if material is None:
        return diffuse
    return tuple(min(c / material['kd'], 1.0) for c in diffuse)


def _set_diffuse(m, color):
    """A new colour; a material keeps its character (and its own shininess and
    transparency, if they were changed by hand they are not recognised: colour only)."""
    material = _material_of(m)
    if material is None:
        alpha = m.DiffuseColor[3] if len(m.DiffuseColor) > 3 else 1.0
        m.DiffuseColor = rgb(color) + (alpha,)
    else:
        _apply_material(m, material, rgb(color))


def _material_url(name):
    path = os.path.join(MATERIALS_DIR, name + '.png')
    return _url(path) if os.path.isfile(path) else ''


SHINE = dict(min=0, max=100, step=5, unit='%', decimals=0, hardMin=0, hardMax=100,
             tip='0 % = matte, 100 % = glossy (a small bright highlight)')


def _redraw_faces(vo):
    """Make FreeCAD draw the new face colours now.  Its face node keeps what it drew
    (colours included) until the node itself changes: new values of colours already
    split by face did not show until a face was highlighted or the selection changed."""
    try:
        from SceneFX import textures
        faces = textures._find_type(vo.RootNode, 'SoBrepFaceSet')
        if faces is not None:
            faces.touch()
    except Exception:
        pass


class AppearanceModel(Model):
    """Colour, transparency, lines, points and texture of the selected objects."""
    title = 'Appearance'
    icon = iconPath('Appearance.svg')
    transaction = 'Appearance'

    def __init__(self, owners):
        super().__init__(owners[0].Document)
        self.owners = owners
        import FreeCADGui
        # the selected objects themselves: a link in an assembly stands for its part
        # (create_texture_tools._linked), but it is the link that FreeCAD highlights
        selected = list(FreeCADGui.Selection.getSelection())
        # view properties are not always undone with the transaction: keep them for Cancel
        self.saved = [(o, {n: _copy(getattr(o.ViewObject, n)) for n in VIEW_PROPERTIES
                           if n in o.ViewObject.PropertiesList}) for o in owners]
        # textures on single faces: the panel keeps the faces picked in the 3D view
        # itself and draws their outline; FreeCAD's selection is emptied, so that its
        # colour does not hide the changes (a click in the empty space loses nothing)
        self.faces = []                 # [(owner, 'Face3'), ...]
        self._clearing = False
        self._clear_pending = False
        self._read_selection()
        self.mode = 'faces' if self.faces else 'object'
        self._observer = _FacePicker(self)
        FreeCADGui.Selection.addObserver(self._observer)
        if self.mode == 'faces':
            self._take_selection()
            self._show_outline()
        # a selected body is drawn as a bounding box: its colours and images stay visible
        self.selection_styles = []
        from SceneFX import textures
        views = [getattr(o, 'ViewObject', None) for o in selected]
        for o in owners:
            views += [o.ViewObject, getattr(textures._source(o), 'ViewObject', None)]
        for v in views:
            if v is not None and all(v is not w for w, _ in self.selection_styles):
                try:
                    if 'SelectionStyle' in v.PropertiesList and \
                            str(v.SelectionStyle) != 'BoundBox':
                        self.selection_styles.append((v, str(v.SelectionStyle)))
                        v.SelectionStyle = 'BoundBox'
                except Exception:
                    pass

    # ------------------------------------------------------------------- faces
    def _face_of(self, obj, sub):
        """(owner, 'FaceN') for a picked face of one of our objects, else None."""
        from SceneFX import textures
        element = (sub or '').split('.')[-1]
        if not element.startswith('Face') or obj is None:
            return None
        if '.' in (sub or ''):                     # 'Pad.Face3' picked on the Body
            leaf = obj.Document.getObject(sub.split('.')[-2]) or obj
        else:
            leaf = obj
        owner = textures.texture_owner(leaf)
        if owner not in self.owners:
            return None
        if leaf is not owner and leaf is not textures._source(owner):
            return None                             # a face of a feature that is not shown
        return owner, element

    def _read_selection(self):
        """Add the faces now selected in FreeCAD (never takes any away)."""
        added = [f for f in self._selected_faces() if f not in self.faces]
        self.faces += added
        return bool(added)

    def _selected_faces(self):
        """Our faces now in FreeCAD's selection (resolved to the feature that shows them:
        the arguments of the selection observer name the top object inside an assembly).
        All documents: in an assembly the parts are often links to other files, so the
        body lives in its own document while the click is made in the assembly's."""
        import FreeCADGui
        out = []
        for item in FreeCADGui.Selection.getSelectionEx('*'):
            for sub in item.SubElementNames:
                face = self._face_of(item.Object, sub)
                if face is not None and face not in out:
                    out.append(face)
        return out

    def _pick(self):
        """Faces clicked in the 3D view: added, or taken away with Ctrl."""
        if self.mode != 'faces' or not self.alive():
            return
        picked = self._selected_faces()
        if not picked:
            return
        from PySide import QtCore, QtWidgets
        ctrl = bool(QtWidgets.QApplication.keyboardModifiers() & QtCore.Qt.ControlModifier)
        for face in picked:
            if ctrl and face in self.faces:
                self.faces.remove(face)
            elif face not in self.faces:
                self.faces.append(face)
        self._take_selection()
        self._faces_changed()

    def _take_selection(self):
        """Empty FreeCAD's selection once it has finished selecting what was clicked."""
        if self._clear_pending:
            return
        from PySide import QtCore
        self._clear_pending = True

        def clear():
            self._clear_pending = False
            if self.mode != 'faces' or not self.alive():
                return
            import FreeCADGui
            self._clearing = True
            try:
                FreeCADGui.Selection.clearSelection()      # all documents
            except Exception:
                pass
            finally:
                self._clearing = False
        QtCore.QTimer.singleShot(0, clear)

    def _select_in_freecad(self):
        """Give the faces back to FreeCAD's selection (when the panel closes)."""
        import FreeCADGui
        from SceneFX import textures
        self._clearing = True
        try:
            for owner, face in self.faces:
                if _object_alive(owner):
                    FreeCADGui.Selection.addSelection(textures._source(owner), face)
        except Exception:
            pass
        finally:
            self._clearing = False

    def _show_outline(self):
        from SceneFX import textures
        for owner in self.owners:
            if not _object_alive(owner):
                continue
            faces = [f for o, f in self.faces if o is owner] if self.mode == 'faces' else []
            try:
                textures.show_outline(owner, faces)
            except Exception as error:
                App.Console.PrintLog('ShowRoom: face outline skipped: %s\n' % error)

    def _faces_changed(self):
        self._show_outline()
        if self.request_refresh is not None:
            self.request_refresh()

    def _face_targets(self):
        """{owner: [faces]} of the picked faces."""
        out = {}
        for owner, face in self.faces:
            out.setdefault(owner, []).append(face)
        return out

    def _first_face(self):
        from SceneFX import texture_faces
        if not self.faces:
            return None
        owner, face = self.faces[0]
        return texture_faces.settings_of(owner, face)

    def _set_faces(self, **changes):
        from SceneFX import texture_faces
        for owner, faces in self._face_targets().items():
            texture_faces.set_faces(owner, faces, **changes)

    def alive(self):
        return all(_object_alive(o) for o in self.owners)

    def subtitle(self):
        labels = [o.Label for o in self.owners]
        return ', '.join(labels[:3]) + (' +%d' % (len(labels) - 3) if len(labels) > 3 else '')

    def watched(self):
        return list(self.owners)

    # ------------------------------------------------------------------- texture
    def _textured(self):
        from SceneFX import textures
        return [o for o in self.owners if textures.image_of(o)]

    def structure(self):
        from SceneFX import textures
        if self.mode == 'faces':
            first = self._first_face()
            return ('faces', bool(self.faces), bool(first and first['image']),
                    bool(first and first['relief']), bool(first and first.get('fit')))
        textured = self._textured()
        return ('object', bool(textured), any(textures.relief_of(o) for o in textured))

    def _current(self):
        """The image as an option name: the bundled file it came from, the stored copy or ''."""
        from SceneFX import textures
        if self.mode == 'faces':
            first = self._first_face()
            path, source = (first['image'], first['source']) if first else ('', '')
        else:
            owner = self.owners[0]
            path = textures.image_of(owner)
            source = getattr(owner, 'TextureSource', '') or os.path.basename(path)
        if not path:
            return ''
        for bundled, _ in bundled_textures():
            if os.path.basename(bundled) == source:
                return bundled
        return path

    def galleries(self):
        items = [dict(name='', label='None', url='')]
        items += [dict(name=path, label=label, url=_url(path)) for path, label in bundled_textures()]
        current = self._current()
        if current and all(item['name'] != current for item in items):
            items.append(dict(name=current, label='Custom', url=_url(current)))
        materials = self._material_items()
        return {'Texture': items, 'Material': materials, 'FaceMaterial': materials}

    def _set_texture(self, value):
        from SceneFX import textures
        if self.mode == 'faces':
            self._set_faces(image=value or '')
            return
        for owner in self.owners:
            if value:
                textures.apply(owner, value)
            else:
                textures.clear(owner)

    # ------------------------------------------------------------------- view props
    def _view(self, name):
        return [o.ViewObject for o in self.owners if name in o.ViewObject.PropertiesList]

    def _vparam(self, name, label, kind, section, **extra):
        views = self._view(name)
        if not views:
            return None
        first = views[0]

        def get():
            value = getattr(first, name)
            if kind == 'color':
                return hex_color(value)
            if kind == 'enum':
                return str(value)
            return float(getattr(value, 'Value', value))

        def put(value):
            for vo in views:
                if kind == 'color':
                    value_ = rgb(value)
                elif kind == 'int' or extra.get('cast') == 'int':
                    value_ = int(round(float(value)))
                elif kind == 'number':
                    value_ = float(value)
                else:
                    value_ = value
                if getattr(vo, name) != value_:
                    setattr(vo, name, value_)
        if kind == 'enum' and 'options' not in extra:
            extra['options'] = list(first.getEnumerationsOfProperty(name))
        extra.setdefault('tip', first.getDocumentationOfProperty(name) or '')
        return param(name, label, kind, section, get, put, **extra)

    def _material_param(self, name, label, kind, section='Shape', **extra):
        """A field of the shape material (all faces), falling back to ShapeColor."""
        views = self._view('ShapeAppearance')
        legacy = self._view('ShapeColor') if not views else []
        if not views and not legacy:
            return None

        def get():
            if views:
                material = views[0].ShapeAppearance[0]
                value = getattr(material, name)
                if name == 'Shininess':
                    return _shine_to_slider(value)
                if name == 'DiffuseColor':
                    return hex_color(_base_color(material))
                return hex_color(value) if kind == 'color' else float(value)
            return hex_color(legacy[0].ShapeColor) if kind == 'color' else 0.0

        def put(value):
            percent = value
            if name == 'Shininess':
                value = _slider_to_shine(value)
            if views:
                for vo in views:
                    materials = list(vo.ShapeAppearance)
                    for m in materials:
                        if kind == 'color':
                            _set_diffuse(m, value)
                        else:
                            setattr(m, name, float(value))
                            if name == 'Shininess':
                                m.SpecularColor = _gloss_specular(percent, m.SpecularColor)
                    vo.ShapeAppearance = materials
                from SceneFX import reflections     # the tint and blur of the reflection
                reflections.schedule(self.owners[0].Document if self.owners else None)
            elif kind == 'color':
                for vo in legacy:
                    vo.ShapeColor = rgb(value)
        if legacy and kind != 'color':
            return None
        return param('Material' + name, label, kind, section, get, put, **extra)

    def mode_buttons(self):
        return [dict(name='mode:body', label='Body', active=self.mode == 'object'),
                dict(name='mode:faces', label='Faces', active=self.mode == 'faces'),
                dict(name='clearfaces', label='Clear')]

    def _set_mode(self, mode):
        if mode != self.mode:
            self.mode = mode
            if mode == 'faces':
                self._read_selection()
                self._take_selection()
            self._show_outline()

    # per-face colour, transparency and shininess: one material per face of the shown shape
    def _face_materials(self):
        """[(view object, number of faces, [face indices])] for the picked faces."""
        from SceneFX import textures
        out = []
        for owner, faces in self._face_targets().items():
            source = textures._source(owner)
            vo = getattr(source, 'ViewObject', None)
            if vo is None or 'ShapeAppearance' not in vo.PropertiesList:
                continue
            try:
                count = len(source.Shape.Faces)
            except Exception:
                continue
            index = [int(f[4:]) - 1 for f in faces if f[4:].isdigit() and 0 < int(f[4:]) <= count]
            if index:
                out.append((vo, count, index))
        return out

    def _face_material_param(self, name, label, kind, section='Shape', **extra):
        scale = 100.0 if name == 'Transparency' else 1.0

        def get():
            targets = self._face_materials()
            if not targets:
                return '#cccccc' if kind == 'color' else 0.0
            vo, _count, index = targets[0]
            materials = vo.ShapeAppearance
            m = materials[index[0]] if index[0] < len(materials) else materials[0]
            value = getattr(m, name)
            if name == 'Shininess':
                return _shine_to_slider(value)
            if name == 'DiffuseColor':
                return hex_color(_base_color(m))
            return hex_color(value) if kind == 'color' else float(value) * scale

        def put(value):
            percent = value
            if name == 'Shininess':
                value = _slider_to_shine(value) * scale
            for vo, count, index in self._face_materials():
                materials = _per_face(vo.ShapeAppearance, count)
                for i in index:
                    m = materials[i]
                    if kind == 'color':
                        _set_diffuse(m, value)
                    else:
                        setattr(m, name, float(value) / scale)
                        if name == 'Shininess':
                            m.SpecularColor = _gloss_specular(percent, m.SpecularColor)
                vo.ShapeAppearance = materials
                _redraw_faces(vo)
        return param('Face' + name, label, kind, section, get, put, **extra)

    def _material_gallery_param(self):
        """The Material gallery: on the whole shape, or on the picked faces."""
        faces = self.mode == 'faces'
        views = [] if faces else self._view('ShapeAppearance')
        if not faces and not views:
            return None

        def get():
            if faces:
                targets = self._face_materials()
                if not targets:
                    return ''
                vo, _count, index = targets[0]
                materials = vo.ShapeAppearance
                m = materials[index[0]] if index[0] < len(materials) else materials[0]
            else:
                m = views[0].ShapeAppearance[0]
            material = _material_of(m)
            return material['name'] if material else ''

        def put(value):
            from SceneFX import reflections
            material = _MATERIAL.get(value)
            if material is None:
                return
            if faces:
                for vo, count, index in self._face_materials():
                    materials = _per_face(vo.ShapeAppearance, count)
                    for i in index:
                        _apply_material(materials[i], material)
                    vo.ShapeAppearance = materials
                    _redraw_faces(vo)
                return
            for vo in views:
                materials = list(vo.ShapeAppearance)
                for m in materials:
                    _apply_material(m, material)
                vo.ShapeAppearance = materials
                if vo.Transparency != material['transparency']:
                    vo.Transparency = material['transparency']
            for owner in self.owners:
                reflections.set_strength(owner, material['reflection'])
        return param('FaceMaterial' if faces else 'Material', 'Material', 'gallery', 'Material',
                     get, put, browse=False,
                     special='A look of your own: the values were changed by hand.',
                     tip='Click a material; Color then changes its colour, not its character')

    def _reflection_param(self):
        """How much of the studio a part reflects (SceneFX.reflections)."""
        from SceneFX import reflections
        if self.mode == 'faces' or not self.owners:
            return None

        def put(value):
            for owner in self.owners:
                reflections.set_strength(owner, value)
        return param('Reflection', 'Reflection', 'number', 'Shape',
                     lambda: 100.0 * reflections.strength_of(self.owners[0]), put, min=0,
                     max=100, step=5, unit='%', decimals=0, hardMin=0, hardMax=100,
                     tip='How much of the room around shows in the surface (shiny metals, '
                         'glass); 0 = none')

    def _material_items(self):
        return [dict(name=m['name'], label=m['label'], url=_material_url(m['name']),
                     tip=m['tip']) for m in MATERIALS]

    def _texture_rows_faces(self):
        first = self._first_face()
        if not first or not first['image']:
            return []

        def put(name):
            return lambda value: self._set_faces(**{name: float(value)})
        scale = max(first['scale'], 1.0)
        rows = [param('TextureFit', 'Stretch over the face', 'bool', 'Texture',
                      lambda: bool(self._first_face().get('fit')),
                      lambda value: self._set_faces(fit=bool(value)),
                      tip='One image over the whole face, not repeated: a label, a photo')]
        if not first.get('fit'):
            rows.append(param('TextureScale', 'Size of one tile', 'number', 'Texture',
                              lambda: self._first_face()['scale'], put('scale'), min=1,
                              max=max(200, nice(scale * 3)), step=1, unit='mm', decimals=1,
                              hardMin=0.01))
        rows.append(param('TextureRotation', 'Rotation', 'number', 'Texture',
                          lambda: self._first_face()['rotation'], put('rotation'), min=0,
                          max=360, step=5, unit='°', decimals=0))
        rows += self._advanced_rows(first)
        if first['relief']:
            rows.append(param('TextureReliefStrength', 'Relief', 'number', 'Texture',
                              lambda: self._first_face()['strength'], put('strength'), min=0,
                              max=200, step=5, unit='%', decimals=0, hardMin=0,
                              tip='0 = flat, 100 = the relief map as it is'))
        rows.append(param('projection', '"None" gives the faces back to the texture of the '
                          'body.', 'note', 'Texture', None, None))
        return rows

    def params(self):
        ps = []
        if self.mode == 'faces':
            if self.faces:
                ps += [self._material_gallery_param(),
                       self._face_material_param('DiffuseColor', 'Color', 'color', 'Material',
                                                 presets=SHAPE_COLORS)]
                first = self._first_face()
                if first and first['image']:
                    ps.append(param('materialnote', MATERIAL_TEXTURE_NOTE, 'note', 'Material',
                                    None, None))
                ps += [self._face_material_param('Transparency', 'Transparency', 'number',
                                                 min=0, max=100, step=5, unit='%', decimals=0,
                                                 hardMin=0, hardMax=100, collapsed=True),
                       self._face_material_param('Shininess', 'Shininess', 'number', **SHINE),
                       param('facesnote', MATERIAL_FACES_NOTE, 'note', 'Shape', None, None)]
            ps.append(param('Texture', 'Texture', 'gallery', 'Texture', self._current,
                            self._set_texture, browseLabel='Your image…',
                            tip='The image for the selected faces; "None" gives them back '
                                'to the texture of the body'))
            rows = self._texture_rows_faces()
            # the Advanced section comes last, under the notes
            advanced = [r for r in rows if r.get('section') == 'Advanced']
            rows = [r for r in rows if r.get('section') != 'Advanced']
            return [p for p in ps + rows + advanced if p is not None]
        ps += [self._material_gallery_param(),
              self._material_param('DiffuseColor', 'Color', 'color', 'Material',
                                   presets=SHAPE_COLORS),
              param('materialnote', MATERIAL_TEXTURE_NOTE, 'note', 'Material', None, None)
              if self._textured() else None,
              self._vparam('Transparency', 'Transparency', 'number', 'Shape', min=0, max=100,
                           step=5, unit='%', decimals=0, cast='int', hardMin=0, hardMax=100,
                           collapsed=True),
              self._material_param('Shininess', 'Shininess', 'number', **SHINE),
              self._reflection_param(),
              self._vparam('DisplayMode', 'Display mode', 'enum', 'Shape'),
              self._vparam('Lighting', 'Lighting', 'enum', 'Shape'),
              self._vparam('DrawStyle', 'Draw style', 'enum', 'Lines and points', collapsed=True),
              self._vparam('LineColor', 'Line color', 'color', 'Lines and points',
                           presets=LINE_COLORS),
              self._vparam('LineWidth', 'Line width', 'number', 'Lines and points', min=0.5,
                           max=8, step=0.5, decimals=1, hardMin=0.1),
              self._vparam('PointColor', 'Point color', 'color', 'Lines and points',
                           presets=LINE_COLORS),
              self._vparam('PointSize', 'Point size', 'number', 'Lines and points', min=1, max=12,
                           step=1, decimals=0, hardMin=0.5),
              param('Texture', 'Texture', 'gallery', 'Texture', self._current, self._set_texture,
                    browseLabel='Your image…',
                    tip='Click a material, "None" to take it away, or "Your image…"')]
        textured = self._textured()
        if textured:
            first = textured[0]

            def setter(name):
                def put(value):
                    for owner in self._textured():
                        if abs(num(owner, name) - float(value)) > 1e-9:
                            setattr(owner, name, value)
                return put
            scale = max(num(first, 'TextureScale'), 1.0)
            ps += [param('TextureScale', 'Size of one tile', 'number', 'Texture',
                         lambda: num(first, 'TextureScale'), setter('TextureScale'), min=1,
                         max=max(200, nice(scale * 3)), step=1, unit='mm', decimals=1,
                         hardMin=0.01),
                   param('TextureRotation', 'Rotation', 'number', 'Texture',
                         lambda: num(first, 'TextureRotation'), setter('TextureRotation'), min=0,
                         max=360, step=5, unit='°', decimals=0),
                   self._relief_param(textured),
                   param('projection', 'Box projection: each face takes the image from the axis '
                         'it faces most, at real size. Shown in the Flat Lines and Shaded modes.',
                         'note', 'Texture', None, None)]
            ps += self._advanced_rows(None)
        return [p for p in ps if p is not None]

    def _advanced_rows(self, first):
        """Advanced section: image quality and size limit (for all the textures), and
        where a stretched image sits on its faces."""
        from SceneFX import textures
        from Utils import prefs

        def pref(name):
            def put(value):
                if str(prefs.get(name)) != str(value):
                    prefs.set(name, str(value))
                    textures.reload_all()
            return lambda: str(prefs.get(name)), put
        get_q, put_q = pref('TextureQuality')
        get_m, put_m = pref('TextureMaxSize')
        rows = [param('TextureQuality', 'Image quality', 'enum', 'Advanced', get_q, put_q,
                      options=list(textures.QUALITY), collapsed=True,
                      tip='For all the textures. High keeps every pixel and smooths the image '
                          'from far away; Low uses less memory on the graphics card'),
                param('TextureMaxSize', 'Largest image side', 'enum', 'Advanced', get_m, put_m,
                      options=list(textures.MAX_SIZES), collapsed=True,
                      optionLabels=[m if m.isdigit() else 'Any' for m in textures.MAX_SIZES],
                      tip='For all the textures, in pixels: larger images are made smaller '
                          'on the graphics card (the file is not changed)')]
        if first and first.get('fit'):
            def put(name):
                return lambda value: self._set_faces(**{name: float(value)})

            def get(name, default):
                return lambda: float(self._first_face().get(name, default))
            # slider range: about the size of the body (typing a larger value works)
            reach = max(50.0, nice(textures.default_scale(self.faces[0][0]) * 2.0))
            rows += [param('TextureFitWidth', 'Image width', 'number', 'Advanced',
                           get('fit_w', 0.0), put('fit_w'), min=0, max=reach, step=1,
                           unit='mm', decimals=1, hardMin=0, special='Fill face',
                           tip='Width of the label; 0 = as wide as the face'),
                     param('TextureFitHeight', 'Image height', 'number', 'Advanced',
                           get('fit_h', 0.0), put('fit_h'), min=0, max=reach, step=1,
                           unit='mm', decimals=1, hardMin=0, special='Auto',
                           tip='0 = from the proportions of the image, so it is not '
                               'stretched (as high as the face when the width is 0 too)'),
                     param('TextureFitX', 'Position across', 'number', 'Advanced',
                           get('fit_x', 0.0), put('fit_x'), min=-reach / 2, max=reach / 2,
                           step=1, unit='mm', decimals=1,
                           tip='Middle of the image, from the middle of the face'),
                     param('TextureFitY', 'Position up', 'number', 'Advanced',
                           get('fit_y', 0.0), put('fit_y'), min=-reach / 2, max=reach / 2,
                           step=1, unit='mm', decimals=1,
                           tip='Middle of the image, from the middle of the face; '
                               'what goes past the edge of the face is cut')]
        return rows

    def _relief_param(self, textured):
        from SceneFX import textures
        relief = [o for o in textured if textures.relief_of(o)]
        if not relief:
            return param('relief', 'No relief. Generate one from the image (light parts stand '
                         'out), or put NAME_normal.png next to it.', 'note', 'Texture', None,
                         None, button='Generate relief', action='relief')
        first = relief[0]

        def put(value):
            for owner in self._textured():
                if textures.relief_of(owner) and abs(num(owner, 'TextureReliefStrength')
                                                     - float(value)) > 1e-9:
                    owner.TextureReliefStrength = float(value)
        return param('TextureReliefStrength', 'Relief', 'number', 'Texture',
                     lambda: num(first, 'TextureReliefStrength'), put, min=0, max=200, step=5,
                     unit='%', decimals=0, hardMin=0,
                     tip='0 = flat, 100 = the relief map as it is')

    def info(self):
        from SceneFX import textures
        textured = self._textured()
        if self.mode == 'faces':
            n = len(self.faces)
            picked = ('%d face%s' % (n, '' if n == 1 else 's')) if n else 'click faces'
        else:
            n = len(self.owners)
            picked = '%d bod%s' % (n, 'y' if n == 1 else 'ies')
        out = [dict(label='Selected', value=picked, status='none', gauge=-1)]
        if self.mode == 'faces':
            first = self._first_face()
            path = first['image'] if first else ''
        else:
            path = textures.image_of(textured[0]) if textured else ''
        if path:
            from PySide import QtGui
            image = QtGui.QImageReader(path).size()
            size = '%d × %d px' % (image.width(), image.height()) if image.isValid() else '?'
            out.append(dict(label='Texture', value=size, status='none', gauge=-1))
        else:
            out.append(dict(label='Texture', value='none', status='none', gauge=-1))
        return out

    def actions(self):
        acts = [dict(name='reset', label='Default look')]
        if self._textured():
            acts.insert(0, dict(name='fit', label='Texture size from the body'))
        return acts

    def hint(self):
        if self.mode == 'faces':
            text = ('Click faces to add them, Ctrl+click to take one away. '
                    'OK keeps the changes, Cancel puts everything back.')
        else:
            text = 'Changes show right away; OK keeps them, Cancel puts everything back.'
        linked = self._linked_files()
        if linked:
            text += ('\nChanges made on a link are saved in its source file: %s.'
                     % ', '.join(linked))
        return text

    def _linked_files(self):
        """The files of the objects shown through a link from the document being worked in."""
        try:
            import FreeCADGui
            here = FreeCADGui.ActiveDocument.Document
        except Exception:
            return []
        files = []
        for owner in self.owners:
            doc = owner.Document
            if doc.Name != here.Name:
                name = os.path.basename(doc.FileName) or doc.Label
                if name not in files:
                    files.append(name)
        return files

    def trigger(self, name):
        from SceneFX import textures
        if name == 'fit':
            for owner in self._textured():
                owner.TextureScale = textures.default_scale(owner)
        elif name == 'mode:body':
            self._set_mode('object')
        elif name == 'mode:faces':
            self._set_mode('faces')
        elif name == 'clearfaces':
            self.faces = []
            self._take_selection()
            self._show_outline()
        elif name == 'relief':
            from PySide import QtCore, QtGui
            QtGui.QGuiApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                for owner in self._textured():
                    if not textures.relief_of(owner):
                        textures.generate_relief(owner)
            finally:
                QtGui.QGuiApplication.restoreOverrideCursor()
        elif name == 'reset':
            view = App.ParamGet("User parameter:BaseApp/Preferences/View")
            packed = view.GetUnsigned('DefaultShapeColor', 0xCCCCCC00)
            color = '#%02x%02x%02x' % ((packed >> 24) & 255, (packed >> 16) & 255, (packed >> 8) & 255)
            line = view.GetUnsigned('DefaultShapeLineColor', 0x191919FF)
            line_hex = '#%02x%02x%02x' % ((line >> 24) & 255, (line >> 16) & 255, (line >> 8) & 255)
            defaults = {'MaterialDiffuseColor': color, 'Transparency': 0, 'Lighting': 'Two side',
                        'DrawStyle': 'Solid', 'LineColor': line_hex, 'PointColor': line_hex,
                        'LineWidth': view.GetInt('DefaultShapeLineWidth', 2),
                        'PointSize': view.GetInt('DefaultShapePointSize', 2), 'Texture': ''}
            self._default_material(color)
            for p in self.params():
                if p['name'] in defaults and 'set' in p:
                    p['set'](defaults[p['name']])
        return None

    def _default_material(self, color):
        """FreeCAD's own material for new shapes, and no reflection."""
        from SceneFX import reflections
        fields = _default_fields(rgb(color))
        if self.mode == 'faces':
            for vo, count, index in self._face_materials():
                materials = _per_face(vo.ShapeAppearance, count)
                for i in index:
                    _set_fields(materials[i], fields)
                vo.ShapeAppearance = materials
                _redraw_faces(vo)
            return
        for vo in self._view('ShapeAppearance'):
            materials = list(vo.ShapeAppearance)
            for m in materials:
                _set_fields(m, fields)
            vo.ShapeAppearance = materials
        for owner in self.owners:
            reflections.set_strength(owner, 0)

    def browse(self, name):
        import FreeCADGui
        from PySide import QtWidgets
        path = QtWidgets.QFileDialog.getOpenFileName(
            FreeCADGui.getMainWindow(), 'Choose the texture image', os.path.expanduser('~'),
            'Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)')[0]
        if path:
            self._set_texture(path)
        return None

    def on_close(self, accepted):
        from SceneFX import textures
        try:
            import FreeCADGui
            FreeCADGui.Selection.removeObserver(self._observer)
        except Exception:
            pass
        try:
            textures.hide_outlines(self.doc)
        except Exception:
            pass
        for v, style in self.selection_styles:
            try:
                v.SelectionStyle = style
            except Exception:
                pass
        try:
            from SceneFX import reflections     # Cancel brings the old Reflection back
            for doc in {o.Document.Name: o.Document for o in self.owners}.values():
                reflections.schedule(doc)
        except Exception:
            pass
        if self.mode == 'faces':
            self._select_in_freecad()                   # the faces are FreeCAD's again
        if accepted:
            # "None" leaves empty texture properties: tidy them away
            for owner in self.owners:
                if textures.has_texture_properties(owner) and not textures.image_of(owner):
                    textures.remove(owner)
            # images no object uses any more leave the document
            try:
                from SceneFX import texture_store
                texture_store.collect_garbage(self.doc)
            except Exception as error:
                App.Console.PrintWarning('ShowRoom: texture library not tidied: %s\n' % error)
            return
        for owner, values in self.saved:
            if not _object_alive(owner):
                continue
            for name, value in values.items():
                try:
                    if getattr(owner.ViewObject, name) != value:
                        setattr(owner.ViewObject, name, value)
                except Exception:
                    pass


class _FacePicker:
    """While the Appearance panel is open, in Faces mode: a face clicked is added to the
    panel's faces, Ctrl+click takes it away; FreeCAD's own selection is then emptied."""

    def _ours(self, doc):
        m = self.model
        return m.mode == 'faces' and not m._clearing     # any document: see _selected_faces

    def __init__(self, model):
        self.model = model
        self._pending = False

    def addSelection(self, doc, obj, sub, pos):
        if not self._ours(doc) or self._pending:
            return
        # read the selection once FreeCAD has finished it (Ctrl+click, preselection...)
        from PySide import QtCore
        self._pending = True

        def pick():
            self._pending = False
            try:
                self.model._pick()
            except Exception as error:
                App.Console.PrintLog('ShowRoom: face pick skipped: %s\n' % error)
        QtCore.QTimer.singleShot(0, pick)

    def setSelection(self, doc):
        # a whole selection given at once (from the tree, a script): take its faces
        if self._ours(doc) and self.model._read_selection():
            self.model._take_selection()
            self.model._faces_changed()


SHAPE_COLORS = ['#cccccc', '#e59a40', '#3d7cc9', '#c94a3d', '#4f9d5a', '#2b2b2b']
LINE_COLORS = ['#191919', '#ffffff', '#3d7cc9', '#c94a3d']


def _per_face(materials, count):
    """The materials of a shape, one per face (one material for all is split)."""
    materials = list(materials)
    if len(materials) < count:
        materials = [_copy_material(materials[i] if i < len(materials) else materials[0])
                     for i in range(count)]
    return materials


def _copy_material(m):
    out = App.Material()
    for name in ('AmbientColor', 'DiffuseColor', 'SpecularColor', 'EmissiveColor', 'Shininess',
                 'Transparency'):
        try:
            setattr(out, name, getattr(m, name))
        except Exception:
            pass
    return out


def _copy(value):
    try:
        return [m for m in value] if isinstance(value, (list, tuple)) and value and \
            hasattr(value[0], 'DiffuseColor') else value
    except Exception:
        return value


def _url(path):
    from PySide import QtCore
    return QtCore.QUrl.fromLocalFile(path).toString()


# ----------------------------------------------------------------------------- dispatch
def model_for(obj):
    proxy = getattr(obj, 'Proxy', None)
    kind = getattr(proxy, 'type', None)
    if getattr(proxy, 'isDisplayToolsLight', False):
        return LightModel(obj)
    if kind == 'DynamicGrid':
        return GridModel(obj)
    if kind == 'SceneConfiguration':
        return EffectsModel(obj)
    return None


# ------------------------------------------------------------------------------ settings
class _NoDocument:
    """The settings panel edits preferences, not a document: no transaction."""
    Name = '__ShowRoomSettings__'

    def openTransaction(self, *args):
        pass

    def commitTransaction(self):
        pass

    def abortTransaction(self):
        pass

    def recompute(self):
        pass


class SettingsModel(Model):
    """ShowRoom's preferences, kept in the panel until OK."""
    title = 'ShowRoom settings'
    icon = iconPath('Settings.svg')
    transaction = 'ShowRoom settings'

    def __init__(self):
        from Utils import prefs
        super().__init__(_NoDocument())
        self.prefs = prefs
        self.values = {name: prefs.get(name) for name in prefs.DEFAULTS}

    def alive(self):
        return True

    def subtitle(self):
        return 'Saved in your preferences, for every document'

    searchable = True
    filter = ''

    def hidden(self):
        text = self.filter.strip().lower()
        if not text:
            return []
        return [p['name'] for p in self.params()
                if text not in p['label'].lower() and text not in p.get('section', '').lower()]

    def _p(self, name, label, kind, section, **extra):
        extra.setdefault('default', self.prefs.default(name))

        def get():
            value = self.values[name]
            return float(value) if kind == 'number' else value

        def put(value):
            self.values[name] = type(self.prefs.default(name))(value) \
                if not isinstance(self.prefs.default(name), bool) else bool(value)
        return param(name, label, kind, section, get, put, **extra)

    def params(self):
        from SceneFX import environment_map, navigation
        from dtpanels.floating import EASINGS
        P = self._p
        unit = dict(min=0, max=1, step=0.05, hardMin=0, hardMax=1)
        return [
            P('LoadAtStartup', 'Load ShowRoom when FreeCAD starts', 'bool', 'Startup',
              tip='Lights, textures and the scene work in every file without opening the '
                  'workbench. Takes effect at the next start'),
            P('StartInShowRoom', 'Open FreeCAD in the ShowRoom workbench', 'bool', 'Startup'),
            P('AutoScene', 'Add the scene to every new document', 'bool', 'New documents'),
            P('StartRig', 'Starting lights', 'enum', 'New documents', options=self.prefs.RIGS),
            P('AutoGrid', 'Dynamic grid', 'bool', 'New documents'),
            P('DefGridStyle', 'Grid style', 'enum', 'New documents', options=['Grid', 'Compass rose'],
              tip='Also used by Create dynamic grid'),
            P('AutoGroundPlane', 'Ground plane under the grid', 'bool', 'New documents'),
            P('AutoSceneOnOpen', 'Also add it to opened files without a scene', 'bool',
              'New documents', tip='Files that have a scene always keep their own'),
            P('DefAO', 'Ambient occlusion', 'bool', 'Default scene'),
            P('DefAOQuality', 'AO quality', 'enum', 'Default scene', options=self.prefs.QUALITIES),
            P('DefAOIntensity', 'AO intensity', 'number', 'Default scene', min=0, max=2,
              step=0.05, hardMin=0, hardMax=2),
            P('DefShadows', 'Shadows', 'bool', 'Default scene'),
            P('DefShadowQuality', 'Shadow quality', 'enum', 'Default scene',
              options=self.prefs.QUALITIES),
            P('DefShadowDarkness', 'Shadow darkness', 'number', 'Default scene', **unit),
            P('DefShadowSoftness', 'Shadow softness', 'number', 'Default scene', **unit),
            P('DefCatcher', 'Shadow catcher', 'bool', 'Default scene'),
            P('DefWhileNavigating', 'While navigating', 'enum', 'Default scene',
              options=list(navigation.MODES)),
            P('InViewPanel', 'Floating light panel', 'bool', '3D view'),
            P('ShowGizmos', 'Show light gizmos on new lights', 'bool', '3D view'),
            P('GizmoSize', 'Gizmo size', 'enum', '3D view', options=list(self.prefs.GIZMO_SIZES),
              tip='Applies to the documents opened from now on'),
            P('SnapTarget', 'Snap the spot target to surfaces', 'bool', '3D view'),
            P('FontScale', 'Text size', 'number', 'Panels', min=0.8, max=1.4, step=0.05,
              decimals=2, hardMin=0.5, hardMax=2, tip='Applies to the panels opened next'),
            P('UseQml', 'QML panels', 'bool', 'Panels',
              tip='Off: classic widget panels, for FreeCAD builds without Qt Quick'),
            P('FloatingPanel', 'Floating properties panel (Data, View, Task)', 'bool',
              'Properties panel', tip="Moves FreeCAD's property editor and task view into a "
              'panel over the 3D view'),
            P('PanelVisibility', 'Visibility', 'enum', 'Properties panel',
              options=['Fixed', 'Rolled up', 'Autohide'],
              tip='Autohide: slides away, comes back when the mouse touches the screen edge '
                  'on its side, when something is selected (if "Open it when something is '
                  'selected" is on) or when a task opens'),
            P('FeatureTimeline', 'Feature timeline of the Part Design Body', 'bool', 'Panels',
              tip='Along the bottom of the 3D view; same as the Feature timeline button'),
            P('TimelineIcons', 'Feature timeline icons', 'enum', 'Panels',
              options=['Small', 'Medium', 'Large']),
            P('TimelinePinned', 'Feature timeline always visible', 'bool', 'Panels',
              tip='Off: it hides when the mouse leaves it and leaves a small tab with the '
                  "Body's name that brings it back; same as the pin on the bar"),
            P('SectionStyle', 'Section style', 'enum', 'Panels', options=['Flat', 'Inset', 'Outset', 'Outline'],
              tip='How the sections of the ShowRoom panels look; panels opened afterwards use it'),
            P('QmlProperties', "ShowRoom's own Data / View editor (switches, sliders)", 'bool',
              'Properties panel', tip="Off: FreeCAD's property editor"),
            P('TableRows', 'Table layout: type icons, lines between rows, clearer states', 'bool',
              'Properties panel', tip='For the Data / View editor; it applies when the panel opens'),
            P('KeepOpenOnTask', 'Keep it open while a task is open', 'bool', 'Properties panel'),
            P('ShowOnSelection', 'Open it when something is selected', 'bool', 'Properties panel',
              tip='Rolled up and Autohide. Off: only the mouse opens it (over the panel, or at '
                  'the screen edge); same as the button between the visibility button and the pin'),
            P('PanelEasing', 'Animation', 'enum', 'Properties panel',
              options=list(EASINGS),
              tip='Out curves start fast and slow down at the end: the most natural'),
            P('PanelAnimMs', 'Animation time', 'number', 'Properties panel', min=0, max=1500,
              step=50, unit='ms', decimals=0, cast='int', hardMin=0, hardMax=2000),
            P('PanelBlur', 'Blurred background', 'bool', 'Properties panel'),
            P('AutoTask', 'Autotask: show the Task tab when a task opens', 'bool',
              'Properties panel', tip='Pad, Pocket, sketch editing...'),
            P('SpaceMouseOrbitSelection', 'Rotate around the selection', 'bool', 'SpaceMouse',
              tip='Same as the Rotate around selection button. Sets the navigation rotation '
                  'mode to "Window center" while on'),
            P('SpaceMouseCenterSelection', 'Bring the selection to the middle of the view',
              'bool', 'SpaceMouse', tip='When something is selected, with rotate around the '
              'selection on'),
            P('SpaceMouseLockPan', 'Keep it in the middle: rotate and zoom only', 'bool',
              'SpaceMouse', tip='With rotate around the selection on, the sideways and up/down '
                                'axes are switched off while something is selected'),
            P('SpaceMouseSketchNoRotation', 'No rotation while editing a sketch', 'bool',
              'SpaceMouse', tip='Panning and zooming keep working; the rotation lock comes '
                                'back as it was when the sketch is closed'),
            P('DefTileSize', 'Texture tile size (0 = from the object)', 'number', 'Textures',
              min=0, max=200, step=1, unit='mm', decimals=0, hardMin=0),
            P('UserTextureDir', 'Your texture folder', 'text', 'Textures', button='Choose…',
              action='browse:UserTextureDir',
              tip='Its images (jpg, png, webp...) appear in the texture gallery after the bundled ones'),
            P('ReflectionEnvironment', 'Reflected room', 'enum', 'Reflections',
              options=list(environment_map.ENVIRONMENTS),
              tip='What metals, glass and glossy parts reflect. Your image: the panorama below'),
            P('ReflectionImage', 'Your image', 'text', 'Reflections', button='Choose…',
              action='browse:ReflectionImage',
              tip='An HDRI (.hdr) or a panoramic photo (.jpg, .png) twice as wide as it is '
                  'high; choosing one sets the reflected room to Your image'),
            P('WarnDisplayTools', 'Warn when Display Tools is installed', 'bool', 'Maintenance'),
        ]

    def info(self):
        return []

    def actions(self):
        acts = [dict(name='factory', label='Factory defaults'),
                dict(name='export', label='Export settings…'),
                dict(name='reset', label='Reset all')]
        if App.ActiveDocument is not None:
            acts.insert(0, dict(name='current', label='Use the current scene'))
        return acts

    def hint(self):
        return 'OK saves the settings; Cancel leaves them as they were.'

    def browse(self, name):
        if name == 'UserTextureDir':
            import FreeCADGui
            from PySide import QtWidgets
            folder = QtWidgets.QFileDialog.getExistingDirectory(
                FreeCADGui.getMainWindow(), 'Your texture folder', self.values.get(name) or os.path.expanduser('~'))
            if folder:
                self.values[name] = folder
        elif name == 'ReflectionImage':
            import FreeCADGui
            from PySide import QtWidgets
            from SceneFX import environment_map
            current = self.values.get(name) or ''
            path = QtWidgets.QFileDialog.getOpenFileName(
                FreeCADGui.getMainWindow(), 'Your reflected image',
                os.path.dirname(current) or os.path.expanduser('~'),
                environment_map.IMAGE_FILTER)[0]
            if path:
                self.values[name] = path
                self.values['ReflectionEnvironment'] = 'Your image'
        return None

    def trigger(self, name):
        prefs = self.prefs
        if name == 'current':
            import create_scene_config
            cfg = create_scene_config.getSceneFolder(App.ActiveDocument)
            if cfg is not None:
                for prop, key in (('Shadows', 'DefShadows'), ('ShadowQuality', 'DefShadowQuality'),
                                  ('ShadowDarkness', 'DefShadowDarkness'),
                                  ('ShadowSoftness', 'DefShadowSoftness'),
                                  ('ShadowCatcher', 'DefCatcher'), ('AmbientOcclusion', 'DefAO'),
                                  ('AOQuality', 'DefAOQuality'), ('AOIntensity', 'DefAOIntensity'),
                                  ('WhileNavigating', 'DefWhileNavigating')):
                    if prop in cfg.PropertiesList:
                        value = getattr(cfg, prop)
                        self.values[key] = type(prefs.default(key))(
                            str(value) if isinstance(prefs.default(key), str) else value)
        elif name == 'factory':
            for key in prefs.SCENE_KEYS:
                self.values[key] = prefs.default(key)
        elif name == 'reset':
            self.values = {key: prefs.default(key) for key in prefs.DEFAULTS}
        elif name == 'export':
            import FreeCADGui
            from PySide import QtWidgets
            path = QtWidgets.QFileDialog.getSaveFileName(
                FreeCADGui.getMainWindow(), 'Export ShowRoom settings', 'ShowRoom.FCParam',
                'FreeCAD parameters (*.FCParam)')[0]
            if path:
                self._save()
                prefs.group().Export(path)
        return None

    def _save(self):
        for key, value in self.values.items():
            self.prefs.set(key, value)

    def on_close(self, accepted):
        if not accepted:
            return
        self._save()
        self.prefs.apply_start_workbench(self.values['StartInShowRoom'])
        try:
            from dtpanels import floating
            floating.apply_prefs()
        except Exception as error:
            App.Console.PrintWarning("ShowRoom: floating panel: %s\n" % error)
        try:
            from dtpanels import timeline
            timeline.apply_prefs()
        except Exception as error:
            App.Console.PrintWarning("ShowRoom: feature timeline: %s\n" % error)
        try:
            from SceneFX import reflections
            reflections.apply_prefs()
        except Exception as error:
            App.Console.PrintWarning("ShowRoom: reflections: %s\n" % error)
        try:
            from SpaceNav import orbit_selection, sketch_lock, spacenav_commands
            orbit_selection.apply_prefs()
            sketch_lock.apply_prefs()
            spacenav_commands.sync_button('ShowRoom_SpaceNavOrbitSelection',
                                          orbit_selection.isOn())
        except Exception as error:
            App.Console.PrintWarning("ShowRoom: SpaceMouse: %s\n" % error)
        if self.values['LoadAtStartup'] or self.values['AutoScene'] or self.values['AutoSceneOnOpen']:
            from SceneFX import autoscene
            autoscene.install()


def open_settings():
    import FreeCADGui
    from dtpanels import bridge
    try:
        from dtpanels import prefs_window
        if prefs_window.show():
            return None
    except Exception as error:
        App.Console.PrintWarning("ShowRoom: %s\n" % error)
    if FreeCADGui.Control.activeDialog():
        App.Console.PrintWarning("ShowRoom: close the open task panel first.\n")
        return None
    return bridge.open_panel(SettingsModel(), created=True)
