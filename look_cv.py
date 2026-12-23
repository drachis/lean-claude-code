"""What looks different between two moments of a game, with OpenCV. Apart from bot.py, so that only a comparison needs the package."""
import cv2
import numpy as np

FAR = 28                # of 255: how different a pixel has to be
EDGE = 1.0              # how different the shape around a pixel has to be, in spreads of its surroundings
LEAST = 60              # pixels: smaller changes are left out


def shape(picture: np.ndarray) -> np.ndarray:
    """The picture without its light: how each pixel stands out from what is around it. Darker, tinted or in soft shade gives the same."""
    g = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY).astype(np.float32)
    mean = cv2.blur(g, (31, 31))
    spread = np.sqrt(np.maximum(cv2.blur(g * g, (31, 31)) - mean * mean, 0))
    return (g - mean) / (spread + 6)


def apart(a: list, b: list, far: float) -> np.ndarray:
    """Where no picture of a is like any picture of b, and by more than either side moves by itself."""
    most = lambda d: d.max(axis=2) if d.ndim == 3 else d
    least = np.min([most(cv2.absdiff(x, y)) for x in a for y in b], axis=0).astype(np.float32)
    own = np.max([most(np.max(s, axis=0).astype(np.float32) - np.min(s, axis=0)) for s in (a, b)], axis=0)
    return ((least > far) & (least > own / 2)).astype(np.uint8) * 255


def boxes(mask: np.ndarray) -> list[list[int]]:
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    found = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    return sorted((list(map(int, cv2.boundingRect(c))) for c in found if cv2.contourArea(c) >= LEAST), key=lambda r: -r[2] * r[3])


def changed(before: list[str], after: list[str]) -> list[tuple[list[int], str]]:
    """([x, y, w, h], kind), the largest first, of what is in no picture of before as it is in any picture of after. Each side is a few
    pictures a moment apart, so a waving tree, seen in several of its places, is no change. kind: shape, colour (the same shape in another
    colour), or light (most of the picture in another colour, told once)."""
    a, b = ([cv2.GaussianBlur(cv2.imread(f), (5, 5), 0) for f in side] for side in (before, after))
    h, w = b[0].shape[:2]
    if a[0].shape != b[0].shape:
        return [([0, 0, w, h], "shape")]
    colour = apart(a, b, FAR)
    other = cv2.morphologyEx(apart([shape(x) for x in a], [shape(x) for x in b], EDGE), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    out = [(r, "shape") for r in boxes(other)]
    if np.count_nonzero(colour) > w * h * 0.4:
        return [([0, 0, w, h], "light"), *out]
    for x, y, bw, bh in boxes(other):
        colour[y:y + bh, x:x + bw] = 0
    return out + [(r, "colour") for r in boxes(colour)]


def show(before: str, after: str, boxes: list[list[int]], to: str) -> None:
    """Before and after, side by side, with the changes marked."""
    pair = [cv2.imread(f) for f in (before, after)]
    for p in pair:
        for x, y, w, h in boxes:
            cv2.rectangle(p, (x - 3, y - 3), (x + w + 3, y + h + 3), (0, 0, 255), 2)
    cv2.imwrite(to, cv2.resize(np.hstack(pair), None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 80])
