"""Shared helpers for the Processing algorithms: plots from a feature
source, as WGS84 WKT, UTM centroids and a point inside each plot."""

from qgis.core import (QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                       QgsFeatureRequest, QgsProcessingException)

from ..core.i18n import tr

WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")


def utm_crs(lon, lat):
    zone = int((lon + 180) // 6) + 1
    return QgsCoordinateReferenceSystem(
        "EPSG:%d" % ((32600 if lat >= 0 else 32700) + zone))


def plots(source, field, context):
    """[(parcel_id, geometry in EPSG:4326)] from a feature source.
    Raises on duplicated ids or no geometry."""
    xf = QgsCoordinateTransform(source.sourceCrs(), WGS84,
                                context.transformContext())
    out, seen = [], set()
    for f in source.getFeatures(QgsFeatureRequest()):
        if not f.hasGeometry() or f.geometry().isEmpty():
            continue
        g = f.geometry()
        g.transform(xf)
        pid = f[field] if field else f.id()
        if pid in seen:
            raise QgsProcessingException(tr("ix.err.dup", field, pid))
        seen.add(pid)
        out.append((pid, g))
    if not out:
        raise QgsProcessingException(tr("ix.err.none"))
    return out


def centroids_and_points(plot_list, context):
    """({pid: (x, y) metres in UTM}, {pid: (lon, lat) inside the plot})."""
    pts_ll = {str(p): g.pointOnSurface().asPoint() for p, g in plot_list}
    cents_ll = {str(p): g.centroid().asPoint() for p, g in plot_list}
    lon = sum(c.x() for c in cents_ll.values()) / len(cents_ll)
    lat = sum(c.y() for c in cents_ll.values()) / len(cents_ll)
    to_utm = QgsCoordinateTransform(WGS84, utm_crs(lon, lat),
                                    context.transformContext())
    cents = {}
    for p, c in cents_ll.items():
        q = to_utm.transform(c)
        cents[p] = (q.x(), q.y())
    return cents, {p: (q.x(), q.y()) for p, q in pts_ll.items()}
