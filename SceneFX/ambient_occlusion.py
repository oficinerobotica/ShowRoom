# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2025-2026 OficineRobotica
"""Screen space ambient occlusion for the 3D view, built from stock Coin nodes.

Five passes, all driven by Coin (no direct OpenGL calls):

1. *depth*  -- the scene is rendered into a floating point texture with a
   shader that writes the eye space depth and the facet normal of every
   pixel;
2. *occlusion* -- a full screen quad computes the occlusion from that depth
   texture ("Scalable Ambient Obscurance" sampling, McGuire et al. 2012),
   and keeps the surface normal and depth next to it;
3. and 4. *blur* -- across, then down: a 9 tap blur that only mixes pixels
   of the same surface (same plane, same orientation), so the noise of the
   few samples goes away without the occlusion bleeding over edges;
5. *composite* -- a full screen quad at the end of the normal scene scales
   the occlusion up to the size of the view (depth aware) and darkens the
   picture with it.

The quads are emitted directly in clip space, and the fragment shaders read
the projection of the view's own camera from ``gl_ProjectionMatrix``, so the
same code serves orthographic and perspective views.

The scene is drawn one more time per frame: on heavy models this costs frame
rate, which is why the effect is opt-in per document.

Crash to avoid
--------------
A scene texture renders its scene with the *view's own* render action.  Some
nodes do not draw during the normal pass but queue a path to be drawn at the
end of the frame (FreeCAD's "selection on top", annotations, transparent
objects).  Queued from inside the depth pass, such a path starts at our node
instead of at the root of the view; Coin later replays all queued paths from
the root of the first one and walks off the end of a child list -> segfault
(seen on FreeCAD 27.1 when selecting a group with ambient occlusion on).
Three things keep it from happening:

* the depth pass only contains the view providers' roots (``scene``, kept up
  to date by view_rig), never FreeCAD's "on top" group or editing root;
* transparency is forced off in the depth pass, so nothing transparent is queued;
* the whole effect sits in an SoAnnotation: it is itself drawn in the
  end-of-frame phase, where nodes draw directly instead of queueing.
"""
from pivy import coin

from Utils import view_utils

ROOT_NAME = 'DisplayToolsAO'
SWITCH_NAME = ROOT_NAME + 'Switch'
PARAMS_NAME = ROOT_NAME + 'Params'

# quality -> (samples, occlusion texture scale, spiral turns)
QUALITY = {'Low': (8, 0.5, 5), 'Medium': (14, 0.5, 7), 'High': (22, 1.0, 11)}

MAX_TEXTURE = 8192   # SoSceneTexture2 sizes are 16 bit

DEPTH_VERTEX = """#version 120
varying vec3 dt_eye;
void main() {
    vec4 eye = gl_ModelViewMatrix * gl_Vertex;
    dt_eye = eye.xyz;
    gl_ClipVertex = eye;            // keep FreeCAD's clipping planes working
    gl_Position = ftransform();
}
"""

# The normal of the facet itself, from how the position changes from one pixel
# to the next: exact on every face, and the only one that agrees with the
# depth samples (the smooth vertex normals of a curved face do not).  The
# texture keeps the eye depth and that normal; the background stays at the
# cleared (0, 0, 0, 0), told apart by its normal of length 0 since any depth,
# zero and negative included, can be a real one.  Points and lines have no
# facet (the change across them is zero): they are left out.
DEPTH_FRAGMENT = """#version 120
varying vec3 dt_eye;
void main() {
    vec3 n = cross(dFdx(dt_eye), dFdy(dt_eye));
    float len = length(n);
    if (!(len > 0.0)) discard;
    gl_FragColor = vec4(-dt_eye.z, n / len);
}
"""

# Start of the fragment shaders that read our textures.  Coin filters a scene
# texture linearly and switches anisotropic filtering on where the driver has
# it: when neighbouring pixels read far apart, as the rotated samples of the
# occlusion do, the driver then mixes several texels around each sample.  At an
# edge that mixes two surfaces, or a surface and the background, into a depth
# that is on neither (seen as dotted lines of occlusion along the edges of the
# model).  ``texel`` reads level 0 at a given place, which leaves no room for
# anisotropy; the callers ask for texel centres, so nothing is mixed.
FRAGMENT_HEADER = """#version 120
#extension GL_ARB_shader_texture_lod : enable
vec4 texel(sampler2D tex, vec2 uv) {
#ifdef GL_ARB_shader_texture_lod
    return texture2DLod(tex, uv, 0.0);
#else
    return texture2D(tex, uv);
#endif
}
"""

QUAD_VERTEX = """#version 120
varying vec2 dt_uv;
void main() {
    dt_uv = gl_Vertex.xy * 0.5 + 0.5;
    gl_Position = vec4(gl_Vertex.xy, 0.0, 1.0);
}
"""

OCCLUSION_FRAGMENT = FRAGMENT_HEADER + """
#define DT_SAMPLES %(samples)d
#define DT_TURNS %(turns)d.0
uniform sampler2D dt_depthTex;   // eye depth, facet normal (length 0 = background)
uniform vec2 dt_texel;        // size of a depth texel in uv
uniform float dt_radius;      // world units
uniform float dt_intensity;
varying vec2 dt_uv;

// eye space position of the surface seen at uv; valid = 0 on the background
vec3 positionAt(vec2 uv, out float valid, out vec3 normal) {
    // read texel centers only: a filtered sample across a silhouette would
    // blend the depths of two unrelated surfaces (or of the background)
    // (the small offset keeps the choice stable when uv falls exactly between
    // two texels, as it does in the half resolution occlusion pass)
    uv = (floor(uv / dt_texel + 0.01) + 0.5) * dt_texel;
    vec4 s = texel(dt_depthTex, uv);
    valid = step(0.9, dot(s.gba, s.gba));
    normal = s.gba;
    float ze = -s.r;
    float wc = gl_ProjectionMatrix[2][3] * ze + gl_ProjectionMatrix[3][3];
    vec2 ndc = uv * 2.0 - 1.0;
    float xe = (ndc.x * wc - gl_ProjectionMatrix[2][0] * ze - gl_ProjectionMatrix[3][0]) / gl_ProjectionMatrix[0][0];
    float ye = (ndc.y * wc - gl_ProjectionMatrix[2][1] * ze - gl_ProjectionMatrix[3][1]) / gl_ProjectionMatrix[1][1];
    return vec3(xe, ye, ze);
}

// output: visibility, eye space normal x and y, eye depth.  The depth can be
// zero or negative (an orthographic camera can sit inside the model), so the
// background is marked with a depth of -1e30 instead.
void main() {
    float valid;
    vec3 n;
    vec3 C = positionAt(dt_uv, valid, n);
    if (valid < 0.5) { gl_FragColor = vec4(1.0, 0.0, 0.0, -1e30); return; }
    // the normal faces the eye; the blur gets it with z >= 0, as it reads
    // it back from x and y only
    vec3 V = gl_ProjectionMatrix[3][3] > 0.5 ? vec3(0.0, 0.0, 1.0) : -C;
    if (dot(n, V) < 0.0) n = -n;
    vec2 stored = n.z < 0.0 ? -n.xy : n.xy;

    // radius of the sampling disc in uv
    float wc = gl_ProjectionMatrix[2][3] * C.z + gl_ProjectionMatrix[3][3];
    vec2 ruv = dt_radius * 0.5 * vec2(gl_ProjectionMatrix[0][0], gl_ProjectionMatrix[1][1]) / max(wc, 1e-6);
    // Seen from very close the disc would cover half the screen, far too much
    // for the few samples taken: shrink the radius instead (limit: 8%% of the view).
    float scale = min(1.0, 0.08 / max(ruv.x, ruv.y));
    ruv *= scale;
    if (max(ruv.x / dt_texel.x, ruv.y / dt_texel.y) < 1.5) {
        gl_FragColor = vec4(1.0, stored, -C.z);
        return;
    }

    float R2 = dt_radius * dt_radius * scale * scale;
    float bias = 0.02 * dt_radius * scale + 0.0005 * abs(C.z);
    // per pixel rotation of the sampling spiral, repeating every 4x4 pixels:
    // exactly what the 4x4 blur of the composite pass averages away
    vec2 cell = mod(floor(gl_FragCoord.xy), 4.0);
    float spin = 6.2831853 * mod((cell.x * 4.0 + cell.y) * 7.0, 16.0) / 16.0;

    float sum = 0.0;
    for (int i = 0; i < DT_SAMPLES; i++) {
        float a = (float(i) + 0.5) / float(DT_SAMPLES);
        float angle = a * DT_TURNS * 6.2831853 + spin;
        float qv;
        vec3 qn;
        vec3 Q = positionAt(dt_uv + a * vec2(cos(angle), sin(angle)) * ruv, qv, qn);
        vec3 v = Q - C;
        float vv = dot(v, v);
        float vn = dot(v, n);
        float f = max(R2 - vv, 0.0);
        sum += qv * f * f * f * max((vn - bias) / (vv + 1e-4 * R2), 0.0);
    }
    // sum has the dimension length^5: dividing by radius^5 makes the result independent of the model size
    float occlusion = sum * 2.0 * sqrt(R2) / (R2 * R2 * R2 * float(DT_SAMPLES));
    float visibility = clamp(1.0 - dt_intensity * occlusion, 0.0, 1.0);
    gl_FragColor = vec4(visibility, stored, -C.z);
}
"""

BLUR_FRAGMENT = FRAGMENT_HEADER + """
uniform sampler2D dt_aoTex;   // visibility, normal x and y, eye depth (-1e30 = background)
uniform vec2 dt_step;         // one texel along the direction of the blur, in uv
uniform vec2 dt_aoTexel;      // size of a texel in uv
uniform float dt_radius;      // world units
varying vec2 dt_uv;

vec3 eyeAt(vec2 uv, float depth) {
    float ze = -depth;
    float wc = gl_ProjectionMatrix[2][3] * ze + gl_ProjectionMatrix[3][3];
    vec2 ndc = uv * 2.0 - 1.0;
    float xe = (ndc.x * wc - gl_ProjectionMatrix[2][0] * ze - gl_ProjectionMatrix[3][0]) / gl_ProjectionMatrix[0][0];
    float ye = (ndc.y * wc - gl_ProjectionMatrix[2][1] * ze - gl_ProjectionMatrix[3][1]) / gl_ProjectionMatrix[1][1];
    return vec3(xe, ye, ze);
}

vec3 normalOf(vec4 s) {
    return vec3(s.g, s.b, sqrt(max(0.0, 1.0 - s.g * s.g - s.b * s.b)));
}

void main() {
    // texel centres only: a filtered read would mix two surfaces at an edge
    vec2 lo = 0.5 * dt_aoTexel;
    vec2 uv0 = clamp((floor(dt_uv / dt_aoTexel + 0.01) + 0.5) * dt_aoTexel, lo, 1.0 - lo);
    vec4 c = texel(dt_aoTex, uv0);
    if (c.a < -1e29) { gl_FragColor = c; return; }
    vec3 nc = normalOf(c);
    vec3 C = eyeAt(uv0, c.a);
    // how far off the plane of this pixel a neighbour may be and still count
    // as the same surface
    float tolerance = 0.1 * dt_radius + 1e-4 * abs(c.a);
    float sum = c.r;
    float weight = 1.0;
    // a pixel with no neighbour on its own surface (a face one or two pixels
    // wide, whose normal is unreliable): mix by depth only, as before
    float looseSum = c.r;
    float looseWeight = 1.0;
    for (int i = 1; i <= 4; i++) {
        float g = exp(-float(i * i) / 10.0);
        for (int side = -1; side <= 1; side += 2) {
            vec2 uv = clamp(uv0 + float(i * side) * dt_step, lo, 1.0 - lo);
            vec4 s = texel(dt_aoTex, uv);
            float valid = step(-1e29, s.a);
            float plane = abs(dot(eyeAt(uv, s.a) - C, nc));
            float facing = max(dot(normalOf(s), nc), 0.0);
            facing *= facing;
            facing *= facing;
            float w = valid * g * max(0.0, 1.0 - plane / tolerance) * facing * facing;
            sum += w * s.r;
            weight += w;
            float wl = valid * g * max(0.0, 1.0 - abs(s.a - c.a) / dt_radius);
            looseSum += wl * s.r;
            looseWeight += wl;
        }
    }
    float strict = clamp(weight - 1.0, 0.0, 1.0);
    float visibility = mix(looseSum / looseWeight, sum / weight, strict);
    gl_FragColor = vec4(visibility, c.g, c.b, c.a);
}
"""

COMPOSITE_FRAGMENT = FRAGMENT_HEADER + """
uniform sampler2D dt_aoTex;     // blurred: visibility, normal x and y, eye depth
uniform sampler2D dt_depthTex;  // eye depth, facet normal (length 0 = background)
uniform vec2 dt_aoTexel;
uniform float dt_radius;
varying vec2 dt_uv;

void main() {
    vec4 center = texel(dt_depthTex, dt_uv);
    if (dot(center.gba, center.gba) < 0.9) discard;
    // the occlusion is already smooth: scale it up from the four nearest
    // texels, leaving out those of another surface (depth too different)
    vec2 t = dt_uv / dt_aoTexel - 0.5;
    vec2 base = floor(t);
    vec2 f = t - base;
    vec2 lo = 0.5 * dt_aoTexel;
    float sum = 0.0;
    float weight = 0.0;
    for (int j = 0; j < 2; j++) {
        for (int i = 0; i < 2; i++) {
            // stay inside the texture: its border reads as "fully occluded"
            vec2 uv = clamp((base + vec2(float(i), float(j)) + 0.5) * dt_aoTexel, lo, 1.0 - lo);
            vec4 s = texel(dt_aoTex, uv);
            float bilinear = (i == 0 ? 1.0 - f.x : f.x) * (j == 0 ? 1.0 - f.y : f.y);
            float w = (bilinear + 1e-3) * step(-1e29, s.a)
                      * max(0.0, 1.0 - abs(s.a - center.r) / dt_radius) + 1e-5;
            sum += w * s.r;
            weight += w;
        }
    }
    // black, blended over the picture: result = picture * visibility
    gl_FragColor = vec4(0.0, 0.0, 0.0, 1.0 - sum / weight);
}
"""


def available():
    return all(hasattr(coin, name) for name in
               ('SoSceneTexture2', 'SoShaderProgram', 'SoFragmentShader', 'SoVertexShader',
                'SoShaderParameter1f', 'SoShaderParameter2f', 'SoShaderParameter1i',
                'SoTextureUnit', 'SoDepthBuffer', 'SoTransparencyType'))


def signature(width, height, camera, scene, quality):
    """Everything the node tree depends on; a different signature means "rebuild".

    The radius and the intensity are not in it: they are shader parameters,
    changed in place by ``update`` (a rebuild means new off-screen buffers and
    shaders compiled again: a hitch, every time the automatic radius moved)."""
    return 'v2|%dx%d|%x|%x|%s' % (width, height, view_utils.node_address(camera),
                                  view_utils.node_address(scene), quality)


def update(root, radius, intensity):
    """Give an existing effect a new radius and intensity, without rebuilding it."""
    params = view_utils.find_child(root, PARAMS_NAME)
    if params is None:
        return
    values = {ROOT_NAME + 'Radius': float(radius), ROOT_NAME + 'Intensity': float(intensity)}
    for i in range(params.getNumChildren()):
        node = params.getChild(i)
        value = values.get(node.getName().getString())
        if value is not None and abs(node.value.getValue() - value) > 1e-9 * max(1.0, abs(value)):
            node.value = value


def current_signature(root):
    info = view_utils.find_child(root, ROOT_NAME + 'Info')
    return info.string.getValue().getString() if info is not None else None


def _program(vertex, fragment, parameters):
    vs = coin.SoVertexShader()
    vs.sourceType = coin.SoShaderObject.GLSL_PROGRAM
    vs.sourceProgram = vertex
    fs = coin.SoFragmentShader()
    fs.sourceType = coin.SoShaderObject.GLSL_PROGRAM
    fs.sourceProgram = fragment
    for i, parameter in enumerate(parameters):
        fs.parameter.set1Value(i, parameter)
    program = coin.SoShaderProgram()
    program.shaderObject.set1Value(0, vs)
    program.shaderObject.set1Value(1, fs)
    return program


def _named(node, suffix):
    node.setName(ROOT_NAME + suffix)
    return node


def _float(name, value):
    p = coin.SoShaderParameter1f()
    p.name = name
    p.value = float(value)
    return p


def _vec2(name, x, y):
    p = coin.SoShaderParameter2f()
    p.name = name
    p.value = coin.SbVec2f(float(x), float(y))
    return p


def _sampler(name, unit):
    p = coin.SoShaderParameter1i()
    p.name = name
    p.value = int(unit)
    return p


def _quad():
    coords = coin.SoCoordinate3()
    coords.point.setValues(0, 4, [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)])
    face = coin.SoFaceSet()
    face.numVertices.setValue(4)
    group = coin.SoGroup()
    group.addChild(coords)
    group.addChild(face)
    return group


def _depth(enabled):
    """Depth test/write switch.

    A scene texture renders (and clears!) its buffers with the depth settings
    in force at the place it sits in the graph: with depth writing off its
    depth buffer is never cleared and nothing gets drawn.  So the "off" node
    of a quad always comes *after* the texture nodes that quad uses.
    """
    node = coin.SoDepthBuffer()
    node.test = enabled
    node.write = enabled
    return node


def _hide_lines():
    """Keeps edges out of the depth pass: occlusion is about surfaces, and the
    edge lines FreeCAD draws slightly in front of the faces would show up as
    dark specks.  An all-zero line pattern, forced on everything below."""
    style = coin.SoDrawStyle()
    style.linePattern = 0
    for name in ('style', 'pointSize', 'lineWidth'):
        style.getField(name).setIgnored(True)       # leave these to the scene
    style.setOverride(True)
    return style


def _no_transparency():
    """Everything opaque, drawn at once: nothing gets queued for later."""
    node = coin.SoTransparencyType()
    node.value = coin.SoTransparencyType.NONE
    node.setOverride(True)
    return node


def _texture(width, height, texture_type, scene):
    tex = coin.SoSceneTexture2()
    tex.size = coin.SbVec2s(int(width), int(height))
    tex.type = texture_type
    tex.backgroundColor = coin.SbVec4f(0, 0, 0, 0)
    tex.transparencyFunction = coin.SoSceneTexture2.NONE
    tex.wrapS = coin.SoSceneTexture2.CLAMP
    tex.wrapT = coin.SoSceneTexture2.CLAMP
    tex.scene = scene
    return tex


def _unit(index):
    unit = coin.SoTextureUnit()
    unit.unit = index
    return unit


def _blur(width, height, camera, source, step, radius):
    """One direction of the blur, as a texture of the same size as ``source``.
    The camera is there only to load its projection matrix."""
    scene = coin.SoSeparator()
    scene.addChild(_no_transparency())  # alpha is the depth: see the occlusion pass
    scene.addChild(camera)
    scene.addChild(_unit(0))
    scene.addChild(source)
    scene.addChild(_depth(False))       # only after the texture: see _depth()
    scene.addChild(_program(QUAD_VERTEX, BLUR_FRAGMENT,
                            [_sampler('dt_aoTex', 0),
                             _vec2('dt_step', step[0], step[1]),
                             _vec2('dt_aoTexel', 1.0 / width, 1.0 / height),
                             radius]))
    scene.addChild(_quad())
    return _texture(width, height, coin.SoSceneTexture2.RGBA32F, scene)


def build(width, height, camera, scene, radius, intensity, quality):
    """Node tree of the effect, to be added right after the scene in the view."""
    samples, ao_scale, turns = QUALITY.get(quality, QUALITY['Medium'])
    shrink = min(1.0, float(MAX_TEXTURE) / max(width, height, 1))
    width = max(int(width * shrink), 8)
    height = max(int(height * shrink), 8)
    ao_w = max(int(width * ao_scale), 8)
    ao_h = max(int(height * ao_scale), 8)

    # pass 1: eye depth of the scene, seen through the view's own camera
    depth_scene = coin.SoSeparator()
    # off then on: SoAnnotation switches depth testing off behind Coin's back,
    # a change of value is what makes Coin switch it on again for real
    depth_scene.addChild(_depth(False))
    depth_scene.addChild(_depth(True))
    depth_scene.addChild(_no_transparency())
    depth_scene.addChild(camera)
    depth_scene.addChild(_hide_lines())
    depth_scene.addChild(_program(DEPTH_VERTEX, DEPTH_FRAGMENT, []))
    depth_scene.addChild(scene)
    depth_tex = _texture(width, height, coin.SoSceneTexture2.RGBA32F, depth_scene)

    # pass 2: occlusion.  The camera is there only to load its projection matrix.
    ao_scene = coin.SoSeparator()
    # no blending: the alpha channel carries the depth, not a coverage (the
    # composite has blending on, and the passes it triggers would inherit it)
    ao_scene.addChild(_no_transparency())
    ao_scene.addChild(camera)
    ao_scene.addChild(_unit(0))
    ao_scene.addChild(depth_tex)
    ao_scene.addChild(_depth(False))    # only after the texture: see _depth()
    # radius and intensity: named, and also kept under the root (PARAMS_NAME)
    # so that update() finds them again
    radius_ao = _named(_float('dt_radius', radius), 'Radius')
    intensity_ao = _named(_float('dt_intensity', intensity), 'Intensity')
    radius_composite = _named(_float('dt_radius', radius), 'Radius')
    ao_scene.addChild(_program(QUAD_VERTEX,
                               OCCLUSION_FRAGMENT % {'samples': samples, 'turns': turns},
                               [_sampler('dt_depthTex', 0),
                                _vec2('dt_texel', 1.0 / width, 1.0 / height),
                                radius_ao,
                                intensity_ao]))
    ao_scene.addChild(_quad())
    # the normal and the depth travel along with the occlusion.  Full floats:
    # half floats lose the depth (steps of 1 at 2000, nothing above 65504)
    ao_tex = _texture(ao_w, ao_h, coin.SoSceneTexture2.RGBA32F, ao_scene)

    # passes 3 and 4: blur across, then down
    radius_x = _named(_float('dt_radius', radius), 'Radius')
    radius_y = _named(_float('dt_radius', radius), 'Radius')
    across = _blur(ao_w, ao_h, camera, ao_tex, (1.0 / ao_w, 0.0), radius_x)
    blurred = _blur(ao_w, ao_h, camera, across, (0.0, 1.0 / ao_h), radius_y)

    # pass 3: composite over the picture
    root = coin.SoAnnotation()          # drawn in the end-of-frame phase, see above
    root.setName(ROOT_NAME)
    root.renderCulling = coin.SoSeparator.OFF
    root.pickCulling = coin.SoSeparator.OFF

    info = coin.SoInfo()
    info.setName(ROOT_NAME + 'Info')
    info.string = signature(width, height, camera, scene, quality)
    root.addChild(info)
    params = coin.SoGroup()             # not drawn: only there to be found by name
    params.setName(PARAMS_NAME)
    for node in (radius_ao, intensity_ao, radius_x, radius_y, radius_composite):
        params.addChild(node)
    root.addChild(params)

    # switched off while the view is navigated, see navigation.py
    switch = coin.SoSwitch()
    switch.setName(SWITCH_NAME)
    switch.whichChild = coin.SO_SWITCH_ALL
    root.addChild(switch)

    body = view_utils.skip_bounding_group()     # keep the quad out of "fit all"
    switch.addChild(body)

    pick = coin.SoPickStyle()
    pick.style = coin.SoPickStyle.UNPICKABLE
    body.addChild(pick)
    light_model = coin.SoLightModel()
    light_model.model = coin.SoLightModel.BASE_COLOR
    body.addChild(light_model)
    draw_style = coin.SoDrawStyle()
    draw_style.style = coin.SoDrawStyle.FILLED
    body.addChild(draw_style)
    blend = coin.SoTransparencyType()
    blend.value = coin.SoTransparencyType.BLEND
    body.addChild(blend)
    material = coin.SoMaterial()
    material.diffuseColor = (0, 0, 0)
    material.transparency = 0.5         # only there to make Coin enable blending
    body.addChild(material)
    body.addChild(_unit(1))
    body.addChild(depth_tex)
    body.addChild(_unit(0))
    body.addChild(blurred)
    body.addChild(_depth(False))        # only after the textures: see _depth()
    body.addChild(_program(QUAD_VERTEX, COMPOSITE_FRAGMENT,
                           [_sampler('dt_aoTex', 0),
                            _sampler('dt_depthTex', 1),
                            _vec2('dt_aoTexel', 1.0 / ao_w, 1.0 / ao_h),
                            radius_composite]))
    body.addChild(_quad())
    return root
