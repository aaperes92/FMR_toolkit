"""Punto de entrada del ejecutable (PyInstaller). Hace lo mismo que `python -m fmrtoolkit.gui`."""

import multiprocessing

import matplotlib

matplotlib.use('Agg')       # igual que en fmrtoolkit/gui/__main__.py: antes de importar el toolkit

from fmrtoolkit.gui.app import main  # noqa: E402

if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
