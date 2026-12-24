ANIMA

# Anima

[![Test Anima](https://github.com/8bit-euclid/Anima/actions/workflows/test_anima.yml/badge.svg?branch=main)](https://github.com/8bit-euclid/Anima/actions/workflows/test_anima.yml)
[![Coverage](https://raw.githubusercontent.com/8bit-euclid/Anima/coverage-badge/coverage.svg)](https://github.com/8bit-euclid/Anima/actions/workflows/test_anima.yml)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue)](https://www.python.org/downloads/)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE.md)
[![Latest tag](https://img.shields.io/github/v/tag/8bit-euclid/Anima?sort=semver)](https://github.com/8bit-euclid/Anima/tags)

**Anima** is a Python framework for Blender focused on mathematical visualizations, procedural animations, and educational content. It provides tools for animating curves, rendering LaTeX text, managing scenes, and supporting a streamlined development workflow.

## Features

- Tools for animating curves, splines, and geometric objects
- LaTeX text rendering as animated 3D glyphs
- Bézier spline and curve utilities
- Automated scene setup and cleanup
- Hot reload support for rapid development

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python package manager)
- [GNU Make](https://www.gnu.org/software/make/) (for building, testing, and running)
- [Python 3.13](https://www.python.org/downloads/) (matches the Python version bundled with Blender 5.1.2)
- [Blender](https://www.blender.org/download/) 5.1.2 (matches the pinned `bpy` dependency and bundled Python 3.13)
- [wmctrl](https://linux.die.net/man/1/wmctrl) (Linux only; used to focus the Blender window on hot reload).
- [Visual Studio Code](https://code.visualstudio.com/) (optional, but recommended for development)

## Installation

1. **Clone the Repository**
   ```bash
   git clone https://github.com/8bit-euclid/Anima.git
   cd Anima
   ```

2. **Configure Blender Settings**

   Edit `pyproject.toml` to specify your Blender version and installation directory:

   ```toml
   [tool.blender]
   version = "5.1.2"
   install-dir = "~/Applications/blender/"
   ```

   > **Note:** Keep the `bpy` dependency in `[project].dependencies` aligned with this version. Your Blender directory
   > must follow the naming convention `blender-{version}-{platform}` (e.g., `blender-5.1.2-linux-x64`).

3. **Install the Project**
   ```bash
   make install
   ```

## Verification

After installation, verify the setup by running tests:

```bash
make test
```

The coverage badge shows the combined line and branch coverage from the latest successful main-branch CI run.
It excludes the vendored EasyBPY file and may be cached by GitHub.

## Make Targets

The project includes several make targets for common development tasks. Run `make help` to see all available targets, or use these essential commands:

| Command | Description |
|---------|-------------|
| `make help` | Show all available targets with descriptions |
| `make install` | Install the project and its dependencies |
| `make install-dev` | Install the project in development mode |
| `make install-blender-deps` | Install Blender-specific dependencies |
| `make install-system-deps` | Install required system packages (e.g. wmctrl) |
| `make run` | Run the project |
| `make test` | Run all tests |
| `make test-coverage` | Run tests with line and branch coverage (80% minimum) |
| `make mutation-test SOURCE=... TESTS="..."` | Run focused mutation tests |
| `make format` | Format code using Ruff |
| `make lint` | Lint the project using Ruff |
| `make clean` | Clean build artifacts and cache files |
| `make all` | Run the complete workflow (clean, format, lint, install, and test) |

### Mutation testing

Run mutation testing explicitly for one source file and its relevant test files, for example:

```bash
make mutation-test SOURCE=src/anima/animation/stagger.py TESTS="tests/animation/test_stagger.py"
```

`TESTS` accepts whitespace-separated test-file paths or pytest node IDs. The command runs Mutmut in a temporary
copy of the source and tests, then prints surviving mutations and their diffs for review. It does not impose a
mutation-score threshold: survivors can be equivalent changes or expose missing assertions. Tests that rely on
external resources or repository files beyond the copied source, tests, scripts, and project configuration may
need a different test setup. Mutation testing is not part of the default test run or CI.

## Upgrading Blender

To upgrade to a new Blender version:

1. Install the new Blender version following the naming convention
2. Update `tool.blender.version` and the matching `bpy` dependency in `pyproject.toml`; check the Python requirement
   and bundled NumPy version as well
3. Run `make install` to update the project environment and `make install-blender-deps` to install dependencies into
   Blender's Python environment

The Blender installation path is derived from `tool.blender.install-dir` and `tool.blender.version`; the `bpy`
dependency is pinned separately and must be kept in sync manually.

## Development Workflows

### Running Anima with Blender

To start Blender using the **Blender Development** extension in Visual Studio Code:

```bash
make run
```

1. Open the Anima project folder in VSCode and navigate to the `run.py` file.
2. Select **Blender: Start** from the command palette (`Ctrl+Shift+P` → "Blender: Start").
3. When prompted, select the Blender executable from your installation directory.
4. Blender will launch with the current project loaded, enabling rapid development and testing.
5. Run `anima` in Blender by selecting **Blender: Run Script** from the command palette (`Ctrl+Shift+P` → "Blender: Run Script").
6. Repeat step 5 to hot-reload recent changes into Blender.

On Linux, Anima requests NVIDIA PRIME offload for both the interactive viewport and headless EEVEE rendering.
If NVIDIA detection fails or existing GPU environment settings conflict, the launch fails rather than falling back.
To explicitly use the system graphics device instead, set `ANIMA_VIEWPORT_GPU=system`. This opt-out affects Blender
graphics, not Cycles device selection or the desktop.

## Optional: Set a Key Binding for "Blender: Run Script"

To streamline step 5, you can assign a custom key binding (e.g., `Ctrl+Shift+B`) to the **Blender: Run Script** command in VSCode:

1. Open the command palette (`Ctrl+Shift+P`) and search for "Preferences: Open Keyboard Shortcuts".
2. In the search bar, type `Blender: Run Script`.
3. Click the pencil icon next to the command and press your desired key combination (e.g. `Ctrl+Shift+B`).
4. Press **Enter** to save the key binding.

Now, you can quickly hot-reload recent changes in Blender using your chosen shortcut.

## Rendering a 4K video

`make render` renders the lesson headlessly with Cycles (OptiX GPU, 3840×2160, 60 fps) to PNG frames in `out/<name>_frames/`, then encodes `out/<name>.mp4` with ffmpeg (H.264, CRF 16, BT.709; requires `ffmpeg`).

Cycles defaults to NVIDIA OptiX, falling back to CUDA, and fails if neither is available. `DEVICE=CPU` explicitly
selects CPU rendering instead; the Linux graphics-device check still applies unless explicitly opted out. EEVEE
uses Blender's graphics device rather than the Cycles device setting.

- Frames are resumable: after a crash, overheat or Ctrl+C, re-run the same command to continue. Use `RESTART=1` after changing the scene.
- Between frames, rendering pauses while the GPU is above 83 °C and resumes at 72 °C. Per-frame time, ETA, GPU temperature and VRAM are logged.
- Options: `SCRIPT=`, `OUTPUT=out/x.mp4`, `PREVIEW=1` (1080p EEVEE), `DEVICE=CPU`, `DEPTH=16` (16-bit PNG frames), `RESTART=1`.
- `make render-frame FRAME=120` renders one test frame to check time and VRAM; `make encode FRAMES=<dir> OUTPUT=<file.mp4>` re-encodes existing frames.

## Frame dimensions and background profile

`anima.scene.profile.FRAME_16X9_V1` is the starting visual profile for a consistent series:

| Metric | Value |
|---|---:|
| Visible orthographic frame | 20 × 11.25 scene units, centered at (0, 0) |
| Background, including 0.2 units of bleed on each edge | 20.4 × 11.65 units |
| Centered safe area (5% margin on each side) | 18 × 10.125 units |
| Reference output / master | 1920 × 1080 / 3840 × 2160, square pixels, 60 fps |
| Pixels per scene unit | 96 at 1080p; 192 at 4K |
| Typography presets (TeX points) | body 10 pt, label 7.5 pt, title 15 pt |
| TeX dimension conversion | 0.08 scene units per TeX point |
| Background texture tile | 10 × 10 scene units |

These are initial design values, not verified readability limits. The visual profile is immutable and named: introduce
a new profile/version for deliberate series-wide changes, rather than silently changing the meaning of an existing
video. Preserve the font, TeX preamble, texture assets, Blender/TeX versions, render settings, and encoding settings
when reproducing a series. The profile retains its original `paper-16x9-v1` identity despite its general API name.
The default 0.015-unit curve width is about 1.44 pixels at 1080p. This also reduces defaults derived from curve width,
including point radii and arrow sizes; explicitly specified widths are unchanged.

The default demo uses `create_background` from `anima.scene.background` and `configure_lighting` and
`configure_camera` from `anima.scene.setup`. The camera helper checks the configured resolution's aspect ratio,
sets square pixels and a centered
orthographic camera at (0, 0, 10), and configures clipping. It also **reconfigures an existing active camera**;
parented, constrained or animated cameras are rejected, and render borders and depth of field are disabled.
Camera height does not control orthographic zoom. The lighting helper
creates a fixed sun and a new scene world and sets sRGB/AgX color management; call it intentionally because it
replaces the scene's world. Preview EEVEE and final Cycles are not visually identical.

`create_background(texture_dir)` loads recognized texture maps and registers the rectangle in the active scene;
`get_background()` retrieves it. Missing directories or directories without recognized maps raise an error. Clearing
the scene clears the registration; a deleted or unlinked background cannot be retrieved. Registration is
scene-specific, and registering another background replaces the active reference but does not delete the old object.
Call `object.inherit_textures_from(get_background())` to apply the current maps to an object and its descendants.
This is an explicit snapshot, not a live subscription to later background changes. The default demo applies it to
its text and curves; creating a primitive elsewhere does not implicitly apply textures.
Materials with the same texture maps and settings share a shader node group, while keeping their own color and
opacity. Editing a shared node group in Blender affects every material using it.

For ink over paper, height-based reveal is opt-in:

```python
text.inherit_textures_from(get_background(), height_reveal=(0.1, 0.9), ink_coverage=(0.2, 1.0))
text.set_material_properties(specular_ior_level=0.5)
```

`height_reveal` is an ordered pair of percentiles from 0 to 1, estimated from uniformly sampled, non-color
height-map pixels. The two `ink_coverage` values are the ink opacities below and above those thresholds;
coverage varies linearly with height between them. They default to `(0, 1)` and may be reversed. Equal
percentiles produce a hard step, with the upper coverage at the threshold. A missing height map, invalid values,
or distinct percentiles that resolve to the same sampled height raise `ValueError`. A custom link to the
material's Alpha input is also rejected rather than overwritten. Coverage multiplies the object's opacity,
so fades still work. Revealed areas show whatever is behind the object, normally the paper;
this is an opacity effect, not a physical ink-absorption simulation. Percentiles describe the whole texture,
not necessarily the part covered by a particular glyph; filtering also affects the apparent result. The sample
is cached per file and file modification metadata. Reapply textures after changing the file. Unsaved Blender
image edits must be saved or reloaded before applying height reveal. Specular response is independent of reveal; a linked
roughness map overrides a material's scalar roughness setting.

`GlyphGroup.from_tex_string(text, font_size=...)` asks LaTeX to typeset at the given base font size in TeX points,
defaulting to the profile's body size. LaTeX controls font selection, spacing, math styles, and inline size commands.
Standard named commands such as `\large` use the document class's predefined sizes; they are not necessarily
relative to the requested base size.
The profile then converts all SVG geometry and positions using the same fixed scale: 0.08 scene units per TeX point.
Thus 10 pt corresponds to a nominal 0.8 scene units, but visible glyph heights depend on the font and character.
For example:

```python
from anima.latex.glyph_group import GlyphGroup
from anima.scene.state import get_profile

profile = get_profile()

body = GlyphGroup.from_tex_string(r"$E = mc^2$")
label = GlyphGroup.from_tex_string("Radius", font_size=profile.label_font_size)
title = GlyphGroup.from_tex_string("Geometry", font_size=profile.title_font_size, with_borders=True)
custom = GlyphGroup.from_tex_string(r"Text {\large larger text}", font_size=12)
```

For custom packages, macros, or fonts, pass a reusable preamble-only `TeXDocument` as `tex_template`.
Start with `set_defaults()` to retain Anima's standalone document and default packages, then customize it:

```python
from anima.latex.tex_document import TeXDocument

template = (
    TeXDocument()
    .set_defaults()
    .add_package("mathtools")
    .add_new_command("half", r"\frac{#1}{2}")
    .set_main_font("Latin Modern Roman")
)
formula = GlyphGroup.from_tex_string(r"$\half{x}$", tex_template=template)
```

Each call copies the template before adding its body, so it can be reused. Templates with existing body content are
rejected. Templates must work with LuaLaTeX in DVI mode and dvisvgm; other compilers are not configurable.
Character labels depend on font metadata supplied by dvisvgm and may be unavailable for some fonts or expressions.
Packages, macros, and raw preamble entries are emitted in the order they are added. Adding the same package or macro
twice through the corresponding method raises `ValueError`; raw preamble entries are not checked for duplicates.
`set_main_font()` replaces its previous font and size declarations in place. The requested `font_size` on
`from_tex_string()` sets the size of the rendered body independently of the template's default font size.

For named parts, supply ordered TeX fragments to `from_tex_parts()` and retrieve a non-owning selection:

```python
equation = GlyphGroup.from_tex_parts({"left": r"$a^2+b^2", "equals": "=", "right": r"c^2$"})
left = equation.part("left")
print(left.text)
for glyph in left:
    print(glyph.name)
```

Fragments are concatenated without separators and typeset together. Each fragment must have balanced braces and
must not end with a control sequence; boundaries cannot occur inside TeX arguments, comments, verbatim content, or
macro definitions. A fragment that produces no glyphs has an empty selection. Selections are read-only snapshots of
glyph references, not groups: they do not reparent glyphs and retain their references if the group is later modified.
Fraction rules are included in selections but contribute no text.

Style a selection without affecting other glyphs, or pass it to `Stagger` to animate just those glyphs:

```python
from anima.animation.effects import Fade, Stagger

left.set_color("#c0392b").set_opacity(0.7)
reveal = Stagger(equation, children=equation.part("right"), lag_ratio=0.5, child_effect=Fade)
```

Styling also applies to glyph borders and is a no-op for empty selections. `Fade` animates opacity from 0 to 1,
replacing any previously set opacity on its selected glyphs.

Part mapping uses LuaLaTeX node attributes and post-shaping SVG markers, preserving kerning across boundaries.
`TeXPartMappingError` from `anima.latex.tex_doc_processor` is raised when a reliable mapping cannot be established,
including ligatures spanning parts, HarfBuzz-rendered fonts, unsupported SVG shapes, or multiple pages. Custom TeX
that changes syntax or interferes with the internal attribute and shipout hooks is not supported. Use
`from_tex_string()` for unrestricted TeX without part mapping.

TeX can arrange lines within a single glyph group: use `aligned` or `array` for math, and a bounded `\parbox`
for paragraph wrapping. For example:

```python
paragraph = GlyphGroup.from_tex_string(r"\parbox{3cm}{Alpha beta gamma delta epsilon zeta eta theta.}")
equations = GlyphGroup.from_tex_string(r"$\begin{aligned}a&=b\\c&=d\end{aligned}$")
```

`\parbox` widths are TeX dimensions, not scene units; TeX controls line breaks and may report overfull boxes.
Semantic parts must still respect the fragment boundary rules above.

Position one object relative to another without parenting either object:

```python
proof.next_to(statement, direction="down", gap=0.5, align="left")
# Equivalent short forms:
proof.next_to(statement, direction="D", gap=0.5, align="L")
```

`next_to` moves only the target immediately. Directions are `"right"`, `"left"`, `"up"`, and `"down"`; the default
is `"right"`. The gap between measured bounds defaults to 0.5 scene units. Cross-axis alignment defaults to `"origin"`;
use `"center"`, `"top"`, or `"bottom"` for horizontal placement, or `"center"`, `"left"`, or `"right"` for vertical
placement. The relationship is not retained: call `next_to` again after the reference or its geometry changes.

To arrange independently animatable scene objects together, use a non-owning `Layout`:

```python
from anima.layout import Layout

rows = Layout.grid([[label, equation], [other_label, other_equation]], column_gap=0.8, row_gap=0.5)
page = Layout([title, rows]).tile(direction="down", gap=0.5, align="left")
page.place_in_safe_area(anchor="top_left")
```

`tile` supports the same directions, gaps, and cross-axis alignments as `next_to`, but defaults to `"down"`.
Grid columns and rows are sized to their contents; `align_x` defaults to `"left"` and `align_y` to `"origin"`.
Horizontal alignment also supports `"right"`, `"center"`, and `"origin"`; vertical alignment supports `"top"`,
`"bottom"`, `"center"`, and `"origin"`. Origins are not necessarily text baselines. Layouts can be nested and never
reparent their objects. Placement is explicit: call `place` or `place_in_safe_area` again after changing content or
geometry.

`place(at=(x, y), anchor="center", bounds=(left, bottom, right, top))` aligns the chosen point on the layout's
measured bounds with `at` in the common parent frame; omit `bounds` for an unbounded arrangement. Anchors are
`"center"`, `"left"`, `"right"`, `"top"`, `"bottom"`, `"top_left"`, `"top_right"`, `"bottom_left"`, and
`"bottom_right"`. The default anchor is `"top_left"`. `place_in_safe_area(anchor=...)` aligns the same anchor of the
layout and the safe rectangle. It is for root-level objects, uses the active profile's centered frame, and raises if
the content does not fit rather than scaling it. It assumes the profile camera's default framing.

Direction, alignment, and anchor names are case-insensitive. Short forms can be used without imports: `"R"`, `"L"`,
`"U"`, and `"D"` for directions; `"L"`, `"R"`, `"T"`, `"B"`, and `"C"` for edge or center alignment; and `"TL"`,
`"TR"`, `"BL"`, `"BR"`, `"L"`, `"R"`, `"T"`, `"B"`, and `"C"` for anchors. `"origin"` has no short form.

Both `Layout` and `next_to` measure conservative axis-aligned bounds of mesh and curve geometry, including hidden
objects, in the common parent frame. They do not measure TeX whitespace or paragraph-box width. Objects must share a
parent; empty geometry, unsupported object types, constraints, modifiers other than curve containment, and non-identity
parent inverses on arranged objects are rejected. Layout does not wrap text or reflow automatically.

Glyphs are border-free by default. Set `with_borders=True` on `GlyphGroup.from_tex_string()` when the outline is
needed for display or `glyph_write_on()`. Each glyph border uses one shared material, so styling any one of its
curves styles the whole border. Segments adjoining acute interior corners are clipped to the filled body, including
around holes and while the body is hidden during a reveal. Other inward-biased segments are not clipped and can extend
slightly beyond the body's flattened mesh approximation; use a finer `MeshQuality` when that difference is visible.
Curve widths must be thin relative to the smallest features of the body; containment does not support borders that
reach an unrelated opposite edge.

Other planar shapes can associate a `CurveLoop` with a filled `Mesh` using
`contain_curve_loop(boundary, body)` from `anima.primitives.curve_containment`. Its acute corners are constrained
while width, bias, and reveal remain adjustable. Inward-biased segments without acute corners skip clipping; other
bias values, unclassifiable loops, joints, and endcaps retain clipping. The loop and body must describe the same
planar region, and widths must be thin relative to its smallest features. Standalone loops are not clipped until
associated with a body; use
`remove_curve_containment(boundary)` to remove an existing association.

For a staggered write-on across a whole group, use the standalone effect builder. It returns a `Stagger` effect;
pass that effect to an `Enter` or `Exit` action as usual. Bordered glyphs use the per-glyph `glyph_write_on()`
recipe, while borderless glyph bodies fade in over their staggered windows. No borders are created implicitly.

```python
from anima.latex.glyph_group import glyph_group_write_on

reveal = glyph_group_write_on(title, lag_ratio=0.3)
```

Generated TeX output is cached across builds under the platform's user cache directory. The cache key uses the
complete generated TeX document and Anima's TeX pipeline format; it stores the outline and text SVGs together.
It does not fingerprint installed TeX packages, fonts, external files referenced by TeX, or tool versions. Clear
the cache after changing those dependencies with `clear_tex_cache()` from
`anima.latex.tex_document_processor`, or set `ANIMA_DISABLE_TEX_CACHE=1` to disable caching. Set
`ANIMA_TEX_CACHE_DIR` to choose another cache directory. A cache hit skips TeX execution, so TeX-side effects
occur only on cache misses. Successful compiler/converter output is replayed on hits, but failures are never
cached. Time-dependent or otherwise non-deterministic TeX expressions can return previously cached output;
disable caching for those expressions. The cache is bounded to 256 MiB or 512 entries and evicts older entries;
an individual entry larger than 16 MiB is not stored.

```python
from anima.latex.tex_document_processor import clear_tex_cache

clear_tex_cache()
```

To use a different profile, call `set_profile(profile)` from `anima.scene.state` once for the active Blender scene,
before obtaining render settings or building the scene. The background, camera, lighting, text, render configuration,
and default lesson frame rate then use that scene's profile. An unconfigured scene uses `FRAME_16X9_V1`; the selection
persists when objects are cleared, across hot reloads, and when the Blender file is saved. `reset_profile()` restores
the default. Changing the profile does not update objects or render settings already created, so rebuild the scene
after a change. Individual text can still override its base `font_size` without changing the fixed conversion.

```python
from dataclasses import replace

from anima.scene.profile import FRAME_16X9_V1
from anima.scene.state import set_profile

set_profile(replace(FRAME_16X9_V1, name="my-series-v1", body_font_size=12))
```

The former per-call profile arguments on scene helpers and `from_tex_string` have been removed; configure the scene
before calling them instead.

**Migration:** `em_size` has been removed. Replace `em_size=0.8`, `0.6`, or `1.2` with the body, label, or title
font size respectively; the default profile maps these to 10, 7.5, and 15 TeX points. Unlike the old post-typesetting
scale, changing the base size now lets LaTeX select fonts and lay out math at that size, so output may differ.
Older compositions using raw dvisvgm coordinates need a profile with `tex_point_size=72 / 72.27` to reproduce that
coordinate mapping; review their font sizes and layout when migrating.

For normal lessons, leave the camera and paper fixed and transform foreground content to zoom it. To zoom the
physical sheet instead, change or animate the camera's `ortho_scale` after configuring it: the world-mapped paper
grain zooms with the content. Ensure the paper covers the complete camera path, especially when zooming out, and
choose whether foreground stroke widths and labels should scale. Changing aspect ratio needs a separate framing or
recomposition policy; the default profile rejects mismatched output dimensions.

### Calibration scene

The calibration scene includes the safe-area outline, typography at three font sizes, fractions and scripts, stroke
widths, and colors on the textured paper. Set `ANIMA_TEXTURE_DIR` to the directory containing the paper maps; if
unset, the demo uses `~/Downloads/Other_Paper_vmcmfh1n_8K_surface_ms`. For example:

```bash
make render-frame SCRIPT=scripts/calibrate_dimensions.py FRAME=1 PREVIEW=1
make render-frame SCRIPT=scripts/calibrate_dimensions.py FRAME=1
```

The first renders a 1080p EEVEE preview and the second a 4K Cycles still using the GPU by default. Pass `DEVICE=CPU`
to select the CPU for Cycles. Check the actual final render and encoded
video at delivery size and on a small display: paper visibility, fine strokes, superscripts and fraction bars also
depend on texture filtering, lighting, denoising, downsampling and compression. The explicitly selected real-TeX
integration test can be run with `uv run pytest -o addopts= tests/visual_tests/test_dimensions.py` when LuaLaTeX, dvisvgm and
the configured fonts are installed.

## Curve width profiles

Curves can have independent opacity and bump-height profiles across their width:

```python
import math

curve.set_width_profile(
    opacity=lambda u: u,
    height=lambda u: 0.02 * math.sin(math.pi * u),
    samples=256,
)
curve.clear_width_profile()
```

`u` runs from the left edge (0) to the right edge (1), looking along the curve. Width and bias do not change this
normalized coordinate. Functions are sampled uniformly and linearly interpolated; increase `samples` for fine
detail. Opacity must be finite and in [0, 1], and multiplies both object opacity and texture-based ink coverage.
Height is a finite signed value in scene units, used for bump shading rather than geometric displacement. The bump
composes with existing paper texture normals. `Fade` continues to control the overall opacity.

Profiles propagate to chains, joints, dashes, and endcaps. Endcaps use the curve's width to project the profile
across their local width; shapes wider than the curve use the nearest edge value outside that width. Existing
custom Alpha or Normal shader links cannot be replaced. Curves sharing a material share its profile, and their
existing endcaps follow changes and removal. Copied curves and their endcaps remain independent of the original.
The profile is stored in a packed floating-point image so it is retained in saved Blender scenes.
Endcaps with separate materials use a dedicated UV layer; an endcap sharing its curve's material uses and
overwrites its `UVMap` layer.

To render a gallery with Cycles on the GPU:

```bash
uv run python -m tests.visual_tests.test_curve_profiles out/curve_profiles.png
```

### Approximate boundary bleed

Apply an opacity fade to a closed curve boundary in place:

```python
from anima.primitives.curve_bleed import apply_bleed

apply_bleed(boundary, width=0.1, bias=0.99)
boundary.layer = -1
```

The filled interior must be to the left of each contour: outer contours are counterclockwise and holes
clockwise in Blender coordinates. For glyphs, create them with `with_border=True` and apply the function to
each loop in `glyph.border.subpaths`. Contours with the opposite winding must be reversed before use.
Use separate loops for bleed if the contained glyph border must also remain visible. Style the boundary to match the
fill. Winding and planarity are not checked.

`width` is the outward fade distance in boundary-local units. `bias` is configurable in (-1, 1] and defaults
to 0.99, giving a small inward overlap; 0 gives equal inward and outward widths, and 1 gives no inward
overlap. The total curve width is `2 * width / (1 + bias)`. Opacity is constant over the interior portion
and fades linearly to 0 over the outward distance, multiplied by material opacity and texture coverage.
Scaling can change the world-space width.

This replaces the loop's width, bias, and width profile, removes any curve containment, and disables shadow casting on its curve parts and
endcaps. The loop retains its parent, transforms, and reveal behavior. Profile changes affect all objects
sharing its materials; loops sharing a material should use the same bias and be styled consistently. Place the boundary below the
body and any background on a still lower layer to avoid coplanar overlap. The inward overlap can hide small
discrepancies between the boundary and fill but cannot fix every mismatch. Separate curve segments can leave
gaps at corners or overlap and darken; this is not a nearest-distance effect.

To render a glyph and polygon comparison with Cycles on the GPU:

```bash
uv run python -m tests.visual_tests.test_curve_bleed out/curve_bleed.png
```

### Approximate boundary emboss

Apply an inward bump profile to any closed boundary in place:

```python
from anima.primitives.curve_emboss import apply_emboss

apply_emboss(boundary, width=0.1, height=lambda t: -0.03 * t * t * (3 - 2 * t))
boundary.layer = 1
```

The interior must lie to the left of the contour: outer contours are counterclockwise and holes clockwise in
Blender coordinates. For a glyph created with `with_border=True`, apply the function to each loop in
`glyph.border.subpaths`. Winding and planarity are not checked.

`width` is the inward band width in boundary-local units. The function sets the curve width to `width` and
its bias to -1. `height(t)` gives a signed bump height in scene units, with `t=0` at the boundary and `t=1`
at the inner edge. The example uses a smooth recessed profile; change its sign for a raised appearance.
The profile is sampled at 256 points. For a seamless transition, use a height of zero at the boundary and
smooth slopes at both edges.

Use independent materials for the band, fill, and background, with matching surface colors and texture
settings. Shared materials also share the profile, so do not share the band's material with the fill or
background. Place the band above the fill and the fill above the background; disable cast shadows on the
fill if its small layer offset produces artifacts. The function replaces the loop's width, bias, and width
profile and disables cast shadows on its curve parts and endcaps. It preserves the loop's parent, transforms,
and reveal behavior. Corners can have gaps or overlaps, and mismatched fill and boundary geometry can show
seams. Bump shading does not displace the geometry: the flat interior is only *visually* at constant depth.

To render a textured glyph and polygon comparison, with and without round joints, using Cycles on the GPU:
Glyph borders normally omit joints; the gallery builds separate jointed loops from the same outline.

```bash
uv run python -m tests.visual_tests.test_curve_emboss out/curve_emboss.png
uv run python -m tests.visual_tests.test_curve_emboss out/curve_emboss_half.png --width 0.09
uv run python -m tests.visual_tests.test_curve_emboss out/curve_emboss_quarter.png --width 0.045
```

## Logging

Anima includes a built-in logging system powered by [loguru](https://loguru.readthedocs.io/) that provides structured, colorized output for debugging and monitoring.

### Configuration

The logger can be configured using environment variables:

- `ANIMA_LOG_LEVEL`: Set the logging level (default: `DEBUG`)
  - Options: `TRACE`, `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`
- `ANIMA_LOG_SHOW_FUNCTION`: Show function names in logs (default: `0`)
  - Set to `1` to enable
- `ANIMA_LOG_SHOW_PROCESS`: Show process and thread IDs (default: `0`)
  - Set to `1` to enable

### Usage

Import and use the logger in your code:

```python
from anima.diagnostics import logger, format_output

# Basic logging examples
logger.trace("This is a trace message")
logger.info("Animation started")
logger.debug("Processing curve data")
logger.warning("Texture not found, using default")
logger.error("Failed to load mesh")

# Format output with title
output = format_output("Render Settings", "Resolution: 1920x1080\nSamples: 128")
logger.info(output)
```

To configure logging behavior, set the environment variables before running Anima.

On **Linux/macOS**:

```bash
export ANIMA_LOG_LEVEL=INFO
export ANIMA_LOG_SHOW_FUNCTION=1
make run
```

Alternatively, set them immediately before the run command:

```bash
ANIMA_LOG_LEVEL=INFO ANIMA_LOG_SHOW_FUNCTION=1 make run
```

## Animating objects with effects

An `Effect` maps a progress value to changes in geometry, material, transforms, or other state. Objects do not choose
default effects; actions require the user to select an effect explicitly. Effects can be composed with `Together`,
`Stagger`, and `Phase`. The action owns the duration and F-curve, while the effect defines what happens as progress
changes.

Specify durations and elapsed times as numbers of seconds (including fractional seconds), or keep using clock strings
or `timedelta` values when they are more readable.

```python
from anima.animation.action import Enter, Exit, FCurvePreset
from anima.animation.effects import Draw, Fade, Scale, Stagger, Together
from anima.animation.scheduler import Scheduler

scheduler = Scheduler()
effect = Together(group, [Fade(group), Scale(group, from_scale=0.5)])
enter = scheduler.add(
    effect,
    4,
    preset=FCurvePreset.EASE_IN_OUT,
)
# Starts at 00:00; returns the Action so its F-curve can be edited.
scheduler.wait(2)
scheduler.add_action(Exit(Together(group, [Fade(group), Scale(group)]), 1))  # starts at 00:06

# Run in parallel: either as one group, or by starting with the previous placement.
# The cursor moves to whichever placement ends last.
scheduler.add_actions(
    Enter(Draw(a), 1),
    Enter(Stagger(b, lag_ratio=0.3, child_effect=Draw), 2),
)
scheduler.add_action(Enter(Draw(c), 3), with_previous=True)
print(scheduler.end_time)  # 00:10

# A reusable, explicit recipe is provided for glyph write-on animation.
from anima.latex.glyph import glyph_write_on

glyph_effect = glyph_write_on(glyph)
scheduler.add_action(Enter(glyph_effect, "00:02"))

# The underlying F-curve is available for further editing in Python or Blender.
fcurve = enter.track.fcurve
```

Custom behaviour uses the same mechanism. A callback is a function of progress `u` (0 to 1, eased) and/or the elapsed
time `t` (a `timedelta` since the outer action started) over a window. Compositions remap `u` for their child windows
but preserve `t`. It runs only while the window is active, plus once on each side so the state is correct when scrubbing,
and is placed at the cursor like any action. It works directly or as a decorator, and
`add_callback(..., with_previous=True)` runs it alongside the previous placement.

```python
@scheduler.add_callback(duration=2)
def draw(u):
    curve.param_1 = u
```

### Morphing curves

`CurveMorph` creates an independent result curve and animates a certified polyline morph:

```python
from anima.animation.curve_morph import CurveMorph
from anima.animation.scheduler import Scheduler
from anima.primitives.bezier_curve import BezierCurve
from anima.primitives.lines import Segment

source = BezierCurve((0, 0), (4, 0), control_pts=[(1, 2), (3, 2)])
destination = Segment((0, 0), (4, 0))
morph = CurveMorph(source, destination)
source.hide()
destination.hide()
Scheduler().add(morph, 3)
```

Inputs are snapshotted in world XY coordinates. Supported inputs are open Bézier-backed curves and compatible chains
without joints, or two `CurveLoop` objects without joints. A loop is checked for simplicity; `CurveLoop` construction
alone checks closure, not simplicity. Open-to-closed morphs, attachments, partial reveals, textured, width-profiled,
animated or custom materials, and other special geometry are rejected. Source chains must use the same material, width
and bias throughout; the source's planar transform must have uniform scale. The result copies its supported solid source
material independently.

For two loops, the result is an independent `CurveLoop`. The morph matches winding and tries destination seams at
vertices and at projected positions inside edges, ranking direct motions by integrated squared point displacement.
The finite seam search does not guarantee minimum displacement or eliminate all apparent rotation. Correspondence
uses equal parameter intervals for the input edges rather than arc length, so it can also depend on tessellation.
Winding or seam matching does not change the inputs.

If no direct motion can be certified, the fallback uses a restricted contraction-and-lifting construction for paths and
cycles, independently certifying each linear step. For loops it tries vertex seams. It keeps matching open endpoints
fixed. Each step is eased to a stop before the next, so a multi-step motion may pause and can pass through very narrow
configurations.

The fallback only tries vertices whose removal is valid in both drawings, using finitely many candidate positions; it
does not implement the full preprocessing or generality of the planar graph morphing algorithm of
[Angelini et al.](https://arxiv.org/abs/1402.4364). A valid pair can therefore still be rejected even when a safe route
exists. Searching and certifying routes can be costly, especially for finely sampled curves.

The `max_turning_angle` argument (radians, default 2 degrees) controls input flattening. This is not a distance or
screen-space error bound. The mathematical polyline motion is checked over the entire progress interval, but sampling
can miss input features and Blender's floating-point rendering or a thick stroke may differ from that centreline. An
invalid, unsupported or inconclusive case raises an error instead of animating an uncertified motion. The guarantee
does not prevent visible overlap of thick strokes, especially during narrow contractions.

Positioning the inputs differently before creating a morph makes the result travel between their world-space positions
while its shape changes. For an animated visual comparison of filled leaf-to-heart and circle-to-square regions and
an open landscape-to-city curve, select `test_curve_morph_examples` in `src/anima/main.py` and run `make run`, or render an MP4 preview with
`make render PREVIEW=1 OUTPUT=out/curve-morphs.mp4`. Scene preparation can take time because it certifies the sampled
curves.

The experimental `fit_curve` utility in `anima.animation.smooth_curve_fit` snapshots supported open Bézier curves,
chains and closed loops in world XY coordinates. It fits C2 cubic spans, preserves corners and open endpoints exactly,
and certifies a pointwise error bound with rational arithmetic. The default `1/768` world-unit tolerance corresponds
to 0.25 pixels at the standard 4K camera scale, before later transforms. `corner_indices` identifies preserved corners;
a closed curve with corners is cyclically reordered to begin at one. Join directions within approximately 0.00057
degrees are treated as smooth. Returned control points and the squared error bound are rational. This is only an
endpoint-fitting prototype: it does not certify simplicity or regularity, morph curves, or include Blender rounding
or rasterisation in its bound. Unsupported inputs or inconclusive fits raise an error.

The independent experimental `certify_spline_motion` utility in `anima.utils.spline_motion` checks matched open or
closed cubic components over the entire linear control-point motion. It proves regularity and absence of
self-intersections and inter-component contacts, including between holes. Inputs must already have matching component
order, segment counts and open/closed status; it does not find correspondence or verify which components are holes.
The certificate does not establish curvature continuity or include Blender rounding. Conservative subdivision and
finite work limits mean it can reject safe motions; it does not modify existing morph behaviour.

The experimental `correspond_splines` utility in `anima.utils.spline_correspondence` prepares a pair of fitted open
curves or closed loops for that certificate. It preserves open endpoint order, aligns closed winding and searches
destination segment seams. Corners are matched in order, and unmatched corners can appear or disappear. Exact
subdivision preserves each fitted shape and its error bound. Returned `parameter_stops` record the shared,
potentially non-uniform parameterisation needed to preserve smoothness across segment joins; joins not marked as
corners must be C2. Seam and corner matching use finite heuristics, not an optimality guarantee; correspondence alone
does not certify the motion.

For an opt-in prototype, use `SmoothCurveMorph` from `anima.animation.smooth_curve_morph` for open curves or loops,
or `SmoothRegionMorph` from `anima.animation.smooth_region_morph` for filled regions with persistent holes. Like their
existing counterparts, the effects expose an independent `target`; the region effect also exposes `region`.
They fit and match the inputs, certify the direct cubic motion, and render a fixed tessellation. The region outline and
fill use the same rounded vertices, and the rounded mesh is triangulated and validated before each update.

The default `tolerance=1/768` world units splits the error budget equally between endpoint fitting and tessellation:
their combined endpoint bound is 0.25 pixels at the standard 4K camera scale. The default output turning bound is
2 degrees at smooth joins; corners are preserved. Bounds exclude Blender rounding, rendering and later transforms.
Curves and meshes are checked after rounding at each evaluated progress value, not continuously between evaluations.
Direct correspondence is heuristic, and unsupported or inconclusive motions raise an error rather than use an
uncertified fallback. The checks do not prevent overlap of thick strokes. Fitting and mesh validation can be expensive.

`SmoothRegionMorph` requires matching outline and fill styles and the same number of holes. Set
`input_max_turning_angle` to the angle used to construct the input fills, and use `hole_mapping` if automatic hole
matching is ambiguous. Input mesh validation uses sampled outlines and may miss features between samples. To compare
the existing and experimental smooth-hole morphs side by side, select `test_smooth_region_morph_comparison` in
`src/anima/main.py`. Fitting bounds geometric error but does not prove the fitted and original inputs have identical
topology.

### Morphing filled regions

`RegionMorph` accepts existing outline/mesh pairs and creates an independent result:

```python
from anima.animation.region_morph import RegionMorph
from anima.primitives.region import FilledRegion

source = FilledRegion(source_outline, source_fill, holes=(source_hole,))
destination = FilledRegion(destination_outline, destination_fill, holes=(destination_hole,))
effect = RegionMorph(source, destination)
result_outline = effect.region.boundary
result_holes = effect.region.holes
result_fill = effect.region.fill
scheduler.add(effect, duration=4)
```

Each contour must be a supported simple `CurveLoop`. Each planar `Mesh` must cover one connected domain bounded
by the outer contour and its strictly interior, disjoint, non-nested holes. Both regions must have the same number
of holes; births, deaths and disconnected components are not supported. Collinear boundary subdivisions are allowed.
The mesh may have a constant world-Z offset; its world-XY boundaries must match the outlines after Blender rounding.
Sampling uses the same `max_turning_angle` in radians as `CurveMorph`, so independently sampled fills may not match.
Static glyph construction currently uses floating-point contour nesting; glyph morphing will need to validate
nesting and boundary separation with the same exact-predicate policy as region morphing, rejecting ambiguous cases.

By default holes are matched by minimising the total squared distance between their bounding-box centres, measured
relative to their outer contour's bounding-box centre. Exact ties are rejected; specify `hole_mapping=(1, 0)` to
pair source hole 0 with destination hole 1, and source hole 1 with destination hole 0. The mapping must be a
permutation of destination indices. Position cannot establish semantic identity; supply a mapping when needed.
Automatic matching considers all permutations and can be expensive for many holes.

All contours in both regions must have matching widths, biases and solid material properties, and the regions matching
solid fill materials. Animated, textured or custom-node materials and fill modifiers or shape keys are unsupported.
No style interpolation is performed. Inputs and their hierarchy are unchanged; `effect.target` is the group containing
the independent contours and fill.

All sampled contour routes are continuously certified for simplicity and mutual separation; initially valid nesting
is therefore preserved. The independently chosen routes are synchronised and can be rejected even when another safe
coordinated route exists. At each evaluated progress value, the fill is retriangulated and its planar connectivity,
boundaries and faces validated using exact predicates. If the default triangulator fails validation for a holed
region, Blender's triangulator is tried and its output is validated too. Both can fail on valid inputs.
Blender's coordinate rounding can make an intermediate contour degenerate; such an evaluation raises before updating
the result. There is no guarantee that every progress value is renderable, and validation may be expensive for refined
outlines. The default visual example in `src/anima/main.py` animates two persistent holes.

The result group contains a separate mesh named after the morph with a `_fill` suffix. Select that mesh in the Blender
Outliner and press Tab to inspect its triangles. The mesh is rebuilt as the animation is evaluated; exit Edit Mode
before changing frames, and do not expect manual mesh edits to persist when the morph updates.

The scheduler samples each F-curve at the incoming frame before Blender evaluates properties, so changes appear in
renders. `KeyframedProperty` is the low-level, frame-based building block exposing the driver Empty, F-curve, and
custom-property value; additional keyframes can be inserted with `track.add_keyframe(...)`. `Scheduler().reset()` clears
the schedule and cursor.
An RGBA color's alpha is the material opacity; use RGB when changing color without changing opacity.
See `tests/visual_tests/test_reveals.py` and `tests/animation/test_effect.py` for examples.

## Status

This project is a work in progress. Usage instructions and examples will be sporadically added as development progresses.

---
