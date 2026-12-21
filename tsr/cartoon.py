"""Local portrait stylisation for the TripoSR input workflow."""

import cv2
import numpy as np
from PIL import Image, ImageOps


def prepare_photo(photo: Image.Image, max_size=1600) -> Image.Image:
    image = ImageOps.exif_transpose(photo).convert("RGBA")
    image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    return image


def find_front_face(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    min_face = max(30, round(rgb.shape[1] * 0.22))
    faces = cascade.detectMultiScale(cv2.equalizeHist(gray), 1.1, 5, minSize=(min_face, min_face))
    return tuple(faces[0]) if len(faces) == 1 else None


def restore_shoulders(photo: Image.Image, subject: Image.Image) -> Image.Image:
    """Recover a separable garment attached to a portrait when rembg drops it."""
    if photo.getchannel("A").getextrema()[0] < 255:
        return subject
    alpha = np.asarray(subject.getchannel("A"))
    height, width = alpha.shape
    if np.mean(alpha[int(0.9 * height):] > 128) > 0.2:
        return subject

    rgb = np.asarray(photo.convert("RGB"))
    face = find_front_face(rgb)
    if face is None:
        return subject
    x, y, face_width, face_height = face
    center = x + face_width // 2
    shoulders_from = y + round(0.88 * face_height)
    if y + 1.25 * face_height >= height:
        return subject

    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    rows, columns = np.ogrid[:height, :width]
    from_center = np.abs(columns - center)
    # Sample both sides of the chest so buttons, a zip or exposed skin in the middle do not set the fabric colour.
    sample_area = (
        (rows >= 0.91 * height) & (rows < 0.98 * height)
        & (from_center > 0.14 * face_width) & (from_center < 0.43 * face_width)
    )
    clothing = lab[sample_area]
    if not clothing.size:
        return subject
    colour = np.median(clothing, axis=0)
    # Give hue more weight than brightness so folds and shadows remain part of the garment.
    distance = np.linalg.norm((lab - colour) * [0.26, 1, 1], axis=-1)
    spread = float(np.percentile(distance[sample_area], 86))
    if spread > 18:
        return subject

    background = (alpha < 16) & (rows < shoulders_from)
    if not background.any():
        return subject
    tolerance = float(np.clip(spread + 6, 10, 19))
    if np.percentile(distance[background], 25) <= tolerance:
        return subject

    possible = (distance <= tolerance).astype(np.uint8)
    possible[:shoulders_from, :] = 0
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    possible = cv2.morphologyEx(possible, cv2.MORPH_CLOSE, kernel)
    _, labels = cv2.connectedComponents(possible)
    seed_labels = labels[sample_area]
    counts = np.bincount(seed_labels.ravel())
    counts[0] = 0
    original = (alpha >= 128).astype(np.uint8)
    garment = np.zeros_like(original)
    recovered_seeds = 0
    for component in np.flatnonzero(counts >= 0.12 * seed_labels.size):
        area = (labels == component).astype(np.uint8)
        if (cv2.dilate(area, kernel) & original).any():
            garment |= area
            recovered_seeds += counts[component]
    if recovered_seeds < 0.55 * seed_labels.size:
        return subject

    feathered = cv2.GaussianBlur(garment * 255, (5, 5), 1.0)
    recovered = photo.copy()
    recovered.putalpha(Image.fromarray(np.maximum(alpha, feathered)))
    return recovered


def cartoonize(photo: Image.Image) -> Image.Image:
    """Keep the original proportions and alpha while simplifying colour and detail."""
    photo = photo.convert("RGBA")
    neutral = Image.new("RGBA", photo.size, (128, 128, 128, 255))
    rgb = np.asarray(Image.alpha_composite(neutral, photo).convert("RGB"))
    work_scale = min(1.0, 480 / max(photo.size))
    work_size = tuple(max(1, round(dimension * work_scale)) for dimension in photo.size)
    work = cv2.resize(rgb, work_size, interpolation=cv2.INTER_AREA)
    smooth = cv2.pyrMeanShiftFiltering(work, sp=11, sr=24, maxLevel=1)
    smooth = cv2.bilateralFilter(smooth, 9, 36, 7)

    lab = cv2.cvtColor(smooth, cv2.COLOR_RGB2LAB)
    light = lab[..., 0].astype(np.float32)
    band_size = 15
    band = light / band_size
    fraction = band - np.floor(band)
    transition = np.clip((fraction - 0.22) / 0.56, 0, 1)
    transition = transition * transition * (3 - 2 * transition)
    bands = (np.floor(band) + transition) * band_size
    lab[..., 0] = np.rint(0.67 * bands + 0.33 * light).clip(0, 255).astype(np.uint8)
    palette = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)

    gray = cv2.cvtColor(smooth, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 40, 90, L2gradient=True)
    ink = cv2.GaussianBlur(edges.astype(np.float32) / 255, (3, 3), 0.55)[..., None]
    shaded = cv2.addWeighted(palette, 0.93, work, 0.07, 0)
    outlined = np.rint(shaded * (1 - 0.29 * ink)).astype(np.uint8)
    outlined = cv2.resize(outlined, photo.size, interpolation=cv2.INTER_CUBIC)
    output = Image.fromarray(outlined)
    output.putalpha(photo.getchannel("A"))
    return output
