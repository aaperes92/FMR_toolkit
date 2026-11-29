"""Ondas de espín en una película delgada magnetizada en el plano (Kalinikos-Slavin).

Dos funciones:
    frecuencia_vs_campo_sw(...)  modo de superficie (SW, Damon-Eshbach): f vs H a k fijo
    frecuencia_vs_k(...)         SW y modo de volumen hacia atrás (BVW): f vs k a H fijo

Geometrías (M en el plano, a lo largo del campo):
    SW  : k perpendicular a M  ->  ω² = (X + ω_M P_n)·(X + ω_M (1 − Q − P_n))
    BVW : k paralelo a M       ->  ω² = X·(X + ω_M (1 − Q − P_n))
con
    X     = ω_H + ω_M λ² k_n²,     k_n² = k² + (nπ/d)²
    ω_H   = γ μ0 H,   ω_M = γ μ0 M_s,   λ² = 2A/(μ0 M_s²)   (longitud de intercambio al cuadrado)
    P_n   = (k²/k_n²) · [1 − (2/(1+δ_n0)) (k²/k_n²) (1 − (−1)^n e^(−k d)) / (k d)]
    Q     = anisotropía perpendicular, como fracción de ω_M (reduce la magnetización efectiva)

Las entradas están en CGS, como el resto del toolkit; las ecuaciones se evalúan en SI por
dentro. La salida (txt y jpg) está en CGS: campo en Oe, frecuencia en GHz y k en µm⁻¹.

Referencia: B. A. Kalinikos y A. N. Slavin, J. Phys. C 19, 7013 (1986).
"""

import os

import matplotlib.pyplot as plt
import numpy as np

MU0 = 4 * np.pi * 1e-7                 # T·m/A
GAMMA_SOBRE_G = 2 * np.pi * 13.996e9   # rad/(s·T) por unidad de g  (μB/h = 13.996 GHz/T)

# Conversión de las entradas CGS a SI
OE_A_T = 1e-4                          # 1 Oe -> 1e-4 T (μ0·H)
EMU_CM3_A_A_M = 1e3                    # 1 emu/cm³ -> 1e3 A/m
ERG_CM_A_J_M = 1e-5                    # 1 erg/cm -> 1e-5 J/m   (1 pJ/m = 1e-7 erg/cm)
CM_A_M = 1e-2                          # 1 cm -> 1e-2 m
CM1_A_M1 = 1e2                         # 1 cm⁻¹ -> 1e2 m⁻¹
M1_A_UM1 = 1e-6                        # 1 m⁻¹ -> 1e-6 µm⁻¹


# ==================================================
# FÍSICA (SI)
# ==================================================

def _lista_modos(modos):
    """0 -> [0];  (0, 1, 2) -> [0, 1, 2]."""
    if np.isscalar(modos):
        return [int(modos)]
    return [int(n) for n in modos]


def factor_dipolar(k, n, d):
    """P_n de Kalinikos-Slavin (adimensional). k en m⁻¹ (escalar o array), d en m.
    En k = 0 vale 0 (es el límite)."""
    k = np.abs(np.asarray(k, dtype=float))
    kn2 = k**2 + (n * np.pi / d)**2
    x = k * d
    with np.errstate(divide='ignore', invalid='ignore'):
        cociente = np.where(kn2 > 0, k**2 / kn2, 0.0)
        dipolar = np.where(x > 0, (1 - (-1)**n * np.exp(-x)) / x, 0.0)
        delta = 1 if n == 0 else 0
        P = cociente * (1 - (2 / (1 + delta)) * cociente * dipolar)
    return np.where(k > 0, P, 0.0)


def _omega(tipo, H, k, n, M, A, d, g, Q):
    """Frecuencia angular (rad/s) del modo n. H en T (μ0H), k en m⁻¹, M en A/m, A en J/m, d en m.
    Devuelve nan donde ω² < 0 (configuración inestable)."""
    gamma = GAMMA_SOBRE_G * g
    w_H = gamma * H
    w_M = gamma * MU0 * M
    lambda2 = 2 * A / (MU0 * M**2)
    kn2 = np.asarray(k, dtype=float)**2 + (n * np.pi / d)**2
    P = factor_dipolar(k, n, d)
    X = w_H + w_M * lambda2 * kn2
    if tipo == 'SW':
        w2 = (X + w_M * P) * (X + w_M * (1 - Q - P))
    elif tipo == 'BVW':
        w2 = X * (X + w_M * (1 - Q - P))
    else:
        raise ValueError(f"tipo debe ser 'SW' o 'BVW', no {tipo!r}")
    with np.errstate(invalid='ignore'):
        return np.where(w2 >= 0, np.sqrt(np.abs(w2)), np.nan)


def _a_si(magn, A_ex, espesor):
    return magn * EMU_CM3_A_A_M, A_ex * ERG_CM_A_J_M, espesor * CM_A_M


# ==================================================
# f vs H (solo SW)
# ==================================================

def frecuencia_vs_campo_sw(magn=780, A_ex=1.18e-6, espesor=280e-7, g=2.12, Q=0.025,
                           k=2 * np.pi / 8.5e-4, modos=(0, 1, 2),
                           campo_min=0, campo_max=1100, paso_campo=10,
                           carpeta='.', graficar=True, figuras=None):
    """
    Frecuencia del modo de superficie (SW, k ⟂ M) en función del campo, para un k fijo.

    magn      : magnetización de saturación M_s (emu/cm³)   [780 emu/cm³ = 780 kA/m, Py]
    A_ex      : constante de intercambio (erg/cm)           [1.18e-6 erg/cm = 11.8 pJ/m]
    espesor   : espesor de la película (cm)                  [280e-7 cm = 280 nm]
    g         : factor g
    Q         : anisotropía perpendicular, como fracción de 4πM_s (0 = sin anisotropía)
    k         : número de onda (cm⁻¹)                        [2π/8.5 µm = 7392 cm⁻¹ = 0.739 µm⁻¹]
    modos     : un modo (p. ej. 0) o varios (p. ej. (0, 1, 2)); n = índice del modo de espesor
    campo_min, campo_max, paso_campo : campos que se calculan (Oe, campo_max incluido)
    carpeta   : dónde se guardan el .txt y el .jpg (tiene que existir)
    graficar  : si es False, guarda el .jpg pero no abre la ventana
    figuras   : lista opcional; si se pasa, se le agrega la figura y no se cierra

    Devuelve un diccionario: 'campos' (Oe) y 'frecuencias' {n: array (GHz)}.
    """
    modos = _lista_modos(modos)
    M, A, d = _a_si(magn, A_ex, espesor)
    k_si = k * CM1_A_M1
    campos = np.arange(campo_min, campo_max + paso_campo / 2, paso_campo)        # Oe
    H = campos * OE_A_T                                                         # T

    frecuencias = {n: _omega('SW', H, k_si, n, M, A, d, g, Q) / (2 * np.pi * 1e9) for n in modos}

    k_um = k_si * M1_A_UM1
    d_nm = espesor * 1e7
    nombre = f'SW_f_vs_H_k{k_um:.4g}um-1_d{d_nm:.4g}nm'

    # ----- Guardar txt (CGS: Oe y GHz) -----
    encabezado = 'Campo (Oe), ' + ', '.join(f'f SW n={n} (GHz)' for n in modos)
    np.savetxt(os.path.join(carpeta, nombre + '.txt'),
               np.column_stack([campos] + [frecuencias[n] for n in modos]),
               delimiter=',', header=encabezado, comments='')

    # ----- Gráfico -----
    fig, ax = plt.subplots(figsize=(10, 6))
    for n in modos:
        ax.plot(campos, frecuencias[n], '-', label=f'SW n = {n}')
    ax.set_xlabel('H (Oe)')
    ax.set_ylabel('f (GHz)')
    ax.set_title(rf'Modo de superficie (SW), k = {k_um:.4g} $\mu$m$^{{-1}}$, d = {d_nm:.4g} nm')
    ax.legend()
    ax.grid(True)
    fig.tight_layout()
    fig.savefig(os.path.join(carpeta, nombre + '.jpg'), dpi=300, bbox_inches='tight')
    _mostrar_o_cerrar(fig, graficar, figuras)

    return {'campos': campos, 'frecuencias': frecuencias}


# ==================================================
# f vs k (SW y BVW)
# ==================================================

def frecuencia_vs_k(campo=500, magn=140, A_ex=3.7e-7, espesor=100e-7, g=2.05, Q=0.0,
                    modos=(0, 1, 2), k_min=0, k_max=1e5, n_puntos=200,
                    carpeta='.', graficar=True, figuras=None):
    """
    Frecuencia de los modos de superficie (SW, k ⟂ M) y de volumen hacia atrás (BVW, k ∥ M)
    en función del número de onda, para un campo fijo.

    campo     : campo aplicado en el plano (Oe)              [500 Oe = 50 mT]
    magn      : magnetización de saturación M_s (emu/cm³)   [140 emu/cm³ = 140 kA/m, YIG]
    A_ex      : constante de intercambio (erg/cm)           [3.7e-7 erg/cm = 3.7 pJ/m]
    espesor   : espesor de la película (cm)                  [100e-7 cm = 100 nm]
    g         : factor g
    Q         : anisotropía perpendicular, como fracción de 4πM_s (0 = sin anisotropía)
    modos     : un modo (p. ej. 0) o varios (p. ej. (0, 1, 2))
    k_min, k_max : rango de números de onda (cm⁻¹)          [1e5 cm⁻¹ = 10 µm⁻¹]
    n_puntos  : cantidad de valores de k
    carpeta   : dónde se guardan el .txt y el .jpg (tiene que existir)
    graficar  : si es False, guarda el .jpg pero no abre la ventana
    figuras   : lista opcional; si se pasa, se le agrega la figura y no se cierra

    Devuelve un diccionario: 'k' (µm⁻¹), 'SW' {n: array (GHz)} y 'BVW' {n: array (GHz)}.
    """
    modos = _lista_modos(modos)
    M, A, d = _a_si(magn, A_ex, espesor)
    H = campo * OE_A_T
    k_si = np.linspace(k_min, k_max, int(n_puntos)) * CM1_A_M1                  # m⁻¹
    k_um = k_si * M1_A_UM1                                                      # µm⁻¹ (salida)

    resultado = {'k': k_um}
    for tipo in ('SW', 'BVW'):
        resultado[tipo] = {n: _omega(tipo, H, k_si, n, M, A, d, g, Q) / (2 * np.pi * 1e9) for n in modos}

    d_nm = espesor * 1e7
    nombre = f'SW_BVW_f_vs_k_H{campo:.4g}Oe_d{d_nm:.4g}nm'

    # ----- Guardar txt (k en µm⁻¹, f en GHz) -----
    columnas = [k_um]
    encabezado = ['k (um-1)']
    for tipo in ('SW', 'BVW'):
        for n in modos:
            columnas.append(resultado[tipo][n])
            encabezado.append(f'f {tipo} n={n} (GHz)')
    np.savetxt(os.path.join(carpeta, nombre + '.txt'), np.column_stack(columnas),
               delimiter=',', header=', '.join(encabezado), comments='')

    # ----- Gráfico: mismo color por modo; SW línea llena, BVW punteada -----
    fig, ax = plt.subplots(figsize=(10, 6))
    colores = plt.rcParams['axes.prop_cycle'].by_key()['color']
    for i, n in enumerate(modos):
        color = colores[i % len(colores)]
        ax.plot(k_um, resultado['SW'][n], '-', color=color, label=f'SW n = {n}')
        ax.plot(k_um, resultado['BVW'][n], '--', color=color, label=f'BVW n = {n}')
    ax.set_xlabel(r'k ($\mu$m$^{-1}$)')
    ax.set_ylabel('f (GHz)')
    ax.set_title(f'Modos SW y BVW, H = {campo:.4g} Oe, d = {d_nm:.4g} nm')
    ax.legend()
    ax.grid(True)
    fig.tight_layout()
    fig.savefig(os.path.join(carpeta, nombre + '.jpg'), dpi=300, bbox_inches='tight')
    _mostrar_o_cerrar(fig, graficar, figuras)

    return resultado


def _mostrar_o_cerrar(fig, graficar, figuras):
    if figuras is not None:
        figuras.append(fig)
    if graficar:
        plt.show()
    elif figuras is None:
        plt.close(fig)


if __name__ == '__main__':
    # se ejecuta solo si corrés el archivo directamente, no cuando se importa
    carpeta = os.path.dirname(os.path.realpath(__file__))
    frecuencia_vs_campo_sw(carpeta=carpeta)
    # frecuencia_vs_k(carpeta=carpeta)
