"""Lanzador de KASAII instalado con el instalador de Windows (KASAII-Setup-x64.exe).

Lo abren los iconos con el pythonw incluido: «python\\pythonw.exe KASAII.pyw open».
Marca KASAII como empaquetado (el botón «Actualizar» abre la página de la release) y se da a sí mismo
como lanzador, para que los iconos y los reinicios de KASAII vuelvan siempre aquí.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["KASAII_PACKAGED"] = "1"
os.environ["KASAII_LAUNCHER"] = os.path.abspath(__file__)
os.environ.setdefault("PYTHONNOUSERSITE", "1")
sys.path.insert(0, os.path.join(HERE, "app"))

from kasaii.cli import main  # noqa: E402

sys.exit(main(sys.argv[1:] or ["open"]))
