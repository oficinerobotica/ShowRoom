# Changelog

## ShowRoom 1.5.0

New
- Feature timeline: the mouse resting on a feature draws the faces it made over the model, in
  green where it adds material and in red where it removes it, faint through the model and
  stronger where they are in sight, with its profile sketch as lines. Nothing is recomputed.
- Feature timeline: first / back / forward / end buttons move the Tip; the line under the
  features is coloured up to the Tip and the features after it are faded.
- Feature timeline: the sketches a feature uses sit under it. A small number on the top edge of
  the feature opens them in a box above the bar; a click outside closes it.
- Feature timeline: a pin, as on the floating panel. Not pinned, the bar slides out when the
  mouse leaves it and leaves a small tab with the Body's name that brings it back.
- Reflections: the room shiny parts reflect can be chosen in Settings > Reflections: Studio,
  Showroom, Loft, Sky, or your own panorama (a Radiance .hdr or an equirectangular .jpg/.png).

Changed
- Feature timeline: a compact look. The bar is lower and only as wide as its features need, with
  no frame around each feature; the Body's icon, name and number of features on the left; a
  long Body scrolls with a thin scroll bar and faded ends. Icon sizes are 24 / 30 / 38 px.
- Feature timeline: the bar slides in and out, and hides while its 3D view is not the tab in
  front (Start page, other documents).
- Reflections with the orthographic camera: a flat face shows the room sliding across it instead
  of one flat colour.

Fixed
- Feature timeline: a right click on the bar also opened the menu of the 3D view.
- Feature timeline: the bar stayed on screen over the Start page.

## ShowRoom 1.4.1

New
- Material section in the Appearance panel: a gallery of ten materials (matte plastic, glossy
  plastic, ABS, rubber, matte metal, polished metal, anodized, brass, copper, glass). A material
  sets FreeCAD's own material fields and the reflection of the part; Color then changes the
  colour and keeps the character of the material. Shape (transparency, shininess, reflection,
  display mode, lighting) stays below, closed, for touch-ups. On single faces the materials
  work too, without reflections.
- Reflections: shiny parts reflect a studio around them (a bright ceiling, a soft horizon, a
  dark floor), blurred on rough materials and tinted by coloured metals. Reflection property
  from 0 to 100 % per object, set by the materials and adjustable in Shape. Shown in Shaded
  and Flat Lines, on whole bodies, not on the image of a texture; the reflections stay out of
  the shadows and the ambient occlusion.
- Ambient occlusion computed as ground truth ambient occlusion (GTAO), ported from obelisk79's
  pull request (#1): exact face normals, clean flat faces, fewer depth reads.
- While navigating: a new choice, Reduce ambient occlusion, keeps the occlusion at half
  resolution while the view moves instead of pausing it; the shadows pause.
- Feature timeline (toolbar button, off by default): the features of the Part Design Body in
  order along the bottom of the 3D view. Click selects, double click edits, the Tip marker is
  dragged to roll the model back; right click to edit, suppress, roll to a feature or to the
  end. Width and icon size in Settings > Panels.
- Experimental: ambient occlusion from the depth the view has already drawn (AOFromViewDepth,
  "From the view depth" in the scene panel), through PySide6.QtOpenGL, so the model is not
  drawn a second time. Off by default; where QtOpenGL is missing the usual effect is used.

Changed
- Ambient occlusion: a blur that stays on each surface (less grain on flat faces), an automatic
  radius that follows the size of the parts, contacts at full strength with a fainter wide halo,
  and less work for the graphics card.
- Dragging the parts of an assembly: the shadow catcher keeps its shadow during the drag and is
  drawn again when the parts stop; shadows and shadow catcher come back only once the mouse
  button is released.
- The search for what the effects leave out (transparent parts, annotations) is much faster: on
  a large assembly a check takes milliseconds instead of about a second.
- A link selected in an assembly opens the Appearance panel on the part it shows.
- Appearance: Default look gives back FreeCAD's own material for new shapes and takes the
  reflection away.
- Agent guides (AGENTS.md, docs/agents) brought up to date with ShowRoom 1.4.0.

Fixed
- With ambient occlusion on, the view was redrawn all the time while still, which made the
  whole interface slow.
- Crash when adding a joint or dragging the parts of an assembly with real-time shadows on.
- The view was redrawn without end while the axes of an Origin were shown (for example through
  a link to a Part) with shadows, shadow catcher or ambient occlusion on.
- A pause of about a second each time the parts of a large assembly stopped during a drag.
- Ambient occlusion: dotted lines along edges, depending on the graphics driver.
- Ambient occlusion: dots and horizontal lines with the orthographic camera.
- Ambient occlusion: ghost copies of outlines (rings) sliding over the faces while the view
  moved.
- Ambient occlusion: a link that shows its object only later kept an old copy of the model.
- Appearance: a part picked through a link of an assembly was no longer drawn as a bounding
  box while the panel is open.

## ShowRoom 1.4.0

New
- Four new textures: Porcelain Tiles, Rustic Tiles, Herringbone Parquet and Steel Grating
  (a PNG whose openings are see-through).
- Relief for textures: a normal or height map next to the image is found by its name
  (Stone_normal.png for Stone.jpg; also _nrm, _nor_gl, _bump, _height, _disp) and baked
  into the image. Relief slider from 0 to 200 %, and a "Generate relief" button that makes
  one from the brightness of the image. The relief is lit from a fixed side; it does not
  follow the lights of the scene.
- Textures and colours on single faces. Body / Faces / Clear at the top of the Appearance
  panel; in Faces mode each face can have its own image, tile size, rotation and relief,
  and faces without an image their own colour, transparency and shininess. The picked faces
  are shown by an outline: click adds, Ctrl+click takes away, a click in the empty space
  loses nothing. Faces of linked parts can be picked too. Face names follow the shape as it
  changes, like a sketch attached to a face.
- Stretch over the face (Faces mode): one image, such as a label or a photo, laid once over a
  face instead of repeated. Width, height and position in mm from the middle of the face; the
  height follows the proportions of the image unless set. What goes past the edge of the
  face is cut. On a cylinder the image goes round it like a label.
- Advanced section in the Appearance panel: image quality and largest image side, for all
  textures.

Changed
- Smaller files: an image used by several objects or faces is stored once in the document
  (hidden object "ShowRoom textures"); ShowRoom's own textures are not stored, only their
  name; relief maps are stored as JPEG, at most 2048 px. Older documents are converted when
  opened. Images nobody uses are removed when the Appearance panel is closed with OK.
- Shininess slider from matte to glossy in even steps; it also sets the strength of the
  highlight (specular colour).
- Textures are drawn at full quality: labels and photos are no longer pixelated.
- Effects toolbar: the shadow, shadow catcher, ambient occlusion and turntable buttons show
  whether the effect is on (#8).
- Dragging the parts of an assembly counts as navigating: ambient occlusion pauses as set
  in "While navigating" and comes back a moment after the parts stop; shadows and the
  shadow catcher follow once at the end of the move instead of at every step.
- Ambient occlusion: a new radius or intensity, also the automatic radius changing as parts
  move, no longer rebuilds the effect.
- Lighter checks in the background while the view moves (scene settings, task panels).

Fixed
- Crash while dragging the parts of an assembly, or opening a file with an assembly, with
  the shadow catcher or real-time shadows on (#5).
- Objects made only of lines, such as the sun diagram of the Solar workbench, cast shadows
  (#7).
- With real-time shadows on, the light gizmo and the ground shadow of the shadow catcher
  disappeared in files with an assembly (elements FreeCAD always draws on top, such as the
  lock of a grounded joint, are now left out of the shadow maps).
- Ambient occlusion: a transparent part inside a Part, an assembly or a link took the whole
  container out of the ambient occlusion; now only the transparent part is left out.
  Hovering faces of large models was slow with ambient occlusion and a transparent object.
- The selection and preselection colour shows over textured faces, also on parts of
  assemblies and links.

## ShowRoom 1.3.1

Fixed
- SpaceMouse, rotate around selection: with an orthographic view the selection was often
  not brought to the middle and panning was not locked until the first SpaceMouse move
  (FreeCAD leaves the orthographic camera level with the model or past it).

## ShowRoom 1.3.0

New
- SpaceMouse: Rotate around selection, a fourth toggle on the SpaceMouse toolbar. Selecting
  something slides the view until it is in the middle; the SpaceMouse then rotates around it
  and only zooms, with no panning, while something is selected. With nothing selected the
  SpaceMouse works as usual. It sets the rotation mode "Window center" while on and gives
  the previous one back afterwards.
- SpaceMouse section in the settings: rotate around the selection, bring the selection to
  the middle, keep it there (rotate and zoom only), and no rotation while editing a sketch
  (the rotation lock switches on in a sketch and goes back as it was when it closes).
- Floating panel: a button between the visibility button and the pin (and the setting
  Show on selection) chooses whether selecting something opens a rolled-up or autohidden
  panel, or only the mouse does.

Fixed
- The SpaceMouse toggles work from a SpaceMouse button (Customize > Spaceball Buttons): each
  press switches them on or off, and the toolbar button shows the state.
- Ambient occlusion left out a whole Body when one of its sketches was visible with a
  Transparency (common in files from older FreeCAD versions): Transparency only counts on
  objects that draw faces.
- Compass rose: with real-time shadows on, the N E S W letters took the shadow shader's
  colour or turned into black boxes.

## ShowRoom 1.2.0

New
- Floating properties panel over the 3D view, with Data / View / Task tabs. FreeCAD's own
  task panel lives in the Task tab; Autotask switches to it when a task starts (Pad, Pocket,
  sketch editing) and back to Data when it ends.
- ShowRoom's own Data / View editor (QML): switches, choices, numbers with units, colours
  with quick picks, sliders, vectors, links as menus, placement as position + yaw/pitch/roll,
  search field, fx button that opens FreeCAD's expression editor. What it cannot edit opens
  FreeCAD's editor on that property, with a Back button.
- Table layout for the Data / View editor (on by default, Settings > Properties panel): an
  icon for the kind of each property, lines between rows, the row under the mouse lit,
  short choices as segmented controls, links as chips, expressions as violet pills,
  read-only values with a lock, sections with their count and how many were edited.
- Appearance in the Data tab (colour, transparency); for a feature inside a Body
  it edits the Body, which is what is shown.
- Panel visibility: fixed, rolled up (opens on hover) or autohide (slides to the nearer
  screen edge, comes back on touching it, on a selection or when a task opens), with
  animation curve and time in the settings; Pin keeps it open during tasks.
- Resizable from every edge, remembers its place (anchored to its side of the window),
  optional blurred background, hidden over the Start page.
- Preferences in a floating QML window with the sections on the right: search across all
  settings, live preview of the default scene, live preview of the animation curve, dots on
  settings changed from the default (click to reset), count of pending changes,
  Apply / OK / Cancel.
- Section style for all ShowRoom panels: Flat, Inset, Outset, Outline.
- Grid style: square grid or compass rose (the sun's compass on the ground: dashed circle
  with N E S W, north on +Y); in the grid's panel (double click) and as default in the
  settings. Grid and rose fit the model when created; both are hidden while a sketch is
  edited.
- Your own texture folder (Settings, Textures), shown in the gallery after the bundled ones.
- Sliders redrawn (thicker track, ringed thumb); they follow the mouse at once and a drag
  is a single undo step.
- Right click on a row of the Data / View editor (type icon included) opens FreeCAD's own
  menu for that property: Copy, Add Property, Rename / Delete, Property Uses, Show Hidden,
  Status. Expression opens ShowRoom's expression editor (Data properties); with Show Hidden
  the hidden properties are listed too, read-only.
- Shape Material: Edit opens FreeCAD's material dialog.

Fixed
- Windows: QML panels were empty (Qt Quick now draws with OpenGL, widget panels otherwise).
- The view turned black on some drivers during feature operations: the shadow catcher
  waits while another workbench's task panel is open.
- Toggling "Show final result" / "Show preview overlay" in a feature panel made the whole
  view darker or lighter: the model's size is not measured again while the panel is open.
- Transparency seemed to act only at the start of the slider: see-through objects are left
  out of the ambient occlusion pass.
- A new appearance of a selected object (or face) only showed after the next click.
- The light panel no longer covers the floating panel; rounded corners without square
  edges; the dynamic grid is left out of the thumbnail saved in the file.
- Choice rows with fewer labels than values (files from older versions).
- The Data / View editor lists exactly the rows of FreeCAD's own property editor: no
  duplicates and nothing FreeCAD does not show (Line / Point Color Array, line and point
  shininess, a second Line color in the View tab; Shape in the Data tab). In the Data tab
  the appearance row keeps only the colour: shininess stays in the View tab.
- Edit opened FreeCAD's editor on the wrong property (Point Color Array showed Point Size):
  FreeCAD's row is now found by the property's real name, also with FreeCAD translated.

Internal
- The sketch / feature-panel pauses of the effects are gathered in SceneFX/pauses.py.
- Unused helpers removed.

## ShowRoom 1.1.7

- Windows: QML panels were empty ("Failed to get a QRhi"): Qt Quick now draws with OpenGL like the 3D view; where that is not possible the classic widget panels are used.

## ShowRoom 1.1.6

- Effects pause only for Create sketch's plane choice, attachment panels and sketch editing; Pad, Pocket and other task panels keep them.

## ShowRoom 1.1.5

Fixed
- With ambient occlusion on, the origin planes could not be picked (no plane for a new sketch).
  While a task panel of another workbench is open (Create sketch, attachment, features) or a
  sketch is busy, the effects pause and come back afterwards.

Changed
- Settings panel: ambient occlusion comes before shadows in the default scene.

## ShowRoom 1.1.4

Fixed
- Same as 1.0.3: no shadow node in the scene while a sketch is busy (the real fix of the sketch
  crash), and gizmos for lights in opened files.

## ShowRoom 1.1.3

Fixed
- With the shadow catcher on, FreeCAD crashed when a sketch was created or opened for editing:
  the catcher now pauses together with the shadows while a sketch is selected or edited.

## ShowRoom 1.1.1

Fixed
- FreeCAD crashed when a sketch was opened for editing with shadows on (now the default in new
  documents): shadows pause as soon as a sketch is created or selected and while an object is
  in edit mode, and come back afterwards.
- A document created by Part Design's *Create body* (or *Create part*) did not get the scene.

## ShowRoom 1.1.0

New
- *ShowRoom settings…* (gear, last toolbar button): startup, what every new document starts
  with (scene, lights, grid), the default scene (shadows, catcher, ambient occlusion,
  navigation), gizmos, panels, textures, export and reset.
- New documents get the scene, three-point lights and the dynamic grid by default, without
  being marked as modified. Documents created by scripts and opened files are left alone.

## ShowRoom 1.0.1

Fixed
- With ShowRoom installed, Part objects lost `ViewObject.DiffuseColor`, which broke other
  add-ons that read it (for example SheetMetal's *Make Wall*). The texture watcher used a GUI
  document observer that FreeCAD calls while a view provider is still being built; handing
  that view provider to Python gave it the generic wrapper for good. Textures now follow the
  display mode with a Coin sensor instead.

## ShowRoom 1.0.0

First release under the new name. ShowRoom continues Display Tools 1.7.1 and opens its documents.

New
- Name, workbench, menu and toolbars are now *ShowRoom*; commands are `ShowRoom_…`.
- The scene icon opens the scene settings in the task panel (it creates the scene
  configuration the first time); the separate *Display effects panel* command is gone.
- New scenes: shadow and ambient occlusion quality High, shadow darkness 50 %.
- New icons for the workbench, appearance, effects, rigs, turntable and SpaceMouse locks, in
  the style of the scene icon (source: `tools/icons/gen.py`).
- Preferences are copied from Display Tools on the first start; a warning appears if Display
  Tools is installed too.

Changed
- Licence: LGPL-2.1-or-later, like FreeCAD (Display Tools was MIT; see NOTICE.md).

# Display Tools (previous name)

## Display Tools 1.7.1

Fixed
- The sun icon jumped the first time it was clicked: its circle around the model was only
  measured on selection. It now follows the model (recompute, show/hide, undo, opening).

## Display Tools 1.7.0

New
- *Appearance…* replaces *Texture…* and *Remove texture*: one task panel for color,
  transparency, shininess, display mode, lighting, draw style, lines, points and texture
  (with a *None* tile). OK keeps, Cancel puts everything back. Also in the right-click menu.
- Directional light task panel: *Morning*, *Noon*, *Evening*.

Fixed
- Picking another texture in the panel did not change the image on screen (FreeCAD keeps the
  new image under the old file name).
- *Remove texture* closed the panel, and reopening it laid the default wood again.

## Display Tools 1.6.0

New
- Light gizmos replace Coin's manipulators: constant-size icons, and when a light is selected,
  handles drawn over the model (spot: axis arrows, target that snaps to the surface, cone grip;
  sun: compass and elevation arc; point: drop line). Hover highlight, one undo step per drag,
  Esc cancels, double click opens the task panel. Not tinted by shadows or ambient occlusion.
- Floating QML panel in the 3D view for the selected light (pin, close, *All options…*),
  with a compass for the sun and quick presets. Preference `InViewPanel`.
- Spot lights have a `Target`: moving the light keeps it aimed at the same point.

Changed
- `Scale` and `GizmoPosition` are no longer used and are hidden in old files.

## Display Tools 1.5.0

New
- QML task panels for lights, dynamic grid, display effects and textures, opened by double
  clicking the object in the tree or at creation, with OK / Cancel as in Part Design. Same
  components as the Plastic add-on; Qt Widgets fallback when Qt Quick is missing.

Fixed
- With more than about 5 lights switched on and shadows on, Coin's shadow shader failed to
  compile (more than 8 OpenGL lights). The lights beyond the limit are now left out, with a
  message.
- Texture gallery: the chosen image is recognised although FreeCAD renames the copy it keeps.

## Display Tools 1.4.0

New
- Textures: an image per object, box projected (`TextureImage`, `TextureScale`,
  `TextureRotation`), stored in the document. Six tileable materials included.
  Hovered and selected faces are highlighted over the image, in FreeCAD's own colors.

## Display Tools 1.3.0

New
- Light rigs: three-point, studio, sun. `Azimuth` / `Elevation` on directional lights.
- Shadow catcher (`ShadowCatcher`): soft shadow on an invisible ground.
- Display effects task panel, also opened by double clicking the scene configuration
  in the tree or from its context menu.
- Turntable (`TurntablePeriod`).

Fixed
- With shadows on, directional and spot lights with `CastShadows` off cast shadows anyway
  (blocky ones), and through the code path that could crash FreeCAD: Coin turns every light
  found inside its shadow group into a shadow caster. They are now kept outside of it.

## Display Tools 1.2.0

New
- Effects are paused while the view is navigated (`WhileNavigating`,
  `NavigationResumeDelay` on the scene configuration).

## Display Tools 1.1.0

Compatibility
- Works on FreeCAD 26.3. There `getSceneGraph()` returns a new root node, with the view's
  own lights in a separate group: lights inserted at fixed child positions ended up *after*
  the model and lit nothing. The lights are now placed by looking at what the scene graph
  really contains, which also keeps FreeCAD 1.0 / 1.1 working.
- Qt6 / PySide6: `Utils.qtutils` imports through FreeCAD's `PySide` shim only.
- Proxies define `dumps` / `loads` (the names FreeCAD uses with Python 3.11+).

New
- Real-time shadows (Coin shadow group), with a `CastShadows` switch on directional and
  spot lights.
- Screen space ambient occlusion.
- Dynamic grid: `ZOffset`, `CenterOnScene`, `GroundPlane`, `GroundColor`.
- Spot light: `DropOffRate`. Directional light: `GizmoPosition`.
- SpaceMouse lock rotation / translation / horizon are implemented.
- "Display Tools" menu; every command creates one undo step.

Fixed
- Dynamic grid not always at the lowest point of the scene: it reacted to a visibility
  change before the view had applied it, only counted solids with a volume, and ignored
  the placement of containers (Part, Body, Link). The bottom of the scene is now measured
  on the 3D view itself, a moment after the change.
- Grid not placed when created, lines overshooting when `Size` is not a multiple of
  `Spacing`, `Placement` rotation ignored, grid inflating *Fit all*.
- Opening a saved document raised "Property ... already exists" for every light, after
  which lights and grid were no longer recognised (duplicate scene folders, ...).
- Lights, manipulators and grid were added to whatever 3D view happened to be active:
  wrong document when loading files, missing in a second view, never back after
  undoing a deletion, drawn twice in the active view.
- Manipulator drawn away from its light as soon as `Scale` was not the default.
- Directional light created with a null direction; spot cut-off accepted up to 180°
  (Coin's limit is 90°).
- "Not yet implemented" printed at every start; debug output flooding the console and
  report view.
- `package.xml`: icon path with the wrong case (no icon in the Addon Manager on Linux),
  licence not matching the LICENSE file.

- Crash (segmentation fault in `SoSeparator::GLRenderInPath`) with ambient occlusion or
  shadows on, e.g. when selecting a group in the tree. The off-screen passes rendered the
  whole selection root, FreeCAD's "selection on top" included, with the view's own render
  action: paths queued for the end of the frame got the wrong root. The passes now render
  only the view providers' roots, with transparency off, and ambient occlusion is drawn in
  the end-of-frame phase.
- Grid cut off by the camera clipping planes (it was left out of the view's bounding box).
- Shadow maps of directional lights are fitted to the model, not to grid and gizmos.

Changed
- Grid and light manipulators count again for *Fit all*.
- Commands are prefixed `DisplayTools_` (they are global in FreeCAD; names such as
  `Separator` or `Dynamic_Grid` could clash with other addons). Custom toolbars that
  used the old names need the buttons added again.
- New lights start at intensity 0.6 instead of 1.0.
- The scene folder no longer creates the unused, hidden `Lights` part.
- Removed the unfinished `CoinLights/manipulator.py`, backup files and the test command.
