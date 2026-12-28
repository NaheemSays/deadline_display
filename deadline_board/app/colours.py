"""The colours a type tag can have, shared by the picture, the pages and the workbook.

An e-paper screen has a few inks and nothing in between. A mixed colour is two of the inks side
by side, pixel by pixel, which the eye blends into one colour at reading distance: half and half
in a chequer, or one pixel in every four of the second ink. A web page or a workbook simply
shows the blend.
"""
PLAIN_COLOURS = ["White", "Red", "Black", "Blue", "Green", "Yellow"]        # the six inks, White being the paper
# name: (main ink, second ink, how many pixels in every four are the second ink)
MIXES = {
    "Gold": ("yellow", "red", 1),
    "Amber": ("red", "yellow", 2),
    "Orange": ("red", "yellow", 1),
    "Pink": ("red", "paper", 2),
    "Purple": ("red", "blue", 2),
    "Light blue": ("blue", "paper", 2),
    "Light green": ("green", "paper", 2),
    "Lime": ("green", "yellow", 2),
    "Teal": ("blue", "green", 2),
    "Grey": ("black", "paper", 2),
    "Brown": ("red", "green", 2),
    "Maroon": ("red", "black", 2),
    "Navy": ("blue", "black", 2),
    "Dark green": ("green", "black", 2),
    "Olive": ("yellow", "black", 2),
    "Cream": ("yellow", "paper", 2),
}
TAG_COLOURS = PLAIN_COLOURS + list(MIXES)
# by the name used in drawing, which is the colour's name in small letters
MIX_INKS = {name.lower(): (a, b) for name, (a, b, _) in MIXES.items()}
MIX_SHARE = {name.lower(): share for name, (_, _, share) in MIXES.items()}
LIGHTNESS = {"paper": 5, "yellow": 4, "green": 3, "red": 2, "blue": 1, "black": 0}
# a likeness of each ink for a web page or a workbook; the mixed colours are added below
WEB_INK = {"White": "#fff", "Red": "#b4281e", "Black": "#1c1c1c", "Blue": "#1f4e9e", "Green": "#2a7341",
           "Yellow": "#f0de3c"}


def _rgb(colour):
    h = colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _light(v):
    """One channel of a colour, 0 to 255, as the amount of light it stands for, 0 to 1."""
    v /= 255.0
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _channel(light):
    v = 12.92 * light if light <= 0.0031308 else 1.055 * light ** (1 / 2.4) - 0.055
    return max(0, min(255, int(round(255 * v))))


def blend(a, b, share=2):
    """The colour two inks make side by side, the second on `share` pixels in every four.

    The eye adds up the light from neighbouring pixels, so the sum is done on light itself and
    not on the stored values: black and white in a chequer look light grey, not mid grey.
    """
    return tuple(_channel((_light(x) * (4 - share) + _light(y) * share) / 4) for x, y in zip(a, b))


def _shown(ink):
    return "White" if ink == "paper" else ink.capitalize()


for _name, (_a, _b, _share) in MIXES.items():
    WEB_INK[_name] = "#%02x%02x%02x" % blend(_rgb(WEB_INK[_shown(_a)]), _rgb(WEB_INK[_shown(_b)]), _share)


def _brightness(colour):
    r, g, b = (_light(v) for v in _rgb(WEB_INK[colour]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# white lettering where it stands out more than black would: on the darker colours
_DARK = {name.lower(): _brightness(name) < 0.18 for name in TAG_COLOURS}
_DARK["paper"] = False


def dark(colour):
    """Whether a tag background needs white lettering. Takes a colour's name or its drawing name."""
    return _DARK.get((colour or "").lower(), True)
