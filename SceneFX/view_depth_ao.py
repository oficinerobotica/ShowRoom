# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Ambient occlusion from the depth the view has already drawn (experimental).

The usual ambient occlusion (``ambient_occlusion.py``) draws the model a
second time, from a copy of FreeCAD's nodes, into a scene texture.  This one
draws nothing again: at the end of the frame it copies the view's own depth
buffer into a texture, rebuilds the eye depth and the face normals from it,
and runs the same occlusion, blur and composite shaders with raw OpenGL
through PySide6.QtOpenGL, which comes with FreeCAD (unlike PyOpenGL).

What that brings: no second drawing of the model (the largest cost on heavy
models), no copy of FreeCAD's nodes (the source of several crashes), and an
occlusion that follows whatever the view shows: clipping planes, the section
of the Sketcher, display modes.  What it costs: normals rebuilt from the
depth instead of exact ones, and GL state changed behind Coin's back, which
is all saved before and put back after (``glPushAttrib``, program,
framebuffers).

Where PySide6.QtOpenGL is missing (some Linux distribution packages), where
the context is older than OpenGL 2.0 or anything fails, ``usable`` turns
false, one line goes to the Report view and ``view_rig`` builds the usual
effect instead.

The effect is an SoAnnotation, like the usual one, with the same node names
(``ambient_occlusion.ROOT_NAME``, ``SWITCH_NAME``, ``LEVEL_SWITCH_NAME``), so
``navigation`` pauses and reduces it the same way.  Inside, an SoCallback
does the work for every frame drawn.
"""
from __future__ import annotations

from typing import Any

from SceneFX import ambient_occlusion as ao

# OpenGL enums used below (PySide6 does not export them)
GL_TEXTURE_2D = 0x0DE1
GL_TEXTURE0 = 0x84C0
GL_NEAREST = 0x2600
GL_CLAMP_TO_EDGE = 0x812F
GL_TEXTURE_MIN_FILTER = 0x2801
GL_TEXTURE_MAG_FILTER = 0x2800
GL_TEXTURE_WRAP_S = 0x2802
GL_TEXTURE_WRAP_T = 0x2803
GL_RGBA32F = 0x8814
GL_FRAMEBUFFER = 0x8D40
GL_READ_FRAMEBUFFER = 0x8CA8
GL_DRAW_FRAMEBUFFER = 0x8CA9
GL_DRAW_FRAMEBUFFER_BINDING = 0x8CA6
GL_READ_FRAMEBUFFER_BINDING = 0x8CAA
GL_CURRENT_PROGRAM = 0x8B8D
GL_SAMPLES = 0x80A9
GL_DEPTH_BUFFER_BIT = 0x0100
GL_ALL_ATTRIB_BITS = 0x000FFFFF
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_CULL_FACE = 0x0B44
GL_SCISSOR_TEST = 0x0C11
GL_ALPHA_TEST = 0x0BC0
GL_STENCIL_TEST = 0x0B90
GL_CLIP_PLANE0 = 0x3000
MAX_CLIP_PLANES = 6
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_QUADS = 0x0007
GL_NO_ERROR = 0

SIGNATURE_PREFIX = 'viewdepth'

#: GL errors left over by others are cleared before the effect runs; a few
#: reads are enough (each read clears one flag)
MAX_STALE_ERRORS = 8

# The view's depth (0..1) to what the occlusion pass reads: eye depth and the
# normal of the surface, as the depth pass of the usual effect writes them.
# The normal is rebuilt from the neighbours, on each axis from the side whose
# depth is closest (the other side may be another surface, or background).
GEOMETRY_FRAGMENT = ao.FRAGMENT_HEADER + """
uniform sampler2D dt_windowDepth;   // the view's depth buffer
uniform vec2 dt_texel;
varying vec2 dt_uv;

float eyeZ(float d) {
    float z = d * 2.0 - 1.0;
    return (gl_ProjectionMatrix[3][2] - z * gl_ProjectionMatrix[3][3])
         / (z * gl_ProjectionMatrix[2][3] - gl_ProjectionMatrix[2][2]);
}

vec3 eyeAt(vec2 uv) {
    float ze = eyeZ(texel(dt_windowDepth, uv).r);
    float wc = gl_ProjectionMatrix[2][3] * ze + gl_ProjectionMatrix[3][3];
    vec2 ndc = uv * 2.0 - 1.0;
    float xe = (ndc.x * wc - gl_ProjectionMatrix[2][0] * ze
                - gl_ProjectionMatrix[3][0]) / gl_ProjectionMatrix[0][0];
    float ye = (ndc.y * wc - gl_ProjectionMatrix[2][1] * ze
                - gl_ProjectionMatrix[3][1]) / gl_ProjectionMatrix[1][1];
    return vec3(xe, ye, ze);
}

void main() {
    if (texel(dt_windowDepth, dt_uv).r >= 1.0) {
        gl_FragColor = vec4(0.0);           // background: normal of length 0
        return;
    }
    vec2 dx = vec2(dt_texel.x, 0.0);
    vec2 dy = vec2(0.0, dt_texel.y);
    vec3 C = eyeAt(dt_uv);
    vec3 L = eyeAt(dt_uv - dx);
    vec3 R = eyeAt(dt_uv + dx);
    vec3 D = eyeAt(dt_uv - dy);
    vec3 U = eyeAt(dt_uv + dy);
    vec3 ex = abs(R.z - C.z) < abs(C.z - L.z) ? R - C : C - L;
    vec3 ey = abs(U.z - C.z) < abs(C.z - D.z) ? U - C : C - D;
    vec3 n = cross(ex, ey);
    float len = length(n);
    gl_FragColor = vec4(-C.z, len > 0.0 ? n / len : vec3(0.0, 0.0, 1.0));
}
"""

_broken = False                     # set once anything failed: never again
_contexts: dict[int, _Context] = {}
#: root address -> (root, values)
_effects: dict[int, tuple[Any, _Values]] = {}


def _qt_opengl() -> Any:
    """PySide6.QtOpenGL, or None."""
    try:
        from PySide6 import QtOpenGL
    except ImportError:
        return None
    return QtOpenGL


def usable() -> bool:
    """True where this effect can run.

    PySide6.QtOpenGL is there and nothing failed so far.
    """
    return not _broken and _qt_opengl() is not None


def signature(quality: str, reduced: bool = False) -> str:
    """Everything the node tree depends on.

    The size of the view is not in it: the textures follow it frame by frame.
    """
    return '%s|%s%s' % (SIGNATURE_PREFIX, quality,
                        '|reduced' if reduced else '')


def is_view_depth(current: str | None) -> bool:
    """True if ``current`` (a signature) belongs to this effect."""
    return bool(current) and str(current).startswith(SIGNATURE_PREFIX)


class _Values:
    """Radius and intensity, shared by the levels of one effect."""

    def __init__(self, radius: float, intensity: float) -> None:
        self.radius = float(radius)
        self.intensity = float(intensity)


def update(root: Any, radius: float, intensity: float) -> None:
    """Give an existing effect a new radius and intensity."""
    from Utils import view_utils
    entry = _effects.get(view_utils.node_address(root))
    if entry is None:
        return
    values = entry[1]
    if (abs(values.radius - radius) <= 1e-5 * max(1.0, abs(radius))
            and abs(values.intensity - intensity) <= 1e-5):
        return
    values.radius = float(radius)
    values.intensity = float(intensity)
    root.touch()                    # draw again with the new values


def build(radius: float, intensity: float, quality: str,
          reduced: bool = False) -> Any:
    """Node tree of the effect, to be added right after the scene."""
    from pivy import coin

    from Utils import view_utils
    _forget_removed_effects()
    values = _Values(radius, intensity)
    slices, steps, scale = ao.QUALITY.get(quality, ao.QUALITY['Medium'])
    body = _callback(values, slices, steps, scale)
    if reduced:
        level = coin.SoSwitch()
        level.setName(ao.LEVEL_SWITCH_NAME)
        level.whichChild = 0
        level.addChild(body)
        level.addChild(_callback(values, *ao.INTERACTIVE))
        body = level

    root = coin.SoAnnotation()      # end of the frame: the depth is complete
    root.setName(ao.ROOT_NAME)
    root.renderCulling = coin.SoSeparator.OFF
    root.pickCulling = coin.SoSeparator.OFF
    info = coin.SoInfo()
    info.setName(ao.ROOT_NAME + 'Info')
    info.string = signature(quality, reduced)
    root.addChild(info)
    switch = coin.SoSwitch()        # switched off while navigating
    switch.setName(ao.SWITCH_NAME)
    switch.whichChild = coin.SO_SWITCH_ALL
    switch.addChild(body)
    root.addChild(switch)
    _effects[view_utils.node_address(root)] = (root, values)
    return root


def _forget_removed_effects() -> None:
    """Drop the effects no view holds any more.

    Only this module refers to them then: a reference count of one.
    """
    for address, (root, _values) in list(_effects.items()):
        if root.getRefCount() <= 1:
            del _effects[address]


def _callback(values: _Values, slices: int, steps: int, scale: float) -> Any:
    from pivy import coin
    node = coin.SoCallback()
    node.setCallback(_Frame(values, slices, steps, scale), None)
    return node


class _Frame:
    """The SoCallback's function: the whole effect, for every frame drawn."""

    def __init__(self, values: _Values, slices: int, steps: int,
                 scale: float) -> None:
        self.values = values
        self.slices = slices
        self.steps = steps
        self.scale = scale

    def __call__(self, _userdata: Any, action: Any) -> None:
        from pivy import coin
        if _broken or not action.isOfType(
                coin.SoGLRenderAction.getClassTypeId()):
            return
        try:
            context = _context()
            if context is None:
                return              # not a Qt context (some image exports)
            region = coin.SoViewportRegionElement.get(action.getState())
            origin = region.getViewportOriginPixels()
            size = region.getViewportSizePixels()
            context.draw(self, int(origin[0]), int(origin[1]),
                         int(size[0]), int(size[1]))
        except Exception as error:  # noqa: BLE001 - never break the redraw
            _give_up(error)


def _give_up(error: BaseException) -> None:
    """Stop for good, say so once, and let view_rig build the usual effect."""
    global _broken
    if _broken:
        return
    _broken = True
    import FreeCAD
    FreeCAD.Console.PrintWarning(
        'ShowRoom: ambient occlusion from the view depth is off (%s); '
        'using the usual ambient occlusion.\n' % error)
    from SceneFX import view_rig
    view_rig.schedule_sync()


def _context() -> _Context | None:
    """The GL objects of the current context, made on first use."""
    qt_opengl = _qt_opengl()
    import shiboken6
    from PySide6 import QtGui
    ctx = QtGui.QOpenGLContext.currentContext()
    if ctx is None or qt_opengl is None:
        return None
    key = int(shiboken6.getCppPointer(ctx)[0])
    context = _contexts.get(key)
    if context is None:
        context = _contexts[key] = _Context(ctx, qt_opengl)
        ctx.aboutToBeDestroyed.connect(lambda: _forget_context(ctx, key))
    return context


def _forget_context(ctx: Any, key: int) -> None:
    """Free what Qt does not free by itself (the depth texture).

    Called as the context goes.  Qt allows making it current here; it no
    longer has a surface, so a temporary off-screen one is used.
    """
    context = _contexts.pop(key, None)
    if context is None:
        return
    try:
        from PySide6 import QtGui
        previous = QtGui.QOpenGLContext.currentContext()
        surface = ctx.surface()
        if surface is None:
            surface = QtGui.QOffscreenSurface()
            surface.setFormat(ctx.format())
            surface.create()
        if ctx.makeCurrent(surface):
            context.release()
            ctx.doneCurrent()
        if previous is not None and previous is not ctx \
                and previous.surface() is not None:
            previous.makeCurrent(previous.surface())
    except Exception as error:  # noqa: BLE001 - called by Qt
        import FreeCAD
        FreeCAD.Console.PrintLog('ShowRoom: view depth AO cleanup: %s\n'
                                 % error)


class _Context:
    """Shaders, textures and framebuffers of one OpenGL context."""

    def __init__(self, ctx: Any, qt_opengl: Any) -> None:
        profile = qt_opengl.QOpenGLVersionProfile()
        profile.setVersion(2, 0)
        self.gl = qt_opengl.QOpenGLVersionFunctionsFactory.get(profile, ctx)
        if self.gl is None:
            raise RuntimeError('no OpenGL 2.0 functions in this context')
        self.ex = ctx.extraFunctions()
        self.qt = qt_opengl
        self.programs: dict[tuple[int, int], Any] = {}
        self.size: tuple[int, int, int, int] | None = None
        self.depth: Any = None
        self.resolve: Any = None
        self.targets: dict[str, Any] = {}

    # ------------------------------------------------------------ resources
    def release(self) -> None:
        """Free the GL objects (with this context current)."""
        if self.depth is not None:
            self.depth.destroy()
        self.depth = None
        self.targets = {}
        self.resolve = None
        self.programs = {}
        self.size = None

    def program(self, key: tuple[int, int]) -> Any:
        """The four programs for ``key`` = (slices, steps), linked once."""
        programs = self.programs.get(key)
        if programs is None:
            slices, steps = key
            occlusion = ao.OCCLUSION_FRAGMENT % {
                'slices': slices, 'steps': steps,
                'max_radius': repr(ao.MAX_SCREEN_RADIUS),
                'power': repr(ao.POWER)}
            programs = self.programs[key] = {
                'geometry': self._link(GEOMETRY_FRAGMENT),
                'occlusion': self._link(occlusion),
                'blur': self._link(ao.BLUR_FRAGMENT),
                'composite': self._link(ao.COMPOSITE_FRAGMENT)}
        return programs

    def _link(self, fragment: str) -> Any:
        shader = self.qt.QOpenGLShader
        program = self.qt.QOpenGLShaderProgram()
        if not (program.addShaderFromSourceCode(shader.ShaderTypeBit.Vertex,
                                                ao.QUAD_VERTEX)
                and program.addShaderFromSourceCode(
                    shader.ShaderTypeBit.Fragment, fragment)
                and program.link()):
            raise RuntimeError('shader: %s' % program.log().strip())
        return program

    def ensure(self, width: int, height: int, ao_width: int,
               ao_height: int, samples: int) -> None:
        """Textures and framebuffers of the right size."""
        size = (width, height, ao_width, ao_height)
        if size != self.size:
            self.size = size
            texture = self.qt.QOpenGLTexture
            self.depth = texture(texture.Target.Target2D)
            self.depth.setFormat(texture.TextureFormat.D24)
            self.depth.setSize(width, height)
            self.depth.setMinMagFilters(texture.Filter.Nearest,
                                        texture.Filter.Nearest)
            self.depth.setWrapMode(texture.WrapMode.ClampToEdge)
            self.depth.setComparisonMode(texture.ComparisonMode.CompareNone)
            self.depth.allocateStorage()
            self.targets = {
                'geometry': self._target(width, height),
                'occlusion': self._target(ao_width, ao_height),
                'across': self._target(ao_width, ao_height),
                'down': self._target(ao_width, ao_height)}
            self.resolve = None
        if samples > 0 and self.resolve is None:
            fbo = self.qt.QOpenGLFramebufferObject
            self.resolve = fbo(
                width, height,
                fbo.Attachment.CombinedDepthStencil)

    def _target(self, width: int, height: int) -> Any:
        fbo = self.qt.QOpenGLFramebufferObject
        form = self.qt.QOpenGLFramebufferObjectFormat()
        form.setAttachment(fbo.Attachment.NoAttachment)
        form.setInternalTextureFormat(GL_RGBA32F)
        target = fbo(width, height, form)
        if not target.isValid():
            raise RuntimeError('no float framebuffer %dx%d' % (width, height))
        self.gl.glBindTexture(GL_TEXTURE_2D, target.texture())
        for name, value in ((GL_TEXTURE_MIN_FILTER, GL_NEAREST),
                            (GL_TEXTURE_MAG_FILTER, GL_NEAREST),
                            (GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE),
                            (GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)):
            self.gl.glTexParameteri(GL_TEXTURE_2D, name, value)
        return target

    # ---------------------------------------------------------------- frame
    def draw(self, frame: _Frame, x: int, y: int, width: int,
             height: int) -> None:
        """Run the effect over the view's picture, leaving GL as it was."""
        if width < 8 or height < 8:
            return
        gl, ex = self.gl, self.ex
        for _ in range(MAX_STALE_ERRORS):
            if gl.glGetError() == GL_NO_ERROR:
                break
        view_draw = int(gl.glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING))
        view_read = int(gl.glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING))
        program = int(gl.glGetIntegerv(GL_CURRENT_PROGRAM))
        samples = int(gl.glGetIntegerv(GL_SAMPLES))
        ao_width = max(int(width * frame.scale), 8)
        ao_height = max(int(height * frame.scale), 8)
        gl.glPushAttrib(GL_ALL_ATTRIB_BITS)
        try:
            self.ensure(width, height, ao_width, ao_height, samples)
            programs = self.program((frame.slices, frame.steps))
            self._copy_depth(view_draw, samples, x, y, width, height)
            self._passes(frame, programs, width, height, ao_width, ao_height)
            ex.glBindFramebuffer(GL_FRAMEBUFFER, view_draw)
            gl.glViewport(x, y, width, height)
            gl.glEnable(GL_BLEND)
            gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            gl.glColorMask(True, True, True, False)  # keep the view's alpha
            self._quad(programs['composite'],
                       [self.targets['down'].texture(),
                        self.targets['geometry'].texture()],
                       {'dt_aoTex': 0, 'dt_depthTex': 1},
                       {'dt_radius': frame.values.radius},
                       {'dt_aoTexel': (1.0 / ao_width, 1.0 / ao_height),
                        'dt_depthTexel': (1.0 / width, 1.0 / height)})
            error = gl.glGetError()
        finally:
            ex.glUseProgram(program)
            ex.glBindFramebuffer(GL_DRAW_FRAMEBUFFER, view_draw)
            ex.glBindFramebuffer(GL_READ_FRAMEBUFFER, view_read)
            gl.glPopAttrib()
        if error != GL_NO_ERROR:
            raise RuntimeError('OpenGL error 0x%x' % error)

    def _copy_depth(self, view: int, samples: int, x: int, y: int,
                    width: int, height: int) -> None:
        """Copy the view's depth into ``self.depth``.

        A multisampled view is resolved first: a copy cannot read it.
        """
        gl, ex = self.gl, self.ex
        ex.glBindFramebuffer(GL_READ_FRAMEBUFFER, view)
        if samples > 0:
            ex.glBindFramebuffer(GL_DRAW_FRAMEBUFFER, self.resolve.handle())
            ex.glBlitFramebuffer(x, y, x + width, y + height,
                                 0, 0, width, height,
                                 GL_DEPTH_BUFFER_BIT, GL_NEAREST)
            ex.glBindFramebuffer(GL_READ_FRAMEBUFFER, self.resolve.handle())
            x = y = 0
        gl.glActiveTexture(GL_TEXTURE0)
        gl.glBindTexture(GL_TEXTURE_2D, self.depth.textureId())
        gl.glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, x, y, width, height)

    def _passes(self, frame: _Frame, programs: dict[str, Any], width: int,
                height: int, ao_width: int, ao_height: int) -> None:
        """Geometry, occlusion, and the blur across then down."""
        gl = self.gl
        for state in (GL_DEPTH_TEST, GL_BLEND, GL_CULL_FACE, GL_SCISSOR_TEST,
                      GL_ALPHA_TEST, GL_STENCIL_TEST):
            gl.glDisable(state)
        for plane in range(MAX_CLIP_PLANES):     # FreeCAD's clipping planes
            gl.glDisable(GL_CLIP_PLANE0 + plane)
        gl.glDepthMask(False)
        gl.glColorMask(True, True, True, True)
        radius = frame.values.radius
        texel = (1.0 / width, 1.0 / height)
        ao_texel = (1.0 / ao_width, 1.0 / ao_height)
        targets = self.targets
        self._into(targets['geometry'], width, height)
        self._quad(programs['geometry'], [self.depth.textureId()],
                   {'dt_windowDepth': 0}, {}, {'dt_texel': texel})
        self._into(targets['occlusion'], ao_width, ao_height)
        self._quad(programs['occlusion'], [targets['geometry'].texture()],
                   {'dt_depthTex': 0},
                   {'dt_radius': radius,
                    'dt_intensity': frame.values.intensity},
                   {'dt_texel': texel})
        for source, target, step in (
                ('occlusion', 'across', (ao_texel[0], 0.0)),
                ('across', 'down', (0.0, ao_texel[1]))):
            self._into(targets[target], ao_width, ao_height)
            self._quad(programs['blur'], [targets[source].texture()],
                       {'dt_aoTex': 0}, {'dt_radius': radius},
                       {'dt_step': step, 'dt_aoTexel': ao_texel})

    def _into(self, target: Any, width: int, height: int) -> None:
        # raw binding: QOpenGLFramebufferObject.bind() would also change
        # what Qt believes is the current framebuffer of the view
        self.ex.glBindFramebuffer(GL_FRAMEBUFFER, target.handle())
        self.gl.glViewport(0, 0, width, height)

    def _quad(self, program: Any, textures: list[int],
              samplers: dict[str, int], floats: dict[str, float],
              vectors: dict[str, tuple[float, float]]) -> None:
        """Draw the whole target with ``program``."""
        from PySide6 import QtGui
        gl = self.gl
        for unit, texture in enumerate(textures):
            gl.glActiveTexture(GL_TEXTURE0 + unit)
            gl.glBindTexture(GL_TEXTURE_2D, texture)
        program.bind()
        for name, unit in samplers.items():
            program.setUniformValue1i(name, unit)
        for name, value in floats.items():
            program.setUniformValue1f(name, float(value))
        for name, (vx, vy) in vectors.items():
            program.setUniformValue(name, QtGui.QVector2D(vx, vy))
        gl.glBegin(GL_QUADS)
        for vx, vy in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)):
            gl.glVertex2f(vx, vy)
        gl.glEnd()
