# Receta de PyInstaller para armar el ejecutable de la interfaz gráfica.
#
# Desde la raíz del repo:
#     uv run --with pyinstaller pyinstaller empaquetado/fmr_toolkit.spec --noconfirm
# Resultado: dist/FMR_toolkit/  (en macOS además dist/FMR_toolkit.app)
#
# El ejecutable se arma para el sistema donde se corre este comando:
# el de Windows se arma en Windows, el de macOS en macOS.

import os
import sys

from PyInstaller.utils.hooks import copy_metadata

# Raíz del repo (la carpeta que contiene empaquetado/ y fmrtoolkit/). El código del toolkit se
# toma de acá y no de la instalación: con `uv sync` / `pip install -e .` el toolkit queda
# instalado en modo editable, que PyInstaller no sabe seguir.
RAIZ = os.path.abspath(os.path.join(SPECPATH, '..'))

# Textos de la interfaz (gui/i18n/*.json)
datos = [(os.path.join(RAIZ, 'fmrtoolkit', 'gui', 'i18n', '*.json'), os.path.join('fmrtoolkit', 'gui', 'i18n'))]
try:
    datos += copy_metadata('fmrtoolkit')      # para que el reporte de errores sepa la versión
except Exception:
    pass                                       # toolkit no instalado: el reporte dirá "unknown"

a = Analysis(
    [os.path.join(SPECPATH, 'lanzador.py')],
    pathex=[RAIZ],
    binaries=[],
    datas=datos,
    # Módulos que se cargan "por nombre" y PyInstaller no detecta solo:
    #  - backends de matplotlib para guardar PDF/SVG/PS (savefig) y la ventana de gráficos (Tk)
    #  - el puente entre Pillow y Tk que usa la barra de herramientas de matplotlib
    hiddenimports=['matplotlib.backends.backend_agg', 'matplotlib.backends.backend_pdf',
                   'matplotlib.backends.backend_svg', 'matplotlib.backends.backend_ps',
                   'matplotlib.backends.backend_tkagg', 'PIL.ImageTk', 'PIL._tkinter_finder'],
    excludes=['IPython', 'jupyter', 'notebook', 'pytest',
              'PyQt5', 'PyQt6', 'PySide2', 'PySide6'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FMR_toolkit',
    console=False,          # sin ventana negra de consola
    upx=False,              # sin compresión UPX: menos falsos positivos de antivirus
)

coll = COLLECT(exe, a.binaries, a.datas, name='FMR_toolkit', upx=False)

if sys.platform == 'darwin':
    app = BUNDLE(coll, name='FMR_toolkit.app', bundle_identifier='org.fmrtoolkit.gui')
