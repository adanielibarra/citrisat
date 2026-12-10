"""CitriSat provider for the Processing toolbox."""

import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithms import ALGORITHMS, ICON


class CitriSatProvider(QgsProcessingProvider):
    def id(self):
        return "citrisat"

    def name(self):
        return "CitriSat"

    def longName(self):  # noqa: N802
        return "CitriSat"

    def icon(self):
        from ..core import fruit
        return QIcon(fruit.image())

    def loadAlgorithms(self):  # noqa: N802
        for alg in ALGORITHMS:
            self.addAlgorithm(alg())
