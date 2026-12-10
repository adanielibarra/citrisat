"""Which fruit the plugin shows (orange by default, or lemon).

The choice only changes the artwork, the toolbar icon and the closing line of
the credits; the analysis is the same for both. The image files are used as
they are, only scaled on screen.
"""

import os

PLUGIN_DIR = os.path.dirname(os.path.dirname(__file__))
FRUITS = {
    "naranja": os.path.join(PLUGIN_DIR, "art", "naranja_tierra.png"),
    "limon": os.path.join(PLUGIN_DIR, "art", "limon_tierra.png"),
}
DEFAULT = "naranja"
KEY = "CitriSat/fruit"
_listeners = []


def current():
    try:
        from qgis.core import QgsSettings
        v = QgsSettings().value(KEY, DEFAULT)
    except Exception:
        v = DEFAULT
    return v if v in FRUITS else DEFAULT


def other(fruit=None):
    return "limon" if (fruit or current()) == "naranja" else "naranja"


def image(fruit=None):
    return FRUITS[fruit or current()]


def set_fruit(fruit):
    if fruit not in FRUITS:
        return
    from qgis.core import QgsSettings
    QgsSettings().setValue(KEY, fruit)
    for cb in list(_listeners):
        try:
            cb(fruit)
        except RuntimeError:      # widget already deleted
            _listeners.remove(cb)


def toggle():
    set_fruit(other())


def on_change(cb):
    _listeners.append(cb)


def off_change(cb):
    if cb in _listeners:
        _listeners.remove(cb)
