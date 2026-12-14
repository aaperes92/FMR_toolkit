"""Variación angular del ancho de línea FMR de una monocapa, separado en contribuciones.

Para cada ángulo del campo se calcula el campo de resonancia Hr con Smit-Beljers
(misma energía libre y misma matriz que single_layer.py) y, a partir de él:

    ΔH_total = dH0 + ΔH_Gilbert + ΔH_TMS + ΔH_M + ΔH_θ      (IP)
    ΔH_total = dH0 + ΔH_Gilbert + ΔH_M + ΔH_θ               (OP)

Todo se calcula de forma numérica desde la energía libre del repo (e_libre_IP_1L,
e_libre_OP_1L) y la matriz matriz_1capa; no hay fórmulas analíticas de Hr.

Precisión: las contribuciones inhomogéneas son derivadas de Hr, así que Hr se busca con
brentq (xtol = 1e-9 Oe) y el equilibrio de M con brentq sobre dE/dφ, en lugar de la
interpolación lineal en una grilla de campos de single_layer.py.

Unidades CGS (Oe, emu/cm³, erg/cm³). Frecuencia en Hz. Ángulos en grados en la entrada y
la salida, en radianes en los cálculos internos. Anchos pico a pico (FWHM/√3), como los
guarda fit_positive.
"""

import os
import time
from functools import lru_cache

import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import brentq, minimize_scalar
from sympy import diff, lambdify, pi, symbols

from fmrtoolkit.core.io import leer_columnas
from fmrtoolkit.theory.free_energy import e_libre_IP_1L, e_libre_OP_1L
from fmrtoolkit.theory.smit_beljers import matriz_1capa

# ==================================================
# CONSTANTES NUMÉRICAS
# ==================================================

GAMMA_POR_G = 8794000          # γ = GAMMA_POR_G·g  (rad s⁻¹ Oe⁻¹), como en smit_beljers.py

GRILLA_PHI = np.deg2rad(np.arange(0, 360, 1.0))   # búsqueda gruesa del equilibrio (toda la vuelta)
PASO_PHI = np.deg2rad(1.0)
XTOL_PHI = 1e-13               # rad, refinamiento del equilibrio (raíz de dE/dφ)

XTOL_HR = 1e-9                 # Oe, brentq de Hr
RTOL = 1e-15                   # tolerancia relativa de brentq (el mínimo que acepta scipy es 4·eps)
N_PARRILLA_HR = 200            # campos de la parrilla gruesa que encierra la resonancia
MARGEN_HR = 500                # Oe por encima de la estimación del Hr máximo

DH_DERIVADA = 0.1              # Oe, paso de la diferencia centrada de ∂ω_r/∂H (Gilbert)
DELTA_ANGULO = 1e-4            # rad, paso de ∂Hr/∂(ángulo del campo) (mosaicidad)
DELTA_M_RELATIVO = 1e-4        # paso de ∂Hr/∂M, relativo a magn

DAMP_MAXIMO = 0.3              # por encima se avisa: el autovalor amortiguado deja de ser fiable
PASO_BARRIDO_DEFASAJE = 1.0    # grados, barrido grueso del defasaje automático


# ==================================================
# MODELO SIMBÓLICO (se arma una sola vez por geometría)
# ==================================================

@lru_cache(maxsize=None)
def _preparar_modelo(geometria):
    """Energía, derivada y matriz de Smit-Beljers lambdificadas, una sola vez por geometría.

    geometria : 'IP' (campo en el plano, e_libre_IP_1L) u 'OP' (campo fuera del plano,
                e_libre_OP_1L)

    El ángulo del campo, la magnetización, el damping, g y (en IP) Hu, Hc y beta quedan
    como símbolos, así ningún ángulo ni parámetro vuelve a llamar a sympy.
    En IP, Ku = magn·Hu/2 y Kc = magn·Hc/2: al variar magn quedan fijos los campos Hu y Hc.
    La magnetización está en el plano de rotación (θ = 90°) en las dos geometrías.

    Devuelve un diccionario con:
        'geometria'
        'energia'(angmagn, h, angcamp, magn, *extra)            erg/cm³
        'dE_dphi'(angmagn, h, angcamp, magn, *extra)            erg/cm³ por rad
        'K'(angmagn, h, angcamp, magn, damp, *extra)            matriz 2x2 sin la frecuencia
        'C'(g)                                                  matriz 2x2 que multiplica a ω
    con extra = (Hu, Hc, beta) en IP (Oe, Oe, rad) y extra = () en OP.
    La matriz de Smit-Beljers es m = ω·C + K; las frecuencias son los autovalores de −C⁻¹K.
    """
    angmagn, angazimut, h, angcamp, frec = symbols('angmagn, angazimut, h, angcamp, frec')
    magn, damp, g = symbols('magn, damp, g')

    if geometria == 'IP':
        Hu, Hc, beta = symbols('Hu, Hc, beta')
        extra = (Hu, Hc, beta)
        Elibre = e_libre_IP_1L(angazimut, angmagn, h, angcamp, magn, magn*Hc/2, magn*Hu/2, beta)
    elif geometria == 'OP':
        extra = ()
        Elibre = e_libre_OP_1L(angazimut, angmagn, h, angcamp, magn)
    else:
        raise ValueError(f"geometria tiene que ser 'IP' u 'OP', no {geometria!r}.")

    m = matriz_1capa(Elibre, angazimut, angmagn, frec, magn, g, damp=damp)

    # Las derivadas ya están tomadas: recién ahora se fija M en el plano de rotación
    en_plano = {angazimut: pi/2}
    E = Elibre.subs(en_plano)
    args = (angmagn, h, angcamp, magn) + extra

    return {
        'geometria': geometria,
        'energia': lambdify(args, E, 'numpy'),
        'dE_dphi': lambdify(args, diff(E, angmagn), 'numpy'),
        'K': lambdify((angmagn, h, angcamp, magn, damp) + extra,
                      m.subs(frec, 0).subs(en_plano), 'numpy'),
        'C': lambdify((g,), m.diff(frec), 'numpy'),
    }


# ==================================================
# EQUILIBRIO, FRECUENCIA Y CAMPO DE RESONANCIA
# ==================================================

def _equilibrio(modelo, campo, ang_campo, magn, extra):
    """Ángulo de equilibrio de M (rad) en el plano de rotación.

    modelo    : diccionario de _preparar_modelo
    campo     : módulo del campo (Oe)
    ang_campo : ángulo del campo (rad)
    magn      : magnetización (emu/cm³)
    extra     : (Hu, Hc, beta) en IP, () en OP

    Mínimo global en una grilla de 1° en toda la vuelta, refinado con brentq sobre dE/dφ
    (precisión ~1e-13 rad). Si dE/dφ no cambia de signo alrededor del mínimo de la grilla
    (caso degenerado), se refina con minimize_scalar.
    """
    energia = modelo['energia'](GRILLA_PHI, campo, ang_campo, magn, *extra)
    phi0 = GRILLA_PHI[np.argmin(energia)]
    a, b = phi0 - PASO_PHI, phi0 + PASO_PHI

    def derivada(phi):
        return modelo['dE_dphi'](phi, campo, ang_campo, magn, *extra)

    if derivada(a) < 0 < derivada(b):
        return brentq(derivada, a, b, xtol=XTOL_PHI, rtol=RTOL)

    return minimize_scalar(lambda phi: modelo['energia'](phi, campo, ang_campo, magn, *extra),
                           bounds=(a, b), method='bounded', options={'xatol': 1e-12}).x


def _omega(modelo, campo, ang_campo, magn, g, extra, damp=0.0):
    """Autovalor (complejo, rad/s) del modo uniforme y ángulo de equilibrio de M (rad).

    damp : damping de Gilbert α. Con damp = 0 el autovalor es real (la frecuencia); con
           damp > 0 vale ω_r + iΓ (Γ = semiancho en frecuencia).
    El resto de los parámetros como en _equilibrio; g es el factor g.
    Se toma el autovalor de mayor parte real (el de frecuencia positiva).
    """
    phi = _equilibrio(modelo, campo, ang_campo, magn, extra)
    C_inv = np.linalg.inv(np.array(modelo['C'](g), dtype=complex))
    K = np.array(modelo['K'](phi, campo, ang_campo, magn, damp, *extra), dtype=complex)
    raices = np.linalg.eigvals(-C_inv @ K)
    return raices[np.argmax(raices.real)], phi


def _campo_maximo(modelo, magn, g, frecuencia, extra):
    """Cota superior (Oe) para buscar la resonancia: ω/γ + 4πM + 2(|Hu|+|Hc|) + MARGEN_HR."""
    anisotropia = 2*(abs(extra[0]) + abs(extra[1])) if modelo['geometria'] == 'IP' else 0
    return 2*np.pi*frecuencia/(GAMMA_POR_G*g) + 4*np.pi*magn + anisotropia + MARGEN_HR


def _campo_resonancia(modelo, ang_campo, magn, g, frecuencia, extra, H_estimado=None):
    """Campo de resonancia Hr (Oe) y ángulo de equilibrio de M en Hr (rad).

    modelo     : diccionario de _preparar_modelo
    ang_campo  : ángulo del campo (rad)
    magn       : magnetización (emu/cm³)
    g          : factor g
    frecuencia : frecuencia de medición (Hz)
    extra      : (Hu, Hc, beta) en IP, () en OP
    H_estimado : Hr aproximado (Oe), por ejemplo el del ángulo vecino. Si se da, el intervalo
                 de brentq se busca alrededor de él (mucho más rápido); si no se encuentra,
                 se usa la parrilla completa.

    Hr es la raíz de Re ω(H) − 2π·frecuencia, sin damping, hallada con brentq
    (xtol = XTOL_HR). Con la parrilla completa (N_PARRILLA_HR campos entre 1 Oe y
    _campo_maximo) se toma el cruce ascendente de campo más alto (el modo saturado).
    Si no hay resonancia en ese rango devuelve (nan, nan).
    """
    objetivo = 2*np.pi*frecuencia

    def desajuste(H):
        return _omega(modelo, H, ang_campo, magn, g, extra)[0].real - objetivo

    def resolver(a, b):
        Hr = brentq(desajuste, a, b, xtol=XTOL_HR, rtol=RTOL)
        return Hr, _equilibrio(modelo, Hr, ang_campo, magn, extra)

    # 1) Intervalo alrededor de la estimación, ensanchándolo si hace falta
    if H_estimado is not None and np.isfinite(H_estimado) and H_estimado > 0:
        ancho = max(0.02*H_estimado, 20.0)
        for _ in range(6):
            a, b = max(H_estimado - ancho, 1.0), H_estimado + ancho
            if desajuste(a) < 0 < desajuste(b):
                return resolver(a, b)
            ancho *= 2

    # 2) Parrilla gruesa completa: último cruce ascendente
    campos = np.linspace(1.0, _campo_maximo(modelo, magn, g, frecuencia, extra), N_PARRILLA_HR)
    valores = np.array([desajuste(H) for H in campos])
    cruces = np.flatnonzero((valores[:-1] < 0) & (valores[1:] >= 0))
    if cruces.size == 0:
        return np.nan, np.nan
    i = cruces[-1]
    return resolver(campos[i], campos[i + 1])


# ==================================================
# CONTRIBUCIONES AL ANCHO DE LÍNEA
# ==================================================

def _ancho_gilbert(modelo, Hr, ang_campo, magn, g, damp, extra):
    """Ancho de Gilbert con arrastre, pico a pico (Oe), desde el autovalor complejo.

    modelo    : diccionario de _preparar_modelo
    Hr        : campo de resonancia (Oe), de _campo_resonancia
    ang_campo : ángulo del campo (rad)
    magn, g   : magnetización (emu/cm³) y factor g
    damp      : damping de Gilbert α (0 -> devuelve 0)
    extra     : (Hu, Hc, beta) en IP, () en OP

        ΔH_Gilbert (pp) = 2Γ / (√3 · ∂ω_r/∂H)

    Γ = |Im ω| del autovalor con damp = α, en Hr. ∂ω_r/∂H es la derivada TOTAL de la
    frecuencia sin damping (diferencia centrada con paso DH_DERIVADA, recalculando el
    equilibrio de M en cada campo): así entra el arrastre de M por el campo sin el factor
    1/cos(φ_M − φ_H). Es el resultado a primer orden en α; coincide con la Ec. 8 (Suhl)
    y, sin anisotropías o en los extremos de OP, con 2αω/(√3γ) = core.models.ancho_de_linea.
    Tomar ∂ω_r/∂H con damping agregaría un corrimiento de orden α² (0,2 % con α = 0,042)
    que depende de cómo se escribe el damping y no es medible.
    """
    if damp == 0:
        return 0.0
    gamma_semiancho = abs(_omega(modelo, Hr, ang_campo, magn, g, extra, damp)[0].imag)
    w_arriba = _omega(modelo, Hr + DH_DERIVADA, ang_campo, magn, g, extra)[0].real
    w_abajo = _omega(modelo, Hr - DH_DERIVADA, ang_campo, magn, g, extra)[0].real
    dw_dH = (w_arriba - w_abajo) / (2*DH_DERIVADA)
    return 2*gamma_semiancho / (np.sqrt(3)*dw_dH)


def _derivada_Hr(hr_de_p, p, delta):
    """Derivada de Hr respecto de un parámetro p, por diferencia centrada.

    hr_de_p : función p -> Hr (Oe), con los demás parámetros fijos
    p       : valor del parámetro donde se deriva
    delta   : paso (mismas unidades que p)

    Devuelve [Hr(p + δ) − Hr(p − δ)] / (2δ). Con Hr resuelto a XTOL_HR = 1e-9 Oe y
    δ = 1e-4, el error de redondeo es ~1e-5 Oe por unidad de p.
    """
    return (hr_de_p(p + delta) - hr_de_p(p - delta)) / (2*delta)


def _ancho_magnetizacion(modelo, Hr, ang_campo, magn, g, frecuencia, dM, extra):
    """Ensanchamiento por fluctuaciones de la magnetización: ΔH_M = |∂Hr/∂M|·dM (Oe).

    modelo     : diccionario de _preparar_modelo
    Hr         : campo de resonancia (Oe) en (ang_campo, magn); centra la búsqueda
    ang_campo  : ángulo del campo (rad)
    magn, g    : magnetización (emu/cm³) y factor g
    frecuencia : frecuencia de medición (Hz)
    dM         : dispersión de la magnetización (emu/cm³). 0 -> devuelve 0
    extra      : (Hu, Hc, beta) en IP, () en OP

    Se varía magn con los demás parámetros fijos, paso δ = DELTA_M_RELATIVO·magn.
    En IP quedan fijos los CAMPOS Hu y Hc (Ku = M·Hu/2 y Kc = M·Hc/2 cambian con M).
    En OP magn es la magnetización efectiva M_eff, así que dM es la dispersión de M_eff:
    en términos de 4πM_eff, Δ(4πM_eff) [Oe] = 4π·dM.
    """
    if dM == 0:
        return 0.0

    def hr_de_magn(m):
        return _campo_resonancia(modelo, ang_campo, m, g, frecuencia, extra, H_estimado=Hr)[0]

    return abs(_derivada_Hr(hr_de_magn, magn, DELTA_M_RELATIVO*magn)) * dM


def _ancho_mosaico(modelo, Hr, ang_campo, magn, g, frecuencia, dtheta_deg, extra):
    """Ensanchamiento por mosaicidad: ΔH_θ = |∂Hr/∂(ángulo del campo)|·dtheta (Oe).

    modelo     : diccionario de _preparar_modelo
    Hr         : campo de resonancia (Oe) en ang_campo; centra la búsqueda
    ang_campo  : ángulo del campo (rad)
    magn, g    : magnetización (emu/cm³) y factor g
    frecuencia : frecuencia de medición (Hz)
    dtheta_deg : dispersión angular (grados). 0 -> devuelve 0
    extra      : (Hu, Hc, beta) en IP, () en OP

    IP: dispersión del ángulo en el plano entre el campo y los ejes locales de anisotropía
    (todos rotan juntos); derivar respecto del ángulo del campo es lo mismo, cambiando el
    signo, que rotar los ejes. OP: dispersión de la normal local, derivando respecto del
    ángulo del campo con el plano. Paso δ = DELTA_ANGULO rad.
    Es un término de primer orden: se anula donde Hr es extremo (por ejemplo OP en 0° y 90°),
    aunque ahí la dispersión real aporte un término de segundo orden.
    """
    if dtheta_deg == 0:
        return 0.0

    def hr_de_angulo(angulo):
        return _campo_resonancia(modelo, angulo, magn, g, frecuencia, extra, H_estimado=Hr)[0]

    return abs(_derivada_Hr(hr_de_angulo, ang_campo, DELTA_ANGULO)) * np.deg2rad(dtheta_deg)


def _ancho_tms(ang_M, magn, g, frecuencia, G_tms, ang_tms):
    """Dispersión de dos magnones (TMS), solo en el plano (Oe).

    ang_M      : ángulo de equilibrio de M en el plano (rad)
    magn, g    : magnetización (emu/cm³) y factor g
    frecuencia : frecuencia de medición (Hz)
    G_tms      : intensidad del TMS (Oe). 0 -> devuelve 0
    ang_tms    : dirección de máximo TMS en el plano (rad), misma referencia que ang_u

        ΔH_TMS = G_tms · cos²(φ_M − ang_tms) · asin( sqrt( (√(ω² + (ω0/2)²) − ω0/2)
                                                         / (√(ω² + (ω0/2)²) + ω0/2) ) )
    con ω = 2π·frecuencia y ω0 = γ·4πM.

    Se usa el ángulo de M (no el del campo): lo que determina el TMS es la orientación de M
    respecto de los defectos. Con anisotropías chicas los dos casi coinciden.
    """
    if G_tms == 0:
        return 0.0
    w = 2*np.pi*frecuencia
    w0 = GAMMA_POR_G*g*4*np.pi*magn
    raiz = np.sqrt(w**2 + (w0/2)**2)
    factor = np.arcsin(np.sqrt((raiz - w0/2) / (raiz + w0/2)))
    return G_tms * np.cos(ang_M - ang_tms)**2 * factor


# ==================================================
# CÁLCULO EN FUNCIÓN DEL ÁNGULO
# ==================================================

def _angulo_M_deg(phi_M, ang_campo):
    """Ángulo de M en grados, en la misma vuelta que el campo (φ_H + (φ_M − φ_H) en ±180°)."""
    diferencia = (phi_M - ang_campo + np.pi) % (2*np.pi) - np.pi
    return np.rad2deg(ang_campo + diferencia)


def _contribuciones(geometria, angulos_deg, magn, g, frecuencia, extra,
                    damp, dH0, dM, dtheta_deg, G_tms=0, ang_tms_deg=0):
    """Hr, ángulo de M y cada contribución al ancho para una lista de ángulos del campo.

    geometria   : 'IP' u 'OP'
    angulos_deg : ángulos del campo (grados)
    magn, g     : magnetización (emu/cm³) y factor g
    frecuencia  : frecuencia de medición (Hz)
    extra       : (Hu, Hc, beta) en IP (Oe, Oe, rad), () en OP
    damp, dH0, dM, dtheta_deg, G_tms, ang_tms_deg : como en ancho_linea_ip / ancho_linea_op

    Cada Hr se busca alrededor del Hr del ángulo anterior (H_estimado). Las contribuciones
    con parámetro 0 no se calculan. Si en un ángulo no hay resonancia se avisa y esa fila
    queda en NaN. Devuelve un diccionario de arrays (Oe y grados); en OP no hay 'dH_tms'.
    """
    modelo = _preparar_modelo(geometria)
    claves = ['Hr', 'ang_M', 'dH_gilbert', 'dH0'] + (['dH_tms'] if geometria == 'IP' else []) \
             + ['dH_M', 'dH_theta']
    filas = {clave: [] for clave in claves}

    Hr_previo = None
    for angulo in angulos_deg:
        ang_campo = np.deg2rad(angulo)
        Hr, phi_M = _campo_resonancia(modelo, ang_campo, magn, g, frecuencia, extra, Hr_previo)

        if not np.isfinite(Hr):
            print(f'{angulo:6.1f}°  AVISO: no se encontró la resonancia; esta fila queda en NaN.')
            for clave in claves:
                filas[clave].append(np.nan)
            continue

        Hr_previo = Hr
        filas['Hr'].append(Hr)
        filas['ang_M'].append(_angulo_M_deg(phi_M, ang_campo))
        filas['dH_gilbert'].append(_ancho_gilbert(modelo, Hr, ang_campo, magn, g, damp, extra))
        filas['dH0'].append(dH0)
        filas['dH_M'].append(_ancho_magnetizacion(modelo, Hr, ang_campo, magn, g, frecuencia, dM, extra))
        filas['dH_theta'].append(_ancho_mosaico(modelo, Hr, ang_campo, magn, g, frecuencia,
                                                dtheta_deg, extra))
        if geometria == 'IP':
            filas['dH_tms'].append(_ancho_tms(phi_M, magn, g, frecuencia, G_tms,
                                              np.deg2rad(ang_tms_deg)))

    resultado = {'angulo': np.asarray(angulos_deg, dtype=float)}
    resultado.update({clave: np.array(valores, dtype=float) for clave, valores in filas.items()})
    resultado['dH_total'] = (resultado['dH0'] + resultado['dH_gilbert'] + resultado['dH_M']
                             + resultado['dH_theta'] + resultado.get('dH_tms', 0))
    return resultado


# ==================================================
# DATOS EXPERIMENTALES Y DEFASAJE
# ==================================================

def _leer_experimento(archivo, col_angulo, col_Hr, col_ancho, col_err_ancho):
    """Ángulo, Hr, ancho pico a pico y su error (o None) de un output_*.txt de fit_positive.

    Se lee con core.io.leer_columnas (separador detectado solo, una línea de encabezado).
    Se descartan las filas con NaN y se ordena por ángulo.
    """
    columnas = (col_angulo, col_Hr, col_ancho) + (() if col_err_ancho is None else (col_err_ancho,))
    datos = np.column_stack(leer_columnas(archivo, columnas, skiprows=1))
    datos = datos[~np.isnan(datos).any(axis=1)]
    datos = datos[np.argsort(datos[:, 0])]
    return {'angulo': datos[:, 0], 'Hr': datos[:, 1], 'ancho': datos[:, 2],
            'err_ancho': datos[:, 3] if col_err_ancho is not None else None}


def _Hr_en_angulos(modelo, angulos_deg, magn, g, frecuencia, extra, estimados=None):
    """Hr (Oe) en cada ángulo. estimados: Hr aproximados para centrar cada búsqueda (o None)."""
    if estimados is None:
        estimados = [None]*len(angulos_deg)
    return np.array([_campo_resonancia(modelo, np.deg2rad(a), magn, g, frecuencia, extra, H)[0]
                     for a, H in zip(angulos_deg, estimados)])


def _ajustar_defasaje(modelo, angulo_exp, Hr_exp, magn, g, frecuencia, extra, rango_deg):
    """Defasaje (grados) que mejor superpone el Hr experimental con el teórico.

    Minimiza Σ [Hr_exp − Hr_teo(angulo_exp − d)]², con el mismo signo que single_layer
    (los puntos experimentales se grafican en angulo_exp − d). Primero un barrido de d cada
    PASO_BARRIDO_DEFASAJE grados en [−rango_deg, rango_deg] (evita mínimos locales) y después
    minimize_scalar alrededor del mejor valor, con Hr exacto en cada evaluación.
    El rango tiene que ser menor que medio período de Hr (en IP 180°, o 90° si domina Hc).

    Devuelve (defasaje en grados, RMS del residuo de Hr en Oe).
    """
    def suma_cuadrados(Hr_teo):
        return np.inf if np.isnan(Hr_teo).any() else np.sum((Hr_exp - Hr_teo)**2)

    def residuo(d):
        return suma_cuadrados(_Hr_en_angulos(modelo, angulo_exp - d, magn, g, frecuencia,
                                             extra, estimados))

    barrido = np.arange(-rango_deg, rango_deg + PASO_BARRIDO_DEFASAJE/2, PASO_BARRIDO_DEFASAJE)
    estimados = _Hr_en_angulos(modelo, angulo_exp - barrido[0], magn, g, frecuencia, extra)
    valores = []
    for d in barrido:
        Hr_d = _Hr_en_angulos(modelo, angulo_exp - d, magn, g, frecuencia, extra, estimados)
        valores.append(suma_cuadrados(Hr_d))
        # el Hr de este d centra la búsqueda del siguiente (cambia poco entre pasos)
        estimados = np.where(np.isfinite(Hr_d), Hr_d, estimados)
    mejor = barrido[int(np.argmin(valores))]

    estimados = _Hr_en_angulos(modelo, angulo_exp - mejor, magn, g, frecuencia, extra)
    a = max(mejor - PASO_BARRIDO_DEFASAJE, -rango_deg)
    b = min(mejor + PASO_BARRIDO_DEFASAJE, rango_deg)
    ajuste = minimize_scalar(residuo, bounds=(a, b), method='bounded', options={'xatol': 1e-4})
    return ajuste.x, np.sqrt(ajuste.fun / len(Hr_exp))


# ==================================================
# SALIDAS: CARPETA, .TXT Y .PDF
# ==================================================

def _carpeta_resultados(archivo, carpeta_salida):
    """Carpeta de salida: la indicada, la del archivo experimental o la actual."""
    if carpeta_salida is not None:
        carpeta = carpeta_salida
    elif archivo is not None:
        carpeta = os.path.dirname(os.path.abspath(archivo))
    else:
        carpeta = os.getcwd()
    os.makedirs(carpeta, exist_ok=True)
    return carpeta


# Nombre en la leyenda y color fijo de cada contribución (el mismo en IP y en OP)
CONTRIBUCIONES = {'dH_gilbert': ('Gilbert + arrastre', 'tab:blue'),
                  'dH0': (r'$\Delta H_0$', 'tab:orange'),
                  'dH_tms': ('TMS', 'tab:purple'),
                  'dH_M': (r'Fluctuaciones de $M$', 'tab:green'),
                  'dH_theta': ('Mosaicidad', 'tab:red')}
COLOR_TEORIA, COLOR_EXPERIMENTO = 'black', 'tab:gray'


def _guardar_y_graficar(resultado, experimento, defasaje_deg, carpeta, nombre, titulo,
                        graficar, figuras):
    """Guarda nombre.txt (una fila por ángulo) y nombre.pdf (dos paneles, eje x compartido).

    Arriba: Hr teórico (línea) y experimental (puntos). Abajo: ΔH total (línea gruesa), cada
    contribución distinta de cero (línea punteada) y ΔH experimental (puntos, con barras de
    error si hay). Los puntos experimentales van en angulo_exp − defasaje_deg.
    graficar=True muestra la figura; figuras (lista) recibe la figura sin cerrarla.
    """
    claves = ['angulo', 'Hr', 'ang_M', 'dH_gilbert', 'dH0'] + \
             (['dH_tms'] if 'dH_tms' in resultado else []) + ['dH_M', 'dH_theta', 'dH_total']
    unidades = {'angulo': ' (deg)', 'Hr': ' (Oe)', 'ang_M': ' (deg)'}
    encabezado = ', '.join(clave + unidades.get(clave, '') for clave in claves)
    np.savetxt(os.path.join(carpeta, nombre + '.txt'),
               np.column_stack([resultado[clave] for clave in claves]),
               delimiter=',', header=encabezado, comments='')

    angulo = resultado['angulo']
    fig, (ax_hr, ax_dh) = plt.subplots(2, 1, sharex=True, figsize=(7, 7))

    ax_hr.plot(angulo, resultado['Hr'], '-', color=COLOR_TEORIA, label='Teoría')
    ax_dh.plot(angulo, resultado['dH_total'], '-', linewidth=2.5, color=COLOR_TEORIA, label='Total')
    for clave, (etiqueta, color) in CONTRIBUCIONES.items():
        if clave in resultado and np.nanmax(np.abs(resultado[clave])) > 0:
            ax_dh.plot(angulo, resultado[clave], '--', color=color, label=etiqueta)

    if experimento is not None:
        angulo_exp = experimento['angulo'] - defasaje_deg
        ax_hr.plot(angulo_exp, experimento['Hr'], 's', markersize=4, color=COLOR_EXPERIMENTO,
                   label='Experimento')
        ax_dh.errorbar(angulo_exp, experimento['ancho'], yerr=experimento['err_ancho'],
                       fmt='s', markersize=4, capsize=2, color=COLOR_EXPERIMENTO,
                       label='Experimento')

    ax_hr.set_ylabel(r'H$_r$ (Oe)')
    ax_hr.set_title(titulo)
    ax_dh.set_xlabel('Ángulo del campo (deg)')
    ax_dh.set_ylabel(r'$\Delta$H$_{pp}$ (Oe)')
    for ax in (ax_hr, ax_dh):
        ax.grid(True)
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(carpeta, nombre + '.pdf'), bbox_inches='tight')

    if figuras is not None:
        figuras.append(fig)
    if graficar:
        plt.show()
    elif figuras is None:
        plt.close(fig)


# ==================================================
# FLUJO COMÚN A IP Y OP
# ==================================================

def _ancho_linea(geometria, archivo, magn, g, frecuencia, extra, damp, dH0, dM, dtheta_deg,
                 G_tms, ang_tms, col_angulo, col_Hr, col_ancho, col_err_ancho,
                 defasaje_deg, rango_defasaje_deg, ang_inicio, ang_fin, paso_ang,
                 graficar, carpeta_salida, figuras, titulo):
    """Lee los datos, ajusta el defasaje si se pide, calcula, guarda y grafica (IP u OP)."""
    inicio = time.time()

    if damp > DAMP_MAXIMO:
        print(f'AVISO: damp = {damp} es muy grande; Γ del autovalor amortiguado deja de ser fiable '
              f'por encima de {DAMP_MAXIMO}.')

    experimento = None
    if archivo is not None:
        experimento = _leer_experimento(archivo, col_angulo, col_Hr, col_ancho, col_err_ancho)

    if defasaje_deg is None:
        if experimento is None:
            print('AVISO: defasaje automático sin archivo experimental; se usa defasaje_deg = 0.')
            defasaje_deg = 0.0
        else:
            defasaje_deg, rms = _ajustar_defasaje(_preparar_modelo(geometria), experimento['angulo'],
                                                  experimento['Hr'], magn, g, frecuencia, extra,
                                                  rango_defasaje_deg)
            print(f'Defasaje ajustado: {defasaje_deg:.2f}° (RMS de Hr: {rms:.1f} Oe)')

    angulos = np.arange(ang_inicio, ang_fin + paso_ang/2, paso_ang)
    resultado = _contribuciones(geometria, angulos, magn, g, frecuencia, extra,
                                damp, dH0, dM, dtheta_deg, G_tms, ang_tms)
    resultado['defasaje_deg'] = float(defasaje_deg)

    carpeta = _carpeta_resultados(archivo, carpeta_salida)
    nombre = f'output_ancho_{geometria}_magn{magn:g}_dM{dM:g}_dtheta{dtheta_deg:g}'
    _guardar_y_graficar(resultado, experimento, defasaje_deg, carpeta, nombre, titulo,
                        graficar, figuras)

    print(f'Tiempo: {time.time() - inicio:.1f} s')
    return resultado


# ==================================================
# FUNCIONES PÚBLICAS
# ==================================================

def ancho_linea_ip(archivo=None,
                   magn=790, g=2.2, frecuencia=9.76e9,
                   Hu=59, Hc=0, ang_u=0,
                   damp=0.042, dH0=0, dM=0, dtheta_deg=0,
                   G_tms=0, ang_tms=0,
                   col_angulo=0, col_Hr=1, col_ancho=2, col_err_ancho=None,
                   defasaje_deg=0, rango_defasaje_deg=45,
                   ang_inicio=0, ang_fin=180, paso_ang=5,
                   graficar=True, carpeta_salida=None, figuras=None):
    """
    Variación angular del ancho de línea con el campo rotando EN EL PLANO (monocapa),
    separado en contribuciones. Energía: e_libre_IP_1L (Zeeman, forma, uniaxial y cúbica).

        ΔH_total = dH0 + ΔH_Gilbert + ΔH_TMS + ΔH_M + ΔH_θ      (pico a pico)

    archivo       : output_*.txt de fit_positive con la variación angular (opcional).
                    None -> solo teoría
    magn          : magnetización (emu/cm³)
    g, frecuencia : factor g y frecuencia de medición (Hz)
    Hu, Hc        : campos de anisotropía uniaxial y cúbica (Oe)
    ang_u         : dirección del eje fácil uniaxial (grados). Los ejes cúbicos fáciles
                    están a 45° de la referencia (Kc > 0)
    damp          : damping de Gilbert α. ΔH_Gilbert = 2Γ/(√3·∂ω_r/∂H), con el arrastre
                    de M por el campo (Ec. 8 de Suhl). 0 -> sin Gilbert
    dH0           : ancho inhomogéneo constante (Oe)
    dM            : dispersión de la magnetización (emu/cm³). ΔH_M = |∂Hr/∂M|·dM, con
                    Hu y Hc fijos (Ku y Kc cambian con M). 0 -> no se calcula
    dtheta_deg    : mosaicidad en el plano (grados): dispersión del ángulo entre el campo y
                    los ejes de anisotropía. ΔH_θ = |∂Hr/∂φ_H|·dtheta. 0 -> no se calcula
    G_tms         : intensidad de la dispersión de dos magnones (Oe). 0 -> sin TMS
    ang_tms       : dirección de máximo TMS (grados); se usa cos²(φ_M − ang_tms)
    col_angulo, col_Hr, col_ancho : columnas del archivo (ángulo, Hr y ancho pico a pico)
    col_err_ancho : columna del error del ancho (4 en output_1peak.txt) o None
    defasaje_deg  : corrimiento de los ángulos experimentales (se grafican en
                    angulo_exp − defasaje_deg, como en single_layer).
                    None -> se ajusta con el Hr experimental (necesita archivo)
    rango_defasaje_deg : el defasaje automático se busca en ±este valor (grados)
    ang_inicio, ang_fin, paso_ang : ángulos del campo que se calculan (grados, ang_fin incluido)
    graficar      : True -> muestra la figura (el .txt y el .pdf se guardan siempre)
    carpeta_salida: dónde se guardan el .txt y el .pdf. None -> en la carpeta de `archivo`
                    (o en la carpeta actual si no hay archivo)
    figuras       : lista opcional; si se pasa, se le agrega la figura y no se cierra

    Salidas: output_ancho_IP_magn{magn}_dM{dM}_dtheta{dtheta_deg}.txt (una fila por ángulo:
    angulo, Hr, ang_M, dH_gilbert, dH0, dH_tms, dH_M, dH_theta, dH_total) y el .pdf.

    Devuelve un diccionario con 'angulo', 'Hr', 'ang_M', 'dH_gilbert', 'dH0', 'dH_tms',
    'dH_M', 'dH_theta', 'dH_total' (arrays, en Oe y grados) y 'defasaje_deg' (float).
    """
    extra = (float(Hu), float(Hc), float(np.deg2rad(ang_u)))
    titulo = f'IP: M = {magn:g} emu/cm³, Hu = {Hu:g} Oe, Hc = {Hc:g} Oe, α = {damp:g}'
    return _ancho_linea('IP', archivo, magn, g, frecuencia, extra, damp, dH0, dM, dtheta_deg,
                        G_tms, ang_tms, col_angulo, col_Hr, col_ancho, col_err_ancho,
                        defasaje_deg, rango_defasaje_deg, ang_inicio, ang_fin, paso_ang,
                        graficar, carpeta_salida, figuras, titulo)


def ancho_linea_op(archivo=None,
                   magn=790, g=2.2, frecuencia=9.76e9,
                   damp=0.042, dH0=0, dM=0, dtheta_deg=0,
                   col_angulo=0, col_Hr=1, col_ancho=2, col_err_ancho=None,
                   defasaje_deg=0, rango_defasaje_deg=45,
                   ang_inicio=0, ang_fin=90, paso_ang=5,
                   graficar=True, carpeta_salida=None, figuras=None):
    """
    Variación angular del ancho de línea con el campo rotando FUERA DEL PLANO (monocapa),
    separado en contribuciones. Energía: e_libre_OP_1L (Zeeman y forma).
    Ángulo del campo: 0° = en el plano de la película, 90° = perpendicular
    (como en variacion_angular_op).

        ΔH_total = dH0 + ΔH_Gilbert + ΔH_M + ΔH_θ      (pico a pico; sin TMS)

    archivo       : output_*.txt de fit_positive con la variación angular (opcional).
                    None -> solo teoría
    magn          : magnetización EFECTIVA M_eff (emu/cm³); incluye una eventual
                    anisotropía perpendicular
    g, frecuencia : factor g y frecuencia de medición (Hz)
    damp          : damping de Gilbert α. ΔH_Gilbert = 2Γ/(√3·∂ω_r/∂H), con el arrastre
                    de M por el campo (Ec. 8 de Suhl). 0 -> sin Gilbert
    dH0           : ancho inhomogéneo constante (Oe)
    dM            : dispersión de M_eff (emu/cm³). ΔH_M = |∂Hr/∂M|·dM. En términos de
                    4πM_eff: Δ(4πM_eff) [Oe] = 4π·dM. 0 -> no se calcula
    dtheta_deg    : mosaicidad (grados): dispersión de la normal local de la película.
                    ΔH_θ = |∂Hr/∂θ_H|·dtheta; se anula en 0° y 90°. 0 -> no se calcula
    col_angulo, col_Hr, col_ancho : columnas del archivo (ángulo, Hr y ancho pico a pico)
    col_err_ancho : columna del error del ancho (4 en output_1peak.txt) o None
    defasaje_deg  : corrimiento de los ángulos experimentales (se grafican en
                    angulo_exp − defasaje_deg, como en single_layer).
                    None -> se ajusta con el Hr experimental (necesita archivo)
    rango_defasaje_deg : el defasaje automático se busca en ±este valor (grados)
    ang_inicio, ang_fin, paso_ang : ángulos del campo que se calculan (grados, ang_fin incluido)
    graficar      : True -> muestra la figura (el .txt y el .pdf se guardan siempre)
    carpeta_salida: dónde se guardan el .txt y el .pdf. None -> en la carpeta de `archivo`
                    (o en la carpeta actual si no hay archivo)
    figuras       : lista opcional; si se pasa, se le agrega la figura y no se cierra

    Salidas: output_ancho_OP_magn{magn}_dM{dM}_dtheta{dtheta_deg}.txt (una fila por ángulo:
    angulo, Hr, ang_M, dH_gilbert, dH0, dH_M, dH_theta, dH_total) y el .pdf.

    Devuelve un diccionario con 'angulo', 'Hr', 'ang_M', 'dH_gilbert', 'dH0', 'dH_M',
    'dH_theta', 'dH_total' (arrays, en Oe y grados) y 'defasaje_deg' (float).
    """
    titulo = f'OP: M_eff = {magn:g} emu/cm³, α = {damp:g}'
    return _ancho_linea('OP', archivo, magn, g, frecuencia, (), damp, dH0, dM, dtheta_deg,
                        0, 0, col_angulo, col_Hr, col_ancho, col_err_ancho,
                        defasaje_deg, rango_defasaje_deg, ang_inicio, ang_fin, paso_ang,
                        graficar, carpeta_salida, figuras, titulo)


# ==================================================
# PRUEBAS
# ==================================================

def _pruebas():
    """Pruebas con resultado conocido (sección 7 de la especificación). Imprime OK o FALLA.

    Se corren con:
        python -c "from fmrtoolkit.theory.linewidth import _pruebas; _pruebas()"

    No abren ventanas (backend Agg, graficar=False; al terminar se restaura el backend que
    había) y escriben solo en una carpeta temporal (tempfile). Devuelve True si pasan todas.
    """
    import contextlib
    import inspect
    import io
    import tempfile

    from fmrtoolkit.core.models import ancho_de_linea

    magn, g, frecuencia, damp = 790.0, 2.2, 9.76e9, 0.042
    w_gamma = 2*np.pi*frecuencia / (GAMMA_POR_G*g)              # ω/γ (Oe)
    gilbert_ref = 2*damp*w_gamma / np.sqrt(3)                    # 2αω/(√3γ)
    comunes = dict(magn=magn, g=g, frecuencia=frecuencia, graficar=False)

    backend_previo = plt.get_backend()
    plt.switch_backend('Agg')
    resultados = []

    with tempfile.TemporaryDirectory() as carpeta:
        comunes['carpeta_salida'] = carpeta

        def ip(**kw):
            with contextlib.redirect_stdout(io.StringIO()):
                return ancho_linea_ip(**comunes, **kw)

        def op(**kw):
            with contextlib.redirect_stdout(io.StringIO()):
                return ancho_linea_op(**comunes, **kw)

        def magnitud_mosaico(funcion, **kw):
            """Error relativo de dH_theta en 30° frente a |ΔHr/Δθ|·dθ, con ΔHr tomado de la
            columna Hr en 29° y 31° (independiente de _ancho_mosaico: detecta errores de unidades)."""
            dtheta = 2.0
            r = funcion(damp=0, dtheta_deg=dtheta, ang_inicio=29, ang_fin=31, paso_ang=1, **kw)
            pendiente = (r['Hr'][2] - r['Hr'][0]) / np.deg2rad(2.0)      # Oe/rad
            return r['dH_theta'][1] / (abs(pendiente)*np.deg2rad(dtheta)) - 1

        def prueba_1():
            r = ip(Hu=0, Hc=0, damp=damp, paso_ang=30)
            error = np.max(np.abs(r['dH_gilbert']/gilbert_ref - 1))
            modelo = abs(ancho_de_linea(frecuencia/1e9, 0, damp, g)/gilbert_ref - 1)
            return error < 1e-3 and modelo < 1e-6, f'error relativo máx {error:.1e}'

        def prueba_2():
            r = op(damp=damp, paso_ang=15)
            extremos = r['dH_gilbert'][[0, -1]]
            medio = r['dH_gilbert'][1:-1]
            error = np.max(np.abs(extremos/gilbert_ref - 1))
            return (error < 1e-3 and np.all(medio > gilbert_ref),
                    f'extremos: error {error:.1e}; entre medio mín/ref = {medio.min()/gilbert_ref:.3f}')

        def prueba_3():
            dM = 10.0
            r = ip(Hu=0, Hc=0, damp=0, dM=dM, paso_ang=45)
            dHr_dM = -2*np.pi + 4*np.pi**2*magn / np.sqrt(4*np.pi**2*magn**2 + w_gamma**2)
            error = np.max(np.abs(r['dH_M']/(abs(dHr_dM)*dM) - 1))
            return error < 1e-4, f'error relativo máx {error:.1e}'

        def prueba_4():
            dM = 10.0
            r = op(damp=0, dM=dM, ang_inicio=90, ang_fin=90)
            error = abs(r['dH_M'][0]/(4*np.pi*dM) - 1)
            return error < 1e-4, f'ΔH_M = {r["dH_M"][0]:.4f} Oe, 4π·dM = {4*np.pi*dM:.4f} Oe'

        def prueba_5():
            isotropo = ip(Hu=0, Hc=0, damp=0, dtheta_deg=2, paso_ang=30)['dH_theta']
            r = ip(Hu=59, Hc=0, ang_u=0, damp=0, dtheta_deg=2, ang_fin=90, paso_ang=5)
            ceros = r['dH_theta'][[0, -1]]                   # campo paralelo y perpendicular al eje
            ang_max = r['angulo'][np.argmax(r['dH_theta'])]
            magnitud = magnitud_mosaico(ip, Hu=59, Hc=0, ang_u=0)
            ok = (np.max(isotropo) < 1e-3 and np.max(ceros) < 1e-3 and 35 <= ang_max <= 55
                  and abs(magnitud) < 1e-2)
            return ok, (f'sin anisotropía máx {np.max(isotropo):.1e} Oe; con Hu: 0°/90° '
                        f'{np.max(ceros):.1e} Oe, máximo en {ang_max:g}°, '
                        f'magnitud en 30°: error {magnitud:+.1e}')

        def prueba_6():
            r = op(damp=0, dtheta_deg=2, paso_ang=15)
            ceros = r['dH_theta'][[0, -1]]
            medio = r['dH_theta'][1:-1]
            magnitud = magnitud_mosaico(op)
            return (np.max(ceros) < 1e-3 and np.all(medio > 0) and abs(magnitud) < 1e-2,
                    f'0°/90°: {np.max(ceros):.1e} Oe; entre medio mín {medio.min():.2f} Oe; '
                    f'magnitud en 30°: error {magnitud:+.1e}')

        def prueba_7():
            sin_tms = ip(Hu=59, damp=0, G_tms=0, paso_ang=30)['dH_tms']
            G, ang_tms = 100.0, 30.0
            r = ip(Hu=0, Hc=0, damp=0, G_tms=G, ang_tms=ang_tms, paso_ang=15)
            w0 = GAMMA_POR_G*g*4*np.pi*magn
            raiz = np.sqrt((2*np.pi*frecuencia)**2 + (w0/2)**2)
            formula = G*np.cos(np.deg2rad(r['angulo'] - ang_tms))**2 * \
                np.arcsin(np.sqrt((raiz - w0/2)/(raiz + w0/2)))
            error = np.max(np.abs(r['dH_tms'] - formula))
            ang_max = r['angulo'][np.argmax(r['dH_tms'])]
            cero = r['dH_tms'][r['angulo'] == ang_tms + 90][0]
            r_op = op(damp=0, paso_ang=45)
            op_sin_tms = 'dH_tms' not in r_op and 'G_tms' not in inspect.signature(ancho_linea_op).parameters
            ok = (np.all(sin_tms == 0) and error < 1e-9 and ang_max == ang_tms and cero < 1e-9
                  and op_sin_tms)
            return ok, (f'G_tms=0 -> {np.max(np.abs(sin_tms)):g}; fórmula: error {error:.1e} Oe; '
                        f'máx en {ang_max:g}°, en {ang_tms + 90:g}°: {cero:.1e}; OP sin TMS: {op_sin_tms}')

        def prueba_8():
            errores = []
            for geometria, r in (('IP', ip(Hu=59, Hc=20, ang_u=30, damp=damp, dH0=5, dM=10,
                                           dtheta_deg=1, G_tms=20, paso_ang=30)),
                                 ('OP', op(damp=damp, dH0=5, dM=10, dtheta_deg=1, paso_ang=15))):
                suma = r['dH0'] + r['dH_gilbert'] + r['dH_M'] + r['dH_theta'] + r.get('dH_tms', 0)
                errores.append(np.max(np.abs(r['dH_total'] - suma)))
                # la misma suma, leída del .txt guardado (última columna = total)
                txt = os.path.join(carpeta, f'output_ancho_{geometria}_magn{magn:g}_dM10_dtheta1.txt')
                datos = np.loadtxt(txt, delimiter=',', skiprows=1)
                errores.append(np.max(np.abs(datos[:, -1] - datos[:, 3:-1].sum(axis=1))))
            return max(errores) < 1e-9, f'|total − suma| máx {max(errores):.1e} Oe (diccionario y .txt)'

        casos = [
            (1, 'Gilbert IP sin anisotropías = 2αω/(√3γ), constante', prueba_1),
            (2, 'Gilbert OP: 2αω/(√3γ) en 0° y 90°, mayor entre medio', prueba_2),
            (3, 'ΔM IP sin anisotropías = |∂Hr/∂M|·dM de Kittel', prueba_3),
            (4, 'ΔM OP a 90° = 4π·dM', prueba_4),
            (5, 'Mosaicidad IP: 0 sin anisotropía; con Hu, 0 en el eje, máx cerca de 45° '
                'y magnitud = |ΔHr/Δθ|·dθ', prueba_5),
            (6, 'Mosaicidad OP: 0 en 0° y 90°, distinta de 0 entre medio y magnitud = '
                '|ΔHr/Δθ|·dθ', prueba_6),
            (7, 'TMS: 0 con G_tms = 0, fórmula 3.4, máx en ang_tms; OP sin TMS', prueba_7),
            (8, 'Total = suma de las contribuciones', prueba_8),
        ]
        for numero, descripcion, prueba in casos:
            try:
                ok, detalle = prueba()
            except Exception as error:          # una prueba que se rompe cuenta como FALLA
                ok, detalle = False, f'{type(error).__name__}: {error}'
            resultados.append(ok)
            print(f'Prueba {numero}: {"OK   " if ok else "FALLA"}  {descripcion}\n          {detalle}')

    plt.close('all')
    plt.switch_backend(backend_previo)
    print(f'\n{sum(resultados)} de {len(resultados)} pruebas OK.')
    return all(resultados)


if __name__ == '__main__':
    # se ejecuta solo si corrés el archivo directamente, no cuando se importa

    # 1) Solo teoría, en el plano: todas las contribuciones activas (sin archivo)
    ancho_linea_ip(magn=790, g=2.2, frecuencia=9.76e9, Hu=59, Hc=0, ang_u=0,
                   damp=0.0089, dH0=5, dM=10, dtheta_deg=1, G_tms=20, ang_tms=0,
                   ang_inicio=0, ang_fin=180, paso_ang=2)

    # 2) Fuera del plano con datos: output_1peak.txt de fit_positive (cambiá la ruta)
    archivo = r"ruta\a\la\carpeta\output_1peak.txt"
    if os.path.exists(archivo):
        ancho_linea_op(archivo, magn=692.1, g=2.0948, frecuencia=9.38e9,
                       damp=0.0081, dH0=5, dM=0.557, dtheta_deg=0.01,
                       col_err_ancho=4, defasaje_deg=None,
                       ang_inicio=0, ang_fin=180, paso_ang=1)
    else:
        print(f'Para el ejemplo OP, poné en `archivo` la ruta de un output_1peak.txt '
              f'(no existe {archivo}).')
