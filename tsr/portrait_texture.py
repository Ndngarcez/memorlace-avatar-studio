"""Transfer visible colours from a prepared portrait to a TripoSR mesh."""

import cv2
import numpy as np
from numba import njit
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter1d, map_coordinates
from scipy.sparse import coo_matrix
import trimesh
import xatlas

from tsr.cartoon import find_front_face


@njit
def rasterize(faces, xy, attributes, size, front_only=False):
    values = np.zeros((size, size, attributes.shape[1]), dtype=np.float32)
    covered = np.zeros((size, size), dtype=np.bool_)
    for a, b, c in faces:
        ax, ay = xy[a]
        bx, by = xy[b]
        cx, cy = xy[c]
        denominator = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(denominator) < 1e-8:
            continue
        x0 = max(0, int(np.ceil(min(ax, bx, cx))))
        x1 = min(size - 1, int(np.floor(max(ax, bx, cx))))
        y0 = max(0, int(np.ceil(min(ay, by, cy))))
        y1 = min(size - 1, int(np.floor(max(ay, by, cy))))
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                wa = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / denominator
                wb = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / denominator
                wc = 1 - wa - wb
                if min(wa, wb, wc) < -1e-6:
                    continue
                depth = wa * attributes[a, 0] + wb * attributes[b, 0] + wc * attributes[c, 0]
                if front_only and covered[y, x] and values[y, x, 0] > depth:
                    continue
                for channel in range(attributes.shape[1]):
                    values[y, x, channel] = (
                        wa * attributes[a, channel] + wb * attributes[b, channel] + wc * attributes[c, channel]
                    )
                covered[y, x] = True
    return values, covered


def project_front(vertices):
    # TripoSR's camera looks from +X, with +Z up and +Y to the right.
    return vertices[:, [1, 2]] * [1, -1] / (1.9 - vertices[:, [0]])


def smoothstep(start, end, values):
    weight = np.clip((values - start) / (end - start), 0.0, 1.0)
    return weight * weight * (3 - 2 * weight)


def smooth_side_colours(mesh):
    colours = mesh.visual.vertex_colors[:, :3].astype(np.float32) / 255.0
    start, end = mesh.edges_unique.T
    difference = np.linalg.norm(colours[start] - colours[end], axis=1)
    weights = 1 / (1 + (difference / 0.10) ** 2)
    adjacency = coo_matrix(
        (np.tile(weights, 2), (np.r_[start, end], np.r_[end, start])),
        shape=(len(colours), len(colours)),
    ).tocsr()
    degree = np.asarray(adjacency.sum(axis=1)).clip(min=1e-6)
    smoothed = colours
    for _ in range(5):
        smoothed = 0.4 * smoothed + 0.6 * (adjacency @ smoothed) / degree
    side = (1 - smoothstep(0.1, 0.75, mesh.vertex_normals[:, 0]))[:, None]
    return colours * (1 - side) + smoothed * side


def align_reference(mesh, reference):
    reference = np.asarray(reference.convert("RGBA").resize((512, 512), Image.Resampling.LANCZOS))
    alpha = reference[..., 3]
    subject_xy = np.argwhere(alpha >= 192)[:, ::-1]
    # Reliable projection needs a visible, isolated subject.
    if not len(subject_xy) or len(subject_xy) > 0.94 * alpha.size or np.ptp(subject_xy, axis=0).min() < 32:
        return None

    main_component = max(mesh.split(only_watertight=False), key=lambda part: len(part.faces), default=mesh)
    bounds = project_front(main_component.vertices)
    span = np.ptp(bounds, axis=0)
    if np.any(span < 1e-6):
        return None
    scale = np.ptp(subject_xy, axis=0) / span
    offset = subject_xy.min(axis=0) - bounds.min(axis=0) * scale
    # Composite the alpha on grey for OpenCV's face detector.
    opacity = reference[..., 3:] / 255.0
    rgb = np.rint(reference[..., :3] * opacity + 128 * (1 - opacity)).astype(np.uint8)
    return reference, scale, offset, find_front_face(rgb)


def mouth_region(xy, face):
    x, y, width, height = face
    center = [x + 0.5 * width, y + 0.77 * height]
    distance = np.linalg.norm((xy - center) / [0.26 * width, 0.17 * height], axis=1)
    return 1 - smoothstep(0.45, 1, distance)


def refine_lower_face(mesh, alignment):
    reference, scale, offset, face = alignment
    if face is None:
        return
    _, face_y, face_width, face_height = face
    vertices = mesh.vertices.copy()
    xy = project_front(vertices) * scale + offset
    _, silhouette = rasterize(mesh.faces, xy, vertices[:, [0]], 512, True)
    reference_mask = reference[..., 3] >= 192
    shift = np.zeros((512, 2))
    for row in range(max(0, round(face_y + 0.55 * face_height)), min(512, round(face_y + 0.96 * face_height))):
        source = np.flatnonzero(reference_mask[row])
        target = np.flatnonzero(silhouette[row])
        if source.size and target.size:
            shift[row] = np.clip(source[[0, -1]] - target[[0, -1]], -0.035 * face_width, 0.035 * face_width)
    shift = gaussian_filter1d(shift, sigma=0.024 * face_height, axis=0)

    x, _, width, _ = face
    relative_x = np.clip((xy[:, 0] - x) / width, 0, 1)
    row_positions = np.arange(len(shift))
    left = np.interp(xy[:, 1], row_positions, shift[:, 0], left=0, right=0)
    right = np.interp(xy[:, 1], row_positions, shift[:, 1], left=0, right=0)
    forward = smoothstep(-0.02, 0.20, vertices[:, 0])
    correction = (1 - relative_x) * left + relative_x * right
    vertices[:, 1] += 0.78 * forward * correction * (1.9 - vertices[:, 0]) / scale[0]

    # Relax noisy depth around the mouth while leaving the projected colour to draw the lip line.
    weight = 0.58 * mouth_region(xy, face) * forward * smoothstep(0.0, 0.65, mesh.vertex_normals[:, 0])
    neighbours = trimesh.smoothing.laplacian_calculation(mesh, equal_weight=True)
    for _ in range(10):
        vertices[:, 0] += weight * (neighbours @ vertices[:, 0] - vertices[:, 0])
    mesh.vertices = vertices


def round_bust_base(mesh):
    vertices = mesh.vertices.copy()
    floor, top = mesh.bounds[:, 2]
    height = top - floor
    lower = vertices[:, 2] <= floor + 0.18 * height
    if lower.sum() < 12:
        return
    minimum, maximum = np.percentile(vertices[lower, :2], (1, 99), axis=0)
    center = (minimum + maximum) / 2
    half_span = (maximum - minimum) / 2
    if half_span.min() < 1e-6:
        return
    floor_weight = 1 - smoothstep(floor, floor + 0.25 * height, vertices[:, 2])
    radial = np.clip(np.abs(vertices[:, :2] - center) / half_span, 0, 1)
    bevel = smoothstep(0.45, 1, np.linalg.norm(radial, axis=1))
    vertices[:, :2] -= 0.17 * (floor_weight * bevel)[:, None] * (vertices[:, :2] - center)
    vertices[:, 2] += height * floor_weight * (0.025 * radial[:, 0] ** 2 + 0.08 * radial[:, 1] ** 2)
    mesh.vertices = vertices


def match_face_colours(base, sampled, xy, confidence, face):
    if face is None:
        return base
    x, y, width, height = face
    across = np.abs((xy[:, 0] - x) / width - 0.5)
    down = (xy[:, 1] - y) / height
    cheek_area = (across > 0.12) & (across < 0.34) & (down > 0.44) & (down < 0.68)
    anchors = cheek_area & (confidence > 0.85)
    if np.count_nonzero(anchors) < 70:
        return base
    lab = cv2.cvtColor(base.astype(np.float32).reshape(-1, 1, 3), cv2.COLOR_RGB2LAB)[:, 0]
    target_lab = cv2.cvtColor(sampled[anchors].astype(np.float32).reshape(-1, 1, 3), cv2.COLOR_RGB2LAB)[:, 0]
    typical = np.median(lab[anchors], axis=0)
    delta = np.clip(np.median(target_lab - lab[anchors], axis=0), [-13, -12, -14], [13, 12, 14])
    similarity = np.linalg.norm((lab - typical) / [32, 24, 26], axis=1)
    face_area = smoothstep(0.13, 0.33, down) * (1 - smoothstep(0.96, 1.22, down))
    face_area *= 1 - smoothstep(0.36, 0.66, across)
    influence = face_area * (1 - smoothstep(0.40, 1.2, similarity))
    lab += influence[:, None] * delta
    return cv2.cvtColor(lab.reshape(-1, 1, 3), cv2.COLOR_LAB2RGB)[:, 0]


def srgb_to_linear(colour):
    return np.where(colour <= 0.04045, colour / 12.92, ((colour + 0.055) / 1.055) ** 2.4)


def reference_pixels(image, xy):
    coordinates = ((xy + 0.5) * (np.asarray(image.shape[1::-1]) / 512) - 0.5)[:, ::-1].T
    return np.column_stack([
        map_coordinates(channel.astype(np.float32) / 255, coordinates, order=1, mode="constant")
        for channel in np.moveaxis(image, -1, 0)
    ])


def apply_portrait_texture(mesh, alignment, source_image=None):
    reference, scale, offset, face = alignment
    source = reference if source_image is None else np.asarray(source_image.convert("RGBA"))
    texture_size = 2048 if max(source.shape[:2]) > 1024 else 1024
    vertices = mesh.vertices
    projection = project_front(vertices)
    depth, projected = rasterize(mesh.faces, projection * scale + offset, vertices[:, [0]], 512, True)

    atlas = xatlas.Atlas()
    atlas.add_mesh(vertices, mesh.faces)
    options = xatlas.PackOptions()
    options.resolution = texture_size
    options.padding = 6
    options.bilinear = True
    atlas.generate(pack_options=options)
    mapping, indices, uv = atlas[0]
    atlas_xy = np.column_stack((uv[:, 0], 1 - uv[:, 1])) * texture_size - 0.5
    vertex_colours = smooth_side_colours(mesh)
    attributes = np.column_stack((vertices, mesh.vertex_normals[:, 0], vertex_colours))
    surface, covered = rasterize(indices, atlas_xy, attributes[mapping], texture_size)
    if not covered.any():
        return None

    points = surface[covered]
    sample_xy = project_front(points[:, :3]) * scale + offset
    coordinates = sample_xy[:, ::-1].T
    front_depth = map_coordinates(depth[..., 0], coordinates, order=1, mode="constant")
    front_surface = map_coordinates(projected.astype(np.float32), coordinates, order=1, mode="constant")
    sampled = reference_pixels(source, sample_xy)
    visible = 1 - smoothstep(0.012, 0.045, front_depth - points[:, 0])
    facing = smoothstep(0.25, 0.75, points[:, 3])
    if face is not None:
        mouth_weight = mouth_region(sample_xy, face)
        facing += (smoothstep(0.04, 0.5, points[:, 3]) - facing) * mouth_weight
    weight = (
        facing
        * smoothstep(0.55, 0.98, sampled[:, 3])
        * smoothstep(0.80, 0.99, front_surface)
        * visible
    )[:, None]

    sampled = sampled[:, :3]
    base = match_face_colours(points[:, 4:7], sampled, sample_xy, weight[:, 0], face)
    colour = (srgb_to_linear(sampled) * weight + srgb_to_linear(base) * (1 - weight)).clip(0, 1)
    srgb = np.where(colour <= 0.0031308, 12.92 * colour, 1.055 * colour ** (1 / 2.4) - 0.055)
    pixels = np.zeros((texture_size, texture_size, 3), dtype=np.uint8)
    pixels[covered] = np.rint(srgb * 255).astype(np.uint8)
    nearest = distance_transform_edt(~covered, return_distances=False, return_indices=True)
    texture = Image.fromarray(pixels[nearest[0], nearest[1]])
    material = trimesh.visual.material.PBRMaterial(
        name="Textura do retrato",
        baseColorTexture=texture,
        metallicFactor=0.0,
        roughnessFactor=0.9,
    )
    return trimesh.Trimesh(
        vertices=vertices[mapping],
        faces=indices,
        vertex_normals=mesh.vertex_normals[mapping],
        visual=trimesh.visual.texture.TextureVisuals(uv=uv, material=material),
        process=False,
    )
