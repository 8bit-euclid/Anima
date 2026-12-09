"""PBR texture maps for materials, projected from shared world-space XY coordinates.

Every texture is sampled at the world XY position of the shaded point (divided by the texture's physical
size), so any object lying over a textured surface sees exactly the pixels beneath it, regardless of its own
UVs, and keeps doing so while it moves or animates. This assumes the textured surface lies in the XY plane.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, fields
from functools import cache, lru_cache
from pathlib import Path
from typing import Literal, TypedDict, cast

import bpy
import numpy as np

from anima.materials.material import RGBA, to_rgba

AlbedoMode = Literal["replace", "multiply", "modulate", "ignore"]
TextureOption = str | float | bool | tuple[float, float] | None


class _TextureBuildOptions(TypedDict):
    albedo_mode: AlbedoMode
    albedo_strength: float
    mottling_strength: float
    ao_strength: float
    use_ao: bool
    use_transmission: bool
    bump_strength: float
    bump_distance: float
    normal_strength: float
    height_reveal: tuple[float, float] | None
    ink_coverage: tuple[float, float]


_MEAN_SAMPLE_SIZE = 64  # Side length of the downscaled copy used to estimate the albedo mean.
_HEIGHT_SAMPLE_COUNT = 262_144

NODE_PREFIX = "anima_texture_"
NATIVE_COLOR_NODE = NODE_PREFIX + "native_color"
TEXTURE_GROUP_NODE = NODE_PREFIX + "group"
_GROUP_VERSION = 2

# Filename suffixes (case-insensitive, without extension) recognised by TextureSet.from_directory().
_SUFFIXES = {
    "albedo": ("albedo", "diffuse", "basecolor", "base_color", "color"),
    "roughness": ("roughness",),
    "normal": ("normal",),
    "height": ("displacement", "height", "bump"),
    "ao": ("ao", "ambientocclusion"),
    "transmission": ("transmission", "translucency"),
    "metallic": ("metallic", "metalness"),
}
_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".exr")


@dataclass
class TextureSet:
    """A collection of PBR texture map files and their physical size.

    Attributes:
        albedo: Diffuse/base color map (sRGB).
        roughness: Roughness map.
        normal: Tangent-space normal map (OpenGL convention).
        height: Height/displacement map.
        ao: Ambient occlusion map.
        transmission: Transmission map.
        metallic: Metallic map.
        physical_size: Scene-unit extent covered by one tile of the textures (width, height).
    """

    albedo: Path | None = None
    roughness: Path | None = None
    normal: Path | None = None
    height: Path | None = None
    ao: Path | None = None
    transmission: Path | None = None
    metallic: Path | None = None
    physical_size: tuple[float, float] = (1.0, 1.0)

    @classmethod
    def from_directory(
        cls,
        directory: str | Path,
        *,
        physical_size: float | tuple[float, float] = 1.0,
        prefer_exr_height: bool = False,
    ) -> TextureSet:
        """Detect texture maps in a directory from their filename suffixes (e.g. `*_Albedo.jpg`).

        Args:
            directory: The folder containing the maps.
            physical_size: Scene-unit size of one texture tile; a single number means a square tile.
            prefer_exr_height: Prefer a float `.exr` height map over an 8-bit one when both exist.

        Raises:
            FileNotFoundError: If the directory doesn't exist.

        Returns:
            The detected texture set. Maps that aren't found are left as None.
        """
        directory = Path(directory).expanduser()
        if not directory.is_dir():
            raise FileNotFoundError(f"Texture directory not found: {directory}")
        size = (physical_size, physical_size) if isinstance(physical_size, int | float) else physical_size

        found: dict[str, Path] = {}
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() not in _IMAGE_EXTENSIONS:
                continue
            stem = path.stem.lower()
            for key, suffixes in _SUFFIXES.items():
                if not any(stem.endswith("_" + s) or stem == s for s in suffixes):
                    continue
                is_exr = path.suffix.lower() == ".exr"
                if key not in found or (key == "height" and is_exr == prefer_exr_height):
                    found[key] = path
                break
        return cls(**found, physical_size=size)

    def maps(self) -> dict[str, Path]:
        """Return the maps that are set, keyed by field name."""
        return {
            f.name: getattr(self, f.name) for f in fields(self) if f.name != "physical_size" and getattr(self, f.name)
        }


@dataclass(frozen=True)
class _PreparedTextureSet:
    textures: TextureSet
    used_maps: tuple[tuple[str, str], ...]
    options: tuple[tuple[str, TextureOption], ...]
    signature: str
    name: str


@dataclass
class _TextureApplication:
    prepared: _PreparedTextureSet | None = None


_CURRENT_TEXTURE_APPLICATION: ContextVar[_TextureApplication | None] = ContextVar(
    "anima_texture_application", default=None
)


@contextmanager
def _texture_application() -> Generator[None, None, None]:
    """Share prepared texture data through one synchronous recursive application."""
    if _CURRENT_TEXTURE_APPLICATION.get() is not None:
        yield
        return

    token = _CURRENT_TEXTURE_APPLICATION.set(_TextureApplication())
    try:
        yield
    finally:
        _CURRENT_TEXTURE_APPLICATION.reset(token)


def apply_texture_set(
    mat: bpy.types.Material,
    textures: TextureSet,
    *,
    albedo_mode: AlbedoMode = "replace",
    albedo_strength: float = 1.0,
    mottling_strength: float = 1.0,
    ao_strength: float = 1.0,
    use_ao: bool = True,
    use_transmission: bool = False,
    bump_strength: float = 0.2,
    bump_distance: float = 0.01,
    normal_strength: float = 1.0,
    height_reveal: tuple[float, float] | None = None,
    ink_coverage: tuple[float, float] = (0.0, 1.0),
) -> None:
    """Apply a shared texture node group to a material, replacing any earlier texture graph.

    Args:
        mat: The material to texture.
        textures: The texture maps to apply.
        albedo_mode: "replace" drives Base Color from the albedo map. "multiply" multiplies the material's own
            color by the luminance of the albedo map, preserving its hue. "modulate" multiplies the material's own
            color by the albedo luminance divided by its mean, so only the local variation (mottling, fibres)
            is applied and the overall color is unchanged. "ignore" leaves Base Color alone.
            The AO map, if used, is multiplied in for "replace" and "multiply"; for "modulate" it is normalised
            by its mean in the same way, so it adds only local shading without darkening overall.
        albedo_strength: Blend factor (0-1) of the albedo luminance for "multiply".
        mottling_strength: How much of the albedo's variation "modulate" applies; 0 is the same as "ignore" and
            1 is the full variation. Values above 1 exaggerate it.
        ao_strength: How much of the AO map's variation "modulate" applies; 0 ignores AO, 1 is the full variation.
        use_ao: Multiply the AO map into the base color.
        use_transmission: Drive Transmission Weight from the transmission map.
        bump_strength: Strength of the height-map bump.
        bump_distance: Distance (scene units) a full-intensity height value represents for bump shading.
        normal_strength: Strength of the normal map.
        height_reveal: Optional ordered pair of height-map percentiles in [0, 1]. Below the first threshold,
            ink coverage is the first `ink_coverage` value; above the second, it is the second value.
            Between distinct thresholds, coverage varies linearly with height. Equal percentiles give a step,
            with the upper coverage at the threshold.
        ink_coverage: Ink opacity at and beyond the low and high height thresholds, each in [0, 1].
            This multiplies the material's own opacity and may be reversed.

    Raises:
        FileNotFoundError: If a texture map file does not exist.
        RuntimeError: If an existing texture node group conflicts with the generated group.
        ValueError: If reveal settings are invalid, a height map is missing or has unsaved edits, distinct
            percentiles resolve to the same height, or a custom Alpha link would be overwritten.
    """
    _validate_reveal_options(textures, height_reveal, ink_coverage)
    tree = mat.node_tree
    if tree is None:
        return
    bsdf = tree.nodes.get("Principled BSDF")
    if bsdf is None:
        return
    alpha = bsdf.inputs["Alpha"]
    if height_reveal is not None and alpha.is_linked:
        from anima.materials.curve_profile import PROFILE_ALPHA

        texture_group = tree.nodes.get(TEXTURE_GROUP_NODE)
        profile_alpha = tree.nodes.get(PROFILE_ALPHA)
        if any(link.from_node not in (texture_group, profile_alpha) for link in alpha.links):
            raise ValueError("height_reveal cannot replace an existing custom Alpha link.")

    options: _TextureBuildOptions = {
        "albedo_mode": albedo_mode,
        "albedo_strength": albedo_strength,
        "mottling_strength": mottling_strength,
        "ao_strength": ao_strength,
        "use_ao": use_ao,
        "use_transmission": use_transmission,
        "bump_strength": bump_strength,
        "bump_distance": bump_distance,
        "normal_strength": normal_strength,
        "height_reveal": height_reveal,
        "ink_coverage": ink_coverage,
    }
    options_tuple = cast(tuple[tuple[str, TextureOption], ...], tuple(options.items()))
    application = _CURRENT_TEXTURE_APPLICATION.get()
    prepared = None
    if application is not None and application.prepared is not None:
        candidate = application.prepared
        if candidate.textures is textures and candidate.options == options_tuple:
            prepared = candidate
    if prepared is None:
        used_maps = tuple(
            (key, str(Path(path).resolve()))
            for key, path in textures.maps().items()
            if (key != "albedo" or albedo_mode != "ignore")
            and (key != "ao" or (use_ao and albedo_mode != "ignore"))
            and (key != "transmission" or use_transmission)
        )
        for _, path in used_maps:
            if not Path(path).is_file():
                raise FileNotFoundError(f"Texture map not found: {path}")
        signature_data = {
            "version": _GROUP_VERSION,
            "maps": dict(used_maps),
            "size": textures.physical_size,
            "options": dict(options_tuple),
        }
        if height_reveal is not None:
            if textures.height is None:
                raise ValueError("height_reveal requires a height map.")
            height_path = Path(textures.height).resolve()
            stat = height_path.stat()
            signature_data["height_file"] = (stat.st_mtime_ns, stat.st_size)
            _height_thresholds(height_path, height_reveal)
        signature = json.dumps(signature_data, sort_keys=True)
        name = "AnimaTexture_" + hashlib.sha256(signature.encode()).hexdigest()[:40]
        prepared = _PreparedTextureSet(textures, used_maps, options_tuple, signature, name)
        if application is not None:
            application.prepared = prepared

    group = bpy.data.node_groups.get(prepared.name)
    if group is not None and group.get("anima_texture_signature") != prepared.signature:
        raise RuntimeError(f"Texture node group name is already in use: {prepared.name}")
    if group is not None:
        for key, path in prepared.used_maps:
            image_node = group.nodes.get(NODE_PREFIX + key)
            if image_node is None or image_node.type != "TEX_IMAGE":
                raise RuntimeError(f"Texture node group {prepared.name} is missing the {key} image node.")
            if image_node.image is None:
                image_node.image = _load_image(Path(path), "sRGB" if key == "albedo" else "Non-Color")
    if group is None:
        group = bpy.data.node_groups.new(prepared.name, "ShaderNodeTree")
        complete = False
        try:
            _build_texture_group(
                group,
                textures,
                **options,
            )
            group["anima_texture_signature"] = prepared.signature
            complete = True
        finally:
            if not complete:
                bpy.data.node_groups.remove(group)

    opacity = alpha.default_value
    remove_texture_nodes(mat)
    node = tree.nodes.new("ShaderNodeGroup")
    node.name = node.label = TEXTURE_GROUP_NODE
    node.node_tree = group
    node.inputs["Native Color"].default_value = tuple(mat.diffuse_color)
    if "Native Opacity" in node.inputs:
        node.inputs["Native Opacity"].default_value = opacity
    for output in node.outputs:
        tree.links.new(output, bsdf.inputs[output.name])
    from anima.materials.curve_profile import refresh_curve_profile

    refresh_curve_profile(mat)


class _TextureGraphBuilder:
    """Construct a shader node graph from texture maps."""

    def __init__(self, tree: bpy.types.ShaderNodeTree, textures: TextureSet) -> None:
        self.tree = tree
        self.textures = textures
        self.nodes = tree.nodes
        self.links = tree.links
        tree.interface.new_socket(name="Native Color", in_out="INPUT", socket_type="NodeSocketColor")
        self.group_input = self.nodes.new("NodeGroupInput")
        self.group_output = self.nodes.new("NodeGroupOutput")

        position = self.new("ShaderNodeNewGeometry", "position", 1400, 0)
        mapping = self.new("ShaderNodeMapping", "mapping", 1200, 0)
        sx, sy = textures.physical_size
        mapping.inputs["Scale"].default_value = (1.0 / sx, 1.0 / sy, 1.0)
        self.links.new(position.outputs["Position"], mapping.inputs["Vector"])
        self.mapping = mapping

    def output(self, name: str, socket: bpy.types.NodeSocket, socket_type: str) -> None:
        self.tree.interface.new_socket(name=name, in_out="OUTPUT", socket_type=socket_type)
        self.links.new(socket, self.group_output.inputs[name])

    def new(self, kind: str, name: str, x: float, y: float) -> bpy.types.Node:
        node = self.nodes.new(kind)
        node.name = node.label = NODE_PREFIX + name
        node.location = (-x, y)
        return node

    def image(self, key: str, colorspace: str, x: float, y: float) -> bpy.types.Node | None:
        path = getattr(self.textures, key)
        if path is None:
            return None
        node = self.new("ShaderNodeTexImage", key, x, y)
        node.image = _load_image(path, colorspace)
        self.links.new(self.mapping.outputs["Vector"], node.inputs["Vector"])
        return node

    def add_color_outputs(
        self,
        *,
        albedo_mode: AlbedoMode,
        albedo_strength: float,
        mottling_strength: float,
        ao_strength: float,
        use_ao: bool,
    ) -> None:
        color_out = None
        albedo = self.image("albedo", "sRGB", 900, 600) if albedo_mode != "ignore" else None
        if albedo is not None:
            color_out = albedo.outputs["Color"]
            if albedo_mode == "modulate":
                luminance = self.new("ShaderNodeRGBToBW", "luminance", 650, 600)
                self.links.new(albedo.outputs["Color"], luminance.inputs["Color"])
                # variation = 1 + k * (luminance / mean - 1), written as luminance * (k / mean) + (1 - k).
                variation = self.new("ShaderNodeMath", "variation", 400, 600)
                variation.operation = "MULTIPLY_ADD"
                variation.use_clamp = False
                variation.inputs[1].default_value = mottling_strength / _mean_luminance(self.textures.albedo)
                variation.inputs[2].default_value = 1.0 - mottling_strength
                self.links.new(luminance.outputs["Val"], variation.inputs[0])
                tint = self.new("ShaderNodeMix", "tint", 200, 750)
                tint.data_type = "RGBA"
                tint.blend_type = "MULTIPLY"
                tint.clamp_result = True
                tint.inputs["Factor"].default_value = 1.0
                self.links.new(self.group_input.outputs["Native Color"], tint.inputs["A"])
                self.links.new(variation.outputs["Value"], tint.inputs["B"])
                color_out = tint.outputs["Result"]
            elif albedo_mode == "multiply":
                luminance = self.new("ShaderNodeRGBToBW", "luminance", 650, 600)
                self.links.new(albedo.outputs["Color"], luminance.inputs["Color"])
                tint = self.new("ShaderNodeMix", "tint", 400, 750)
                tint.data_type = "RGBA"
                tint.blend_type = "MULTIPLY"
                tint.inputs["Factor"].default_value = albedo_strength
                self.links.new(self.group_input.outputs["Native Color"], tint.inputs["A"])
                self.links.new(luminance.outputs["Val"], tint.inputs["B"])
                color_out = tint.outputs["Result"]

        ao = self.image("ao", "Non-Color", 900, 300) if use_ao and albedo_mode != "ignore" else None
        if ao is not None:
            if color_out is None:
                color_out = self.group_input.outputs["Native Color"]
            ao_mul = self.new("ShaderNodeMix", "ao_multiply", 200, 500)
            ao_mul.data_type = "RGBA"
            ao_mul.blend_type = "MULTIPLY"
            ao_mul.inputs["Factor"].default_value = 1.0
            self.links.new(color_out, ao_mul.inputs["A"])
            if albedo_mode == "modulate":
                ao_value = self.new("ShaderNodeRGBToBW", "ao_value", 650, 300)
                self.links.new(ao.outputs["Color"], ao_value.inputs["Color"])
                # variation = 1 + k * (ao / mean - 1), written as ao * (k / mean) + (1 - k).
                ao_variation = self.new("ShaderNodeMath", "ao_variation", 400, 300)
                ao_variation.operation = "MULTIPLY_ADD"
                ao_variation.use_clamp = False
                ao_variation.inputs[1].default_value = ao_strength / _mean_ao(self.textures.ao)
                ao_variation.inputs[2].default_value = 1.0 - ao_strength
                self.links.new(ao_value.outputs["Val"], ao_variation.inputs[0])
                self.links.new(ao_variation.outputs["Value"], ao_mul.inputs["B"])
            else:
                self.links.new(ao.outputs["Color"], ao_mul.inputs["B"])
            color_out = ao_mul.outputs["Result"]
        if color_out is not None:
            self.output("Base Color", color_out, "NodeSocketColor")

    def add_surface_outputs(self, use_transmission: bool) -> None:
        for key, socket in (("roughness", "Roughness"), ("metallic", "Metallic")):
            node = self.image(key, "Non-Color", 900, 0 if key == "roughness" else -300)
            if node is not None:
                self.output(socket, node.outputs["Color"], "NodeSocketColor")

        if use_transmission:
            node = self.image("transmission", "Non-Color", 900, -600)
            if node is not None:
                self.output("Transmission Weight", node.outputs["Color"], "NodeSocketColor")

    def add_normal_outputs(
        self,
        *,
        normal_strength: float,
        bump_strength: float,
        bump_distance: float,
        height_reveal: tuple[float, float] | None,
        ink_coverage: tuple[float, float],
    ) -> None:
        normal_socket = None
        normal_tex = self.image("normal", "Non-Color", 900, -900)
        if normal_tex is not None:
            normal_map = self.new("ShaderNodeNormalMap", "normal_map", 400, -900)
            # Surfaces lie in the XY plane and have no reliable UVs, so tangent space equals world space.
            normal_map.space = "WORLD"
            normal_map.inputs["Strength"].default_value = normal_strength
            self.links.new(normal_tex.outputs["Color"], normal_map.inputs["Color"])
            normal_socket = normal_map.outputs["Normal"]

        height = self.image("height", "Non-Color", 900, -1200)
        if height is not None:
            bump = self.new("ShaderNodeBump", "bump", 400, -1200)
            bump.inputs["Strength"].default_value = bump_strength
            bump.inputs["Distance"].default_value = bump_distance
            self.links.new(height.outputs["Color"], bump.inputs["Height"])
            if normal_socket is not None:
                self.links.new(normal_socket, bump.inputs["Normal"])
            normal_socket = bump.outputs["Normal"]
            if height_reveal is not None:
                if self.textures.height is None:
                    raise ValueError("height_reveal requires a height map.")
                low, high = _height_thresholds(self.textures.height, height_reveal)
                if low == high:
                    below = self.new("ShaderNodeMath", "reveal_below", 400, -1500)
                    below.operation = "LESS_THAN"
                    below.inputs[1].default_value = low
                    self.links.new(height.outputs["Color"], below.inputs[0])
                    coverage = self.new("ShaderNodeMath", "reveal_coverage", 200, -1500)
                    coverage.operation = "MULTIPLY_ADD"
                    coverage.inputs[1].default_value = ink_coverage[0] - ink_coverage[1]
                    coverage.inputs[2].default_value = ink_coverage[1]
                    self.links.new(below.outputs["Value"], coverage.inputs[0])
                    coverage_socket = coverage.outputs["Value"]
                else:
                    coverage = self.new("ShaderNodeMapRange", "reveal_coverage", 400, -1500)
                    coverage.clamp = True
                    coverage.inputs["From Min"].default_value = low
                    coverage.inputs["From Max"].default_value = high
                    coverage.inputs["To Min"].default_value = ink_coverage[0]
                    coverage.inputs["To Max"].default_value = ink_coverage[1]
                    self.links.new(height.outputs["Color"], coverage.inputs["Value"])
                    coverage_socket = coverage.outputs["Result"]
                opacity_input = self.tree.interface.new_socket(
                    name="Native Opacity", in_out="INPUT", socket_type="NodeSocketFloat"
                )
                opacity_input.default_value = 1.0
                opacity = self.new("ShaderNodeMath", "reveal_opacity", 0, -1500)
                opacity.operation = "MULTIPLY"
                self.links.new(coverage_socket, opacity.inputs[0])
                self.links.new(self.group_input.outputs["Native Opacity"], opacity.inputs[1])
                self.output("Alpha", opacity.outputs["Value"], "NodeSocketFloat")
        if normal_socket is not None:
            self.output("Normal", normal_socket, "NodeSocketVector")

    def finish(self) -> None:
        self.tree["anima_uses_native_color"] = self.group_input.outputs["Native Color"].is_linked


def _build_texture_group(
    tree: bpy.types.ShaderNodeTree,
    textures: TextureSet,
    *,
    albedo_mode: AlbedoMode,
    albedo_strength: float,
    mottling_strength: float,
    ao_strength: float,
    use_ao: bool,
    use_transmission: bool,
    bump_strength: float,
    bump_distance: float,
    normal_strength: float,
    height_reveal: tuple[float, float] | None,
    ink_coverage: tuple[float, float],
) -> None:
    """Build a reusable texture graph with an independent native-color input."""
    graph = _TextureGraphBuilder(tree, textures)
    graph.add_color_outputs(
        albedo_mode=albedo_mode,
        albedo_strength=albedo_strength,
        mottling_strength=mottling_strength,
        ao_strength=ao_strength,
        use_ao=use_ao,
    )
    graph.add_surface_outputs(use_transmission)
    graph.add_normal_outputs(
        normal_strength=normal_strength,
        bump_strength=bump_strength,
        bump_distance=bump_distance,
        height_reveal=height_reveal,
        ink_coverage=ink_coverage,
    )
    graph.finish()


def remove_texture_nodes(mat: bpy.types.Material) -> None:
    """Remove texture nodes, retaining any curve-width profile links.

    Args:
        mat: The material from which to remove texture nodes.
    """
    if mat.node_tree is None:
        return
    nodes = mat.node_tree.nodes
    native = nodes.get(NATIVE_COLOR_NODE)
    group = nodes.get(TEXTURE_GROUP_NODE)
    has_group_color = (
        group is not None and group.node_tree is not None and group.node_tree.get("anima_uses_native_color")
    )
    color = None
    if native is not None:
        color = native.outputs[0].default_value
    elif group is not None and has_group_color:
        color = group.inputs["Native Color"].default_value
    if color is not None:
        bsdf = nodes.get("Principled BSDF")
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = tuple(color)
    for node in [n for n in nodes if n.name.startswith(NODE_PREFIX)]:
        nodes.remove(node)
    from anima.materials.curve_profile import refresh_curve_profile

    refresh_curve_profile(mat)


def set_native_color(mat: bpy.types.Material, color: RGBA) -> None:
    """Update the color preserved under texture multiplication, if the material has one.

    Args:
        mat: The material to update.
        color: The RGBA color to set as the native color.
    """
    if mat.node_tree is None:
        return
    native = mat.node_tree.nodes.get(NATIVE_COLOR_NODE)
    if native is not None:
        native.outputs[0].default_value = to_rgba(color)
    group = mat.node_tree.nodes.get(TEXTURE_GROUP_NODE)
    if group is not None:
        group.inputs["Native Color"].default_value = to_rgba(color)


def set_texture_opacity(mat: bpy.types.Material, opacity: float) -> None:
    """Update the independent opacity used by a height-reveal texture group."""
    if mat.node_tree is None:
        return
    group = mat.node_tree.nodes.get(TEXTURE_GROUP_NODE)
    if group is not None and "Native Opacity" in group.inputs:
        group.inputs["Native Opacity"].default_value = opacity


def _validate_reveal_options(
    textures: TextureSet,
    height_reveal: tuple[float, float] | None,
    ink_coverage: tuple[float, float],
) -> None:
    def valid_pair(value: object) -> bool:
        if not isinstance(value, tuple):
            return False
        values = cast(tuple[object, ...], value)
        if len(values) != 2:
            return False
        return all(
            isinstance(v, int | float) and not isinstance(v, bool) and np.isfinite(v) and 0 <= v <= 1 for v in values
        )

    if not valid_pair(ink_coverage):
        raise ValueError("ink_coverage must be a pair of finite values in [0, 1].")
    if height_reveal is None:
        return
    if not valid_pair(height_reveal) or height_reveal[0] > height_reveal[1]:
        raise ValueError("height_reveal must be an ordered pair of finite percentiles in [0, 1].")
    if textures.height is None:
        raise ValueError("height_reveal requires a height map.")


def _height_thresholds(path: Path, percentiles: tuple[float, float]) -> tuple[float, float]:
    path = Path(path).resolve()
    stat = path.stat()
    image = _load_image(path, "Non-Color")
    if image.is_dirty:
        raise ValueError(f"Save or reload the modified height map before applying height_reveal: {path}")
    samples = _height_samples(path, stat.st_mtime_ns, stat.st_size)
    low, high = np.asarray(np.quantile(samples, percentiles), dtype=np.float32)
    if percentiles[0] != percentiles[1] and low == high:
        raise ValueError("Distinct height_reveal percentiles resolve to the same height; choose different percentiles.")
    return float(low), float(high)


@lru_cache(maxsize=8)
def _height_samples(path: Path, modified_ns: int, file_size: int) -> np.ndarray:
    """Sample height pixels uniformly without averaging away the map's distribution."""
    image = _load_image(path, "Non-Color")
    image.reload()
    width, height = image.size
    count = width * height
    if count == 0:
        raise ValueError(f"Height map has no pixels: {path}")
    pixels = np.empty(count * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(count, 4)
    if count > _HEIGHT_SAMPLE_COUNT:
        indices = np.random.default_rng(0).choice(count, _HEIGHT_SAMPLE_COUNT, replace=False)
        pixels = pixels[indices]
    rgb = pixels[:, :3]
    values = rgb[:, 0] * 0.2126 + rgb[:, 1] * 0.7152 + rgb[:, 2] * 0.0722
    if not np.isfinite(values).all():
        raise ValueError(f"Height map contains non-finite sampled values: {path}")
    return values


@cache
def _mean_luminance(path: Path) -> float:
    """Estimate the mean linear luminance of an sRGB image from a small downscaled copy.

    Args:
        path: The file path to the image.

    Returns:
        The mean luminance, floored at a small positive value so it can safely be divided by.
    """
    rgb = _downscaled_rgb(path, "sRGB")
    # Image.pixels holds sRGB-encoded values, but the shader's luminance is computed on linear color.
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return max(float((linear @ np.array([0.2126, 0.7152, 0.0722])).mean()), 1e-4)


@cache
def _mean_ao(path: Path) -> float:
    """Estimate the mean value of a non-color AO map from a small downscaled copy.

    Args:
        path: The file path to the image.

    Returns:
        The mean value, floored at a small positive value so it can safely be divided by.
    """
    rgb = _downscaled_rgb(path, "Non-Color")
    return max(float((rgb @ np.array([0.2126, 0.7152, 0.0722])).mean()), 1e-4)


def _downscaled_rgb(path: Path, colorspace: str) -> np.ndarray:
    """Load an image and return the RGB pixels of a small downscaled copy as an (N, 3) float array.

    Args:
        path: The file path to the image.
        colorspace: The colorspace to load the image in.

    Returns:
        The stored (not color-managed) pixel values.
    """
    image = _load_image(path, colorspace)
    sample = image.copy()
    try:
        sample.scale(_MEAN_SAMPLE_SIZE, _MEAN_SAMPLE_SIZE)
        pixels = np.empty(_MEAN_SAMPLE_SIZE * _MEAN_SAMPLE_SIZE * 4, dtype=np.float32)
        sample.pixels.foreach_get(pixels)
    finally:
        bpy.data.images.remove(sample)
    return pixels.reshape(-1, 4)[:, :3].astype(np.float64)


def _load_image(path: Path, colorspace: str) -> bpy.types.Image:
    """Load an image from the given path and set its colorspace.

    Args:
        path: The file path to the image.
        colorspace: The colorspace to assign to the loaded image.

    Returns:
        The loaded Blender image.

    Raises:
        FileNotFoundError: If the image file does not exist.
    """
    path = Path(path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Texture map not found: {path}")
    img = bpy.data.images.load(str(path), check_existing=True)
    if img.colorspace_settings.name != colorspace:
        img.colorspace_settings.name = colorspace
    return img
