"""Wing textures for the animation: four categories, each with its own colour and venation."""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

COLOURS = {"amber": (217, 164, 65), "teal": (47, 179, 163), "magenta": (194, 69, 156), "blue": (63, 127, 217)}
VEINS = {"amber": 5, "teal": 6, "magenta": 7, "blue": 6}
CROSS = {"amber": [0.45], "teal": [0.4, 0.62], "magenta": [0.55], "blue": [0.35, 0.5, 0.7]}


def wing(colour, n_veins, cross, w=1024, h=320):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    L, H = w * 0.94, h * 0.42

    def half(t):
        return H * math.sin(math.pi * min(1, t * 1.12)) ** 0.6 * (0.35 + 0.65 * t)

    def P(t, v):
        return (w * 0.03 + t * L, h / 2 + v)

    edge = [P(k / 99, half(k / 99)) for k in range(100)] + [P(k / 99, -half(k / 99)) for k in range(99, -1, -1)]
    r, g, b = colour
    d.polygon(edge, fill=(r, g, b, 150))
    veins = []
    for i in range(n_veins):
        v0 = -0.8 + 1.6 * i / (n_veins - 1)
        pts = [P(t, v0 * half(t) * 0.9) for t in [0.05 + 0.88 * k / 40 for k in range(41)]]
        veins.append(pts)
        d.line(pts, fill=(int(r * 0.35), int(g * 0.35), int(b * 0.35), 255), width=7)
    for c in cross:
        k = int(c * 40)
        d.line([veins[1][k], veins[-2][k]], fill=(int(r * 0.35), int(g * 0.35), int(b * 0.35), 255), width=6)
    d.line(edge, fill=(int(r * 0.5), int(g * 0.5), int(b * 0.5), 255), width=5)
    return img.filter(ImageFilter.GaussianBlur(1.0))


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "textures"
    os.makedirs(out, exist_ok=True)
    for name, col in COLOURS.items():
        wing(col, VEINS[name], CROSS[name]).save(os.path.join(out, f"wing_{name}.png"))
    print("saved", out)
