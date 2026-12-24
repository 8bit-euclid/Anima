"""Comparison of supported, unanimated solid materials."""

import bpy


def solid_material_style(material: bpy.types.Material | None) -> tuple[object, ...] | None:
    """Return a comparable solid-material style, rejecting unsupported node graphs.

    Args:
        material: Material to inspect, or None for an unmaterialed object.

    Returns:
        Comparable shader and render properties, or None when no material is assigned.

    Raises:
        ValueError: If the material is animated, textured, or uses a custom node graph.
    """
    if material is None:
        return None
    tree = material.node_tree
    if material.animation_data or tree is None or tree.animation_data:
        raise ValueError("Only unanimated solid materials are supported.")
    shaders = [node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"]
    outputs = [node for node in tree.nodes if node.type == "OUTPUT_MATERIAL"]
    if (
        len(tree.nodes) != 2
        or len(shaders) != 1
        or len(outputs) != 1
        or shaders[0].mute
        or outputs[0].mute
        or len(tree.links) != 1
        or tree.links[0].from_node != shaders[0]
        or tree.links[0].to_node != outputs[0]
        or tree.links[0].from_socket.name != "BSDF"
        or tree.links[0].to_socket.name != "Surface"
        or any(socket.is_linked for socket in shaders[0].inputs)
    ):
        raise ValueError("Only unmodified solid materials are supported.")
    values: list[tuple[str, float | tuple[float, ...]]] = []
    for socket in shaders[0].inputs:
        if not hasattr(socket, "default_value"):
            continue
        value = socket.default_value
        values.append((socket.name, float(value) if isinstance(value, int | float) else tuple(float(v) for v in value)))
    return (
        tuple(material.diffuse_color),
        material.surface_render_method,
        material.displacement_method,
        material.use_backface_culling,
        material.use_backface_culling_shadow,
        material.use_backface_culling_lightprobe_volume,
        material.use_transparency_overlap,
        material.use_transparent_shadow,
        material.use_raytrace_refraction,
        material.use_screen_refraction,
        material.use_sss_translucency,
        material.thickness_mode,
        material.use_thickness_from_shadow,
        shaders[0].distribution,
        shaders[0].subsurface_method,
        tuple(values),
    )
