"""Lectura de espectros y de tablas de resultados (.txt, .dat, ...)."""

import os

import numpy as np


def detectar_separador(ruta, skiprows=0, encoding='latin1'):
    """Separador de columnas de un archivo de texto, mirando la primera línea de datos.

    ';' o ',' si aparecen en esa línea; si no, None (espacios o tabulaciones).
    """
    with open(ruta, encoding=encoding) as archivo:
        for i, linea in enumerate(archivo):
            if i < skiprows or not linea.strip():
                continue
            if ';' in linea:
                return ';'
            return ',' if ',' in linea else None
    return None


def leer_columnas(ruta, columnas, skiprows=0, encoding='latin1'):
    """Lee las columnas pedidas de un archivo de texto (.txt, .dat, .csv, ...).

    ruta     : archivo a leer
    columnas : números de columna, empezando en 0. Ej.: (0, 1) -> campo e intensidad
    skiprows : líneas de encabezado que se saltean
    El separador (coma, punto y coma, espacios o tabulaciones) se detecta solo.
    Devuelve un array por columna pedida, en el mismo orden.
    """
    separador = detectar_separador(ruta, skiprows, encoding)
    datos = np.loadtxt(ruta, delimiter=separador, skiprows=skiprows, encoding=encoding, ndmin=2)
    n = datos.shape[1]
    for c in columnas:
        if not 0 <= c < n:
            raise ValueError(f'{os.path.basename(ruta)} tiene {n} columnas (de la 0 a la {n - 1}): '
                             f'no existe la columna {c}.')
    return tuple(datos[:, c] for c in columnas)
