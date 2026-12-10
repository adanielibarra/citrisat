"""QGIS 3 / QGIS 4 (Qt5 / Qt6) compatibility for QGIS enums.

Qt enums are written scoped in the code (Qt.AlignmentFlag.AlignCenter),
which works with PyQt5 5.15 and PyQt6. QGIS's own enums changed place
between versions (QgsProcessing.SourceType, later Qgis.ProcessingSourceType,
etc.), so they are read here: the scoped name first (QGIS 4 and recent
QGIS 3), else the flat name (QGIS 3.28).
"""


def qenum(owner, scope, name):
    """owner.scope.name if it exists, else owner.name."""
    scoped = getattr(owner, scope, None)
    if scoped is not None and hasattr(scoped, name):
        return getattr(scoped, name)
    return getattr(owner, name)
