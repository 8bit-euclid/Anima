import math
from typing import TypeGuard, cast

import bpy
from mathutils import Color  # pyright: ignore[reportMissingModuleSource]

RGB8 = tuple[int, int, int]
RGBA8 = tuple[int, int, int, int]
RGB = tuple[float, float, float]
RGBA = tuple[float, float, float, float]
HEX = str
PALETTE = dict[str, RGB | RGBA | RGB8 | RGBA8 | HEX]

PALETTES: dict[str, PALETTE] = {
    "byrne_euclid": {
        "red1": "#D84227",
        "red2": "#C51307",
        "blue1": "#265999",
        "blue2": "#04518C",
        "yellow1": "#F3B319",
        "yellow2": "#F2A922",
        "black": "#000000",
        "paper": "#FEF3D7",
    },
    "rougeux_euclid": {
        "red": "#D90416",
        "blue": "#04668C",
        "yellow": "#FFC001",
        "black": "#000000",
        "paper": "#FEF3D7",
    },
}


def get_palette_color(palette: str, color_name: str) -> RGB | RGBA:
    """Look up a reusable named color from a named palette.

    Args:
        palette: The palette name.
        color_name: The color name within that palette.

    Returns:
        The RGB or RGBA tuple assigned to the requested palette color. Hex colors are
        converted from sRGB to scene-linear RGB, 8-bit tuples are normalized, and
        normalized tuples are returned unchanged.

    Raises:
        KeyError: If the palette or color name does not exist.
        TypeError: If a palette entry is not a valid colour value.
    """
    color = PALETTES[palette][color_name]
    if isinstance(color, str):
        if _is_hex_str(color):
            color = srgb_to_linear_rgba(hex_to_rgb(color))[:3]
        else:
            raise TypeError("Expected a HEX color string")
    else:
        if _is_rgb8_tuple(color):
            color = rgb8_to_rgb(color)
        elif _is_rgba8_tuple(color):
            color = rgba8_to_rgba(color)
        elif not (
            _is_rgb_tuple(color, min_value=0.0, max_value=1.0) or _is_rgba_tuple(color, min_value=0.0, max_value=1.0)
        ):
            raise TypeError("Expected an RGB or RGBA color tuple")
    return color


def list_palettes() -> dict[str, PALETTE]:
    """Return the available named palettes.

    Returns:
        A dictionary mapping palette names to their corresponding color definitions.
    """
    return PALETTES


def create_color_material(
    name: str,
    color: RGB | RGBA | RGB8 | RGBA8,
    *,
    opacity: float | None = None,
    roughness: float | None = None,
    metallic: float | None = None,
    specular_ior_level: float | None = None,
    ior: float | None = None,
    coat_weight: float | None = None,
    coat_roughness: float | None = None,
    sheen_weight: float | None = None,
    emission_strength: float | None = None,
) -> bpy.types.Material:
    """Get or create a material with the given name and set its color and shader properties.

    Properties left as None keep their current values (or the matte defaults for a new material).

    Returns:
        The material with the requested shader properties.
    """
    mat = get_or_create_material(name)
    set_material_properties(
        mat,
        color=color,
        opacity=opacity,
        roughness=roughness,
        metallic=metallic,
        specular_ior_level=specular_ior_level,
        ior=ior,
        coat_weight=coat_weight,
        coat_roughness=coat_roughness,
        sheen_weight=sheen_weight,
        emission_strength=emission_strength,
    )
    return mat


def create_material(name: str) -> bpy.types.Material:
    """Create a matte, nonmetallic, non-emissive material.

    Args:
        name: The name of the material.

    Returns:
        A new node-based material. Blender resolves any name collision.
    """
    mat = bpy.data.materials.new(name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree is not None else None
    if bsdf is not None:
        defaults = {
            "Base Color": mat.diffuse_color,
            "Emission Color": mat.diffuse_color,
            "Metallic": 0.0,
            "Roughness": 1.0,
            "IOR": 1.5,
            "Specular IOR Level": 0.0,
            "Coat Weight": 0.0,
            "Coat Roughness": 0.03,
            "Sheen Weight": 0.0,
            "Emission Strength": 0.0,
        }
        for socket_name, value in defaults.items():
            if socket_name in bsdf.inputs:
                bsdf.inputs[socket_name].default_value = value
    return mat


def get_or_create_material(name: str) -> bpy.types.Material:
    """Get the named material or create a default material if it does not exist.

    Args:
        name: The name of the material.

    Returns:
        The node-based material with the given name.
    """
    mat = bpy.data.materials.get(name)
    return mat if mat is not None else create_material(name)


def set_material_properties(
    mat: bpy.types.Material,
    *,
    color: RGB | RGBA | RGB8 | RGBA8 | HEX | None = None,
    roughness: float | None = None,
    metallic: float | None = None,
    specular_ior_level: float | None = None,
    ior: float | None = None,
    coat_weight: float | None = None,
    coat_roughness: float | None = None,
    sheen_weight: float | None = None,
    emission_strength: float | None = None,
    opacity: float | None = None,
) -> None:
    """Update the given color and shader properties of a material, leaving those set to None unchanged.

    Args:
        mat: The material to update.
        color: An RGB or RGBA tuple of normalized floats or 8-bit integer channels. RGBA alpha sets opacity. Also sets
            emission.
        roughness: Surface roughness, from 0.0 (smooth) to 1.0 (rough).
        metallic: Metallic response, from 0.0 (dielectric) to 1.0 (metal).
        specular_ior_level: Specular reflection strength, from 0.0 to 1.0.
        ior: Index of refraction used for dielectric reflections.
        coat_weight: Clear coat strength, from 0.0 to 1.0.
        coat_roughness: Clear coat roughness, from 0.0 to 1.0.
        sheen_weight: Sheen strength, from 0.0 to 1.0.
        emission_strength: Strength of the (color-matched) emission.
        opacity: Overall surface opacity, from 0.0 (transparent) to 1.0 (opaque). Multiplies any curve-width
            opacity profile or texture-based ink coverage. Do not pass with RGBA color.

    Raises:
        ValueError: If both an RGBA color and a separate opacity are supplied.
    """
    has_color_alpha = isinstance(color, tuple) and len(color) == 4
    if has_color_alpha and opacity is not None:
        raise ValueError("Pass either an RGBA color or opacity, not both.")

    if color is not None:
        rgba = to_rgba(color)
        if has_color_alpha:
            opacity = rgba[3]
        if opacity is None:
            opacity = get_material_opacity(mat)
        color = (*rgba[:3], opacity)
        mat.diffuse_color = color  # Used for solid shading in the viewport.
        from anima.materials.texture import set_native_color  # Deferred: texture imports this module.

        set_native_color(mat, color)
    elif opacity is not None:
        mat.diffuse_color = (*mat.diffuse_color[:3], opacity)

    if opacity is not None:
        from anima.materials.texture import set_texture_opacity  # Deferred: texture imports this module.

        set_texture_opacity(mat, opacity)
        from anima.materials.curve_profile import set_curve_profile_opacity

        set_curve_profile_opacity(mat, opacity)

    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree is not None else None
    if bsdf is None:
        return
    values = {
        "Base Color": color,
        "Emission Color": color,
        "Roughness": roughness,
        "Metallic": metallic,
        "Specular IOR Level": specular_ior_level,
        "IOR": ior,
        "Coat Weight": coat_weight,
        "Coat Roughness": coat_roughness,
        "Sheen Weight": sheen_weight,
        "Emission Strength": emission_strength,
        "Alpha": opacity,
    }
    for socket_name, value in values.items():
        if value is not None and socket_name in bsdf.inputs:
            bsdf.inputs[socket_name].default_value = value


def get_material_color(mat: bpy.types.Material) -> RGBA:
    """Get the RGBA color currently assigned to a material.

    Args:
        mat: The material to query.

    Returns:
        The (r, g, b, a) color of the material.
    """
    return (*mat.diffuse_color[:3], get_material_opacity(mat))


def get_material_opacity(mat: bpy.types.Material) -> float:
    """Get the opacity of a material (see `set_material_properties`).

    Args:
        mat: The material to query.

    Returns:
        The opacity from 0.0 (transparent) to 1.0 (opaque), using the diffuse color alpha if there is no Principled
        BSDF Alpha input.
    """
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree is not None else None
    if bsdf is None or "Alpha" not in bsdf.inputs:
        return float(mat.diffuse_color[3])
    return float(bsdf.inputs["Alpha"].default_value)


def create_area_light(name: str = "Key Light") -> bpy.types.Object:
    """Create an area light in the scene.

    Args:
        name: The name of the area light object.

    Returns:
        The created area light object.
    """
    light_data = bpy.data.lights.new(name, type="AREA")
    light_data.energy = 500
    light_data.shape = "DISK"
    light_data.size = 5

    light = bpy.data.objects.new(name, light_data)
    bpy.context.collection.objects.link(light)

    light.location = (0, 0, 5)
    return light


def create_raking_sun(
    end_frame: int,
    *,
    elevation_deg: float = 25.0,
    energy: float = 4.0,
    fill_energy: float = 0.0,
    name: str = "Raking Sun",
) -> bpy.types.Object:
    """Create a low sun that circles the scene once, so relief from bump and normal maps visibly shifts.

    The sun's azimuth is keyframed with linear interpolation from frame 1 to `end_frame`, with a constant
    elevation. A low elevation makes surface relief catch the light; a steep one flattens it.

    Args:
        end_frame: The frame at which the sun completes its circle.
        elevation_deg: The sun's angle above the horizon, in degrees.
        energy: The sun's strength.
        fill_energy: If positive, also add a fixed overhead sun of this strength as a fill light. Placeholder
            for comparing against the raking sun alone.
        name: The name of the raking sun object.

    Returns:
        The animated sun object.
    """
    tilt = math.radians(90.0 - elevation_deg)
    sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
    bpy.context.collection.objects.link(sun)
    sun.data.energy = energy

    prefs = bpy.context.preferences.edit
    previous = prefs.keyframe_new_interpolation_type
    prefs.keyframe_new_interpolation_type = "LINEAR"  # Constant angular speed instead of eased ends.
    try:
        for frame, azimuth in ((1, 0.0), (end_frame, 2 * math.pi)):
            sun.rotation_euler = (tilt, 0.0, azimuth)
            sun.keyframe_insert("rotation_euler", frame=frame)
    finally:
        prefs.keyframe_new_interpolation_type = previous

    if fill_energy > 0:
        fill = bpy.data.objects.new("Fill Light", bpy.data.lights.new("Fill Light", "SUN"))
        bpy.context.collection.objects.link(fill)
        fill.data.energy = fill_energy
    return sun


def to_rgba(color: RGB | RGBA | RGB8 | RGBA8 | HEX) -> RGBA:
    """Normalize a color to an (r, g, b, a) float tuple, defaulting alpha to 1.0 if omitted.

    Args:
        color: An (r, g, b) or (r, g, b, a) tuple of floats in [0, 1], an 8-bit integer tuple,
            or a HEX color string.

    Returns:
        The (r, g, b, a) equivalent of the given color in normalized float form.

    Raises:
        TypeError: If `color` is not a supported color value.
    """
    if _is_hex_str(color):
        color = hex_to_rgb(color)
    elif _is_rgb8_tuple(color):
        color = rgb8_to_rgb(color)
    elif _is_rgba8_tuple(color):
        color = rgba8_to_rgba(color)
    if not (_is_rgb_tuple(color, min_value=0.0, max_value=1.0) or _is_rgba_tuple(color, min_value=0.0, max_value=1.0)):
        raise TypeError("Expected an RGB or RGBA tuple")
    return cast(RGBA, tuple(color)) if len(color) == 4 else (*color, 1.0)


def rgb_to_rgb8(rgb: RGB) -> RGB8:
    """Convert a normalized float RGB tuple into 8-bit integer channels."""
    red, green, blue = _normalized_to_8bit_channels(rgb, 3, "RGB", "three")
    return red, green, blue


def rgba_to_rgba8(rgba: RGBA) -> RGBA8:
    """Convert a normalized float RGBA tuple into 8-bit integer channels."""
    red, green, blue, alpha = _normalized_to_8bit_channels(rgba, 4, "RGBA", "four")
    return red, green, blue, alpha


def rgb8_to_rgb(rgb8: RGB8) -> RGB:
    """Convert an 8-bit integer RGB tuple into a normalized float tuple."""
    red, green, blue = _8bit_to_normalized_channels(rgb8, 3, "RGB8", "three")
    return red, green, blue


def rgba8_to_rgba(rgba8: RGBA8) -> RGBA:
    """Convert an 8-bit integer RGBA tuple into a normalized float tuple."""
    red, green, blue, alpha = _8bit_to_normalized_channels(rgba8, 4, "RGBA8", "four")
    return red, green, blue, alpha


def srgb_to_linear_rgba(color: RGB | RGBA) -> RGBA:
    """Convert an sRGB color to linear color space, preserving alpha.

    Args:
        color: An (r, g, b) or (r, g, b, a) tuple of floats in [0, 1].

    Returns:
        The (r, g, b, a) equivalent of the given color in linear color space.

    Raises:
        TypeError: If `color` is not an RGB or RGBA tuple of floats in [0, 1].
    """
    if not (_is_rgb_tuple(color, min_value=0.0, max_value=1.0) or _is_rgba_tuple(color, min_value=0.0, max_value=1.0)):
        raise TypeError("Expected an RGB or RGBA tuple")
    rgba = to_rgba(color)
    linear = Color(rgba[:3]).from_srgb_to_scene_linear()
    return (*linear, rgba[3])


def hex_to_rgb(hex_color: HEX) -> RGB:
    """Convert a HEX color string to a normalized float RGB tuple.

    Args:
        hex_color: A HEX color string, e.g., "#FF00AA" or "FF00AA".

    Returns:
        The corresponding RGB tuple with normalized float values.

    Raises:
        TypeError: If `hex_color` is not a string.
        ValueError: If `hex_color` is not a six-digit hexadecimal color.
    """
    if not _is_hex_str(hex_color):
        if not isinstance(hex_color, str):
            raise TypeError("Expected a HEX color string")
        raise ValueError("Expected a 6-digit HEX color")
    hex_color = hex_color.strip().lstrip("#")
    rgb8 = (
        int(hex_color[0:2], 16),
        int(hex_color[2:4], 16),
        int(hex_color[4:6], 16),
    )
    return rgb8_to_rgb(rgb8)


def hex_to_rgb8(hex_color: HEX) -> RGB8:
    """Convert a HEX color string to an 8-bit integer RGB tuple.

    Args:
        hex_color: A HEX color string, e.g., "#FF00AA" or "FF00AA".

    Returns:
        The corresponding 8-bit integer RGB tuple.
    """
    return rgb_to_rgb8(hex_to_rgb(hex_color))


def rgb_to_hex(rgb: RGB) -> HEX:
    """Convert a normalized float RGB tuple to a HEX color string."""
    if not _is_rgb_tuple(rgb, min_value=0.0, max_value=1.0):
        raise ValueError("RGB values must be three floats from 0.0 to 1.0")
    return "#{:02X}{:02X}{:02X}".format(*[int(round(channel * 255)) for channel in rgb])


def rgb8_to_hex(rgb8: RGB8) -> HEX:
    """Convert an 8-bit integer RGB tuple to a HEX color string."""
    if not _is_rgb8_tuple(rgb8):
        raise ValueError("RGB8 values must be three integers from 0 to 255")
    return "#{:02X}{:02X}{:02X}".format(*[int(round(channel)) for channel in rgb8])


# Private helper functions for color validation and conversion --------------------------------------------- #


def _is_numeric_channel(value: object) -> TypeGuard[int | float]:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_tuple(value: object) -> TypeGuard[tuple[object, ...]]:
    return isinstance(value, tuple)


def _is_color_tuple(
    value: object, size: int, *, min_value: float | int, max_value: float | int
) -> TypeGuard[tuple[int | float, ...]]:
    if not _is_tuple(value) or len(value) != size:
        return False
    return all(_is_numeric_channel(channel) for channel in value) and all(
        min_value <= channel <= max_value for channel in cast(tuple[int | float, ...], value)
    )


def _is_rgb_tuple(value: object, *, min_value: float | int = 0.0, max_value: float | int = 1.0) -> TypeGuard[RGB]:
    return _is_color_tuple(value, 3, min_value=min_value, max_value=max_value)


def _is_rgba_tuple(value: object, *, min_value: float | int = 0.0, max_value: float | int = 1.0) -> TypeGuard[RGBA]:
    return _is_color_tuple(value, 4, min_value=min_value, max_value=max_value)


def _is_rgb8_tuple(value: object) -> TypeGuard[RGB8]:
    return _is_color8_tuple(value, 3)


def _is_rgba8_tuple(value: object) -> TypeGuard[RGBA8]:
    return _is_color8_tuple(value, 4)


def _is_color8_tuple(value: object, size: int) -> bool:
    if not _is_color_tuple(value, size, min_value=0, max_value=255):
        return False
    return all(isinstance(channel, int) and not isinstance(channel, bool) for channel in value)


def _normalized_to_8bit_channels(color: tuple[float | int, ...], size: int, name: str, count: str) -> tuple[int, ...]:
    if not _is_color_tuple(color, size, min_value=0.0, max_value=1.0):
        raise ValueError(f"{name} values must be {count} floats from 0.0 to 1.0")
    return tuple(_to_8bit_int(channel) for channel in color)


def _8bit_to_normalized_channels(color: tuple[int, ...], size: int, name: str, count: str) -> tuple[float, ...]:
    if not _is_color8_tuple(color, size):
        raise ValueError(f"{name} values must be {count} integers from 0 to 255")
    return tuple(_to_normalized_float(channel) for channel in color)


def _is_hex_str(value: object) -> TypeGuard[HEX]:
    if not isinstance(value, str):
        return False
    candidate = value.strip().lstrip("#")
    return len(candidate) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in candidate)


def _to_normalized_float(value: float | int) -> float:
    if not _is_numeric_channel(value):
        raise TypeError("Expected a numeric color channel")
    if value < 0 or value > 255:
        raise ValueError("Color channel values must be between 0 and 255 for 8-bit conversion")
    return float(value) / 255.0


def _to_8bit_int(value: float | int) -> int:
    if not _is_numeric_channel(value):
        raise TypeError("Expected a numeric color channel")
    if value < 0.0 or value > 1.0:
        raise ValueError("Normalized color channel values must be between 0 and 1")
    return int(round(value * 255))
