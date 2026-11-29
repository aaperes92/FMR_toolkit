"""Variación angular de Hr en el plano (monocapa), por Smit-Beljers.

Lee el output de los ajustes de la variación angular experimental (por ejemplo
output_2peak.txt de fit_positive), calcula la curva teórica Hr(ángulo) con
anisotropía uniaxial + cúbica en el plano y grafica ambas para compararlas.
"""

import os
import time

import matplotlib.pyplot as plt
from fmrtoolkit.theory.smit_beljers import matriz_1capa
import numpy as np
from sympy import lambdify, rad, re, symbols
from fmrtoolkit.theory.free_energy import e_libre_IP_1L, e_libre_OP_1L


def _campos_sin_archivo(campo_min, campo_max, paso_campo):
    """Grilla de campos cuando no hay archivo experimental (campo_max incluido)."""
    if campo_min is None or campo_max is None:
        raise ValueError('Sin archivo de entrada hay que indicar campo_min y campo_max (Oe).')
    if not campo_min < campo_max:
        raise ValueError(f'campo_min ({campo_min}) tiene que ser menor que campo_max ({campo_max}).')
    return np.arange(campo_min, campo_max + paso_campo / 2, paso_campo)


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


def variacion_angular_ip(archivo=None,
                         Hu=20, Hc=175, magn=1155, ang_u=45, g=2.09,
                         frecuencia=23.9e9,
                         col_angulo=0, col_Hr=1, defasaje_deg=12,
                         margen_campo=400, paso_campo=20,
                         ang_inicio=0, ang_fin=185, paso_ang=5,
                         paso_phi_M=0.5, graficar=True, carpeta_salida=None, figuras=None,
                         campo_min=None, campo_max=None):
    """
    archivo       : output_*.txt de los ajustes de la variación angular experimental (opcional)
    Hu, Hc        : campos de anisotropía uniaxial y cúbica (Oe)
    magn          : magnetización (emu/cm³)
    ang_u         : dirección del eje fácil uniaxial (grados)
    g, frecuencia : factor g y frecuencia de medición (Hz)
    col_angulo    : columna del ángulo en el archivo (la 0)
    col_Hr        : columna del Hr experimental que se compara
    defasaje_deg  : corrimiento de los ángulos experimentales para que coincidan con la teoría
    margen_campo  : Oe que se agregan por debajo y por encima del rango experimental
    paso_campo    : paso de campo de la simulación (Oe)
    ang_inicio, ang_fin, paso_ang : ángulos del campo que se simulan (grados, ang_fin incluido)
    paso_phi_M    : paso en grados para buscar el ángulo de equilibrio de M
    graficar      : True -> muestra la figura (el PDF se guarda siempre)
    carpeta_salida: dónde se guardan el .txt y el .pdf. None -> en la carpeta de `archivo`
                    (o en la carpeta actual si no hay archivo)
    figuras       : lista opcional; si se pasa, se le agrega la figura y no se cierra
    campo_min, campo_max : rango de campos de la simulación (Oe), SOLO si no hay archivo.
                    Con archivo se ignoran y el rango sale de los datos ± margen_campo.

    Sin archivo (archivo=None) se calcula solo la teoría en [campo_min, campo_max]; si en
    algún ángulo la resonancia no cae en ese rango, se lanza ValueError.
    """
    inicio = time.time()

    # ==================================================
    # DATOS EXPERIMENTALES
    # ==================================================

    if archivo is not None:
        data = np.loadtxt(archivo, skiprows=1, delimiter=',')
        angulo_exp = data[:, col_angulo]
        Hr_exp = data[:, col_Hr]

        # Rango de campos de la simulación: el experimental más un margen de seguridad
        campos = np.arange(np.nanmin(Hr_exp) - margen_campo,
                           np.nanmax(Hr_exp) + margen_campo, paso_campo)
        consejo = 'Aumentá margen_campo'
    else:
        # Sin datos experimentales: solo teoría, en el rango de campos indicado
        angulo_exp = Hr_exp = None
        campos = _campos_sin_archivo(campo_min, campo_max, paso_campo)
        consejo = 'Cambiá campo_min / campo_max'

    if Hr_exp is not None:
        Hc_sugerido = np.nanmax(Hr_exp) - np.nanmin(Hr_exp)
        print(f'Variación experimental de Hr: {Hc_sugerido:.0f} Oe (orientativo para elegir Hc)')

    # ==================================================
    # PARÁMETROS
    # ==================================================

    h, frec, angmagn, angazimut = symbols('h, frec, angmagn, angazimut')

    beta = float(rad(ang_u))          # dirección del eje fácil uniaxial en radianes
    Ku = magn*Hu/2
    Kc = magn*Hc/2

    BX = np.float64(2*np.pi*frecuencia)

    # Ángulo de M: se busca en toda la vuelta (0-360°) para que funcione con el campo > 180°
    ang_Ma_deg = np.arange(0, 360, paso_phi_M)
    ang_Ma_rad = np.deg2rad(ang_Ma_deg)

    angulo_IP = []
    Hr = []

    for valor in np.arange(ang_inicio, ang_fin + paso_ang/2, paso_ang):
        angcamp = float(rad(valor))   # ángulo del campo en radianes

        Elibre = e_libre_IP_1L(angazimut, angmagn, h, angcamp, magn, Kc, Ku, beta)

        m = matriz_1capa(Elibre, angazimut, angmagn, frec, magn, g, damp=0)
        # ==================================================
        # ÁNGULO DE EQUILIBRIO Y FRECUENCIA PARA CADA CAMPO
        # ==================================================

        lista_min = []

        C_inv = np.linalg.inv(np.array(m.diff(frec).evalf(), dtype=complex))
        K_num = lambdify((angmagn, angazimut, h), m.subs(frec, 0), 'numpy')
        energia_num = lambdify((angmagn, angazimut, h), Elibre, 'numpy')

        for campo in campos:

            Elibre_campo = energia_num(ang_Ma_rad, np.pi/2, campo)   # M en el plano, todos los ángulos
            
            ang_a = ang_Ma_rad[np.argmin(Elibre_campo)]
            
            raices = np.linalg.eigvals(-C_inv @ np.array(K_num(ang_a, np.pi/2, campo), dtype=complex))
            omega = raices.real.max()          # la raíz de parte real positiva, en rad/s        

            lista_min.append([campo,valor,omega])  

        matriz = np.array(lista_min)

        # ==================================================
        # INTERPOLACIÓN LINEAL: campo donde la frecuencia cruza BX
        # ==================================================

        f_primera = float(re(matriz[0][2]))
        f_ultima = float(re(matriz[-1][2]))

        if f_primera >= BX:
            raise ValueError(f'{valor:.0f}°: la resonancia está por DEBAJO de {campos[0]:.0f} Oe. '
                             f'{consejo} o revisá Ms y las anisotropías.')

        for i in range(1, len(matriz)):
            if re(matriz[i][2]) >= BX:
                H0, H1 = float(matriz[i-1][0]), float(matriz[i][0])
                f0, f1 = float(re(matriz[i-1][2])), float(re(matriz[i][2]))
                h_res = H0 + (BX - f0) * (H1 - H0) / (f1 - f0)

                angulo_IP.append(valor)
                Hr.append(h_res)
                print(f'{valor:5.1f}°  Hr = {h_res:.1f} Oe')
                break
        else:
            raise ValueError(f'{valor:.0f}°: la resonancia está por ENCIMA de {campos[-1]:.0f} Oe '
                             f'(f máx = {f_ultima/(2*np.pi)/1e9:.2f} GHz). '
                             f'{consejo} o revisá Ms y las anisotropías.')

    angulo_IP = np.array(angulo_IP)
    Hr = np.array(Hr)

    # ==================================================
    # GUARDAR (en la misma carpeta que el archivo experimental)
    # ==================================================

    carpeta = _carpeta_resultados(archivo, carpeta_salida)
    nombre = f'output_angular_IP_teoria_magn{magn}_eje{ang_u}'

    np.savetxt(os.path.join(carpeta, nombre + '.txt'), np.column_stack((angulo_IP, Hr)),
               delimiter=',', header='Angulo,Hr', comments='')

    # ==================================================
    # GRÁFICA (el PDF se guarda siempre; la ventana solo si graficar=True)
    # ==================================================

    fig, ax = plt.subplots(figsize=(7, 5))
    ax.plot(angulo_IP, Hr, 'o--', label='Teoría', markersize=3)
    if Hr_exp is not None:
        ax.plot(angulo_exp - defasaje_deg, Hr_exp, 's', label='Experimento', markersize=4)
    ax.set_xlabel('Ángulo (deg)')
    ax.set_ylabel('Hr (Oe)')
    ax.set_title('IP angular variation')
    ax.legend()
    ax.grid(True)
    fig.savefig(os.path.join(carpeta, nombre + '.pdf'), bbox_inches='tight')

    if figuras is not None:
        figuras.append(fig)
    if graficar:
        plt.show()
    elif figuras is None:
        plt.close(fig)

    print(f'Tiempo: {time.time() - inicio:.1f} s')

    return angulo_IP, Hr

# ==================================================
# VARIACIÓN ANGULAR FUERA DEL PLANO (OP)
# ==================================================

def variacion_angular_op(archivo=None,
                         magn=785, g=2.11, frecuencia=9.78e9,
                         col_angulo=0, col_Hr=1, defasaje_deg=-3,
                         margen_campo=90, paso_campo=80,
                         ang_inicio=0, ang_fin=180, paso_ang=5,
                         paso_phi_M=0.05, graficar=True, carpeta_salida=None, figuras=None,
                         campo_min=None, campo_max=None):
    """
    Variación angular de Hr con el campo rotando fuera del plano
    (monocapa sin anisotropía en el plano, por ejemplo Py).

    Ejes: la normal de la película es el eje y. El campo y M rotan en el plano x-y
    (angazimut = pi/2), así que no hay singularidad cuando M queda perpendicular.
    Ángulo del campo: 0° = en el plano de la película, 90° = perpendicular.

    archivo       : output_*.txt de los ajustes de la variación angular OP experimental (opcional)
    magn          : magnetización efectiva (emu/cm³)
    g, frecuencia : factor g y frecuencia de medición (Hz)
    col_angulo    : columna del ángulo en el archivo (la 0)
    col_Hr        : columna del Hr experimental que se compara
    defasaje_deg  : corrimiento de los ángulos experimentales para que coincidan con la teoría
    margen_campo  : Oe que se agregan por debajo y por encima del rango experimental
                    (tiene que ser mayor que paso_campo)
    paso_campo    : paso de campo de la simulación (Oe)
    ang_inicio, ang_fin, paso_ang : ángulos del campo que se simulan (grados, ang_fin incluido)
    paso_phi_M    : paso en grados para buscar el ángulo de equilibrio de M
    graficar      : True -> muestra la figura (el PDF se guarda siempre)
    carpeta_salida: dónde se guardan el .txt y el .pdf. None -> en la carpeta de `archivo`
                    (o en la carpeta actual si no hay archivo)
    figuras       : lista opcional; si se pasa, se le agrega la figura y no se cierra
    campo_min, campo_max : rango de campos de la simulación (Oe), SOLO si no hay archivo.
                    Con archivo se ignoran y el rango sale de los datos ± margen_campo.

    Sin archivo (archivo=None) se calcula solo la teoría en [campo_min, campo_max]; si en
    algún ángulo la resonancia no cae en ese rango, se lanza ValueError.
    """
    inicio = time.time()

    # ==================================================
    # DATOS EXPERIMENTALES
    # ==================================================

    if archivo is not None:
        data = np.loadtxt(archivo, skiprows=1, delimiter=',')
        angulo_exp = data[:, col_angulo]
        Hr_exp = data[:, col_Hr]

        # Rango de campos de la simulación: el experimental más un margen de seguridad
        campos = np.arange(np.nanmin(Hr_exp) - margen_campo,
                           np.nanmax(Hr_exp) + margen_campo, paso_campo)
        consejo = 'Aumentá margen_campo'
    else:
        # Sin datos experimentales: solo teoría, en el rango de campos indicado
        angulo_exp = Hr_exp = None
        campos = _campos_sin_archivo(campo_min, campo_max, paso_campo)
        consejo = 'Cambiá campo_min / campo_max'

    # ==================================================
    # PARÁMETROS
    # ==================================================

    h, frec, angmagn, angazimut = symbols('h, frec, angmagn, angazimut')

    gamma = np.float64(8794000*g)
    BX = np.float64(2*np.pi*frecuencia)

    # Con el campo perpendicular: ω/γ = Hr - 4πM  ->  M = (Hr_max - ω/γ) / 4π
    if Hr_exp is not None:
        M_sugerida = (np.nanmax(Hr_exp) - BX/gamma) / (4*np.pi)
        print(f'Valor sugerido de la magnetización: {M_sugerida:.1f} emu/cm³')

    # Ángulo de M en el plano x-normal: toda la vuelta, por si el campo pasa de 180°
    ang_M_deg = np.arange(0, 185, paso_phi_M)
    ang_M_rad = np.deg2rad(ang_M_deg)

    angulo_OP = []
    ang_eq = []
    Hr = []

    for valor in np.arange(ang_inicio, ang_fin + paso_ang/2, paso_ang):
        angcamp = float(rad(valor))   # ángulo del campo en radianes

        Elibre = e_libre_OP_1L(angazimut, angmagn, h, angcamp, magn)

        m = matriz_1capa(Elibre, angazimut, angmagn, frec, magn, g, damp=0)
        
        # ==================================================
        # ÁNGULO DE EQUILIBRIO Y FRECUENCIA PARA CADA CAMPO
        # ==================================================

        lista_min = []

        C_inv = np.linalg.inv(np.array(m.diff(frec).evalf(), dtype=complex))
        K_num = lambdify((angmagn, angazimut, h), m.subs(frec, 0), 'numpy')
        energia_num = lambdify((angmagn, angazimut, h), Elibre, 'numpy')

        for campo in campos:

            Elibre_campo = energia_num(ang_M_rad, np.pi/2, campo)   # M en el plano, todos los ángulos
            
            ang_a = ang_M_rad[np.argmin(Elibre_campo)]
            
            raices = np.linalg.eigvals(-C_inv @ np.array(K_num(ang_a, np.pi/2, campo), dtype=complex))
            omega = raices.real.max()          # la raíz de parte real positiva, en rad/s        

            lista_min.append([campo, omega, np.rad2deg(ang_a)])
        matriz = np.array(lista_min)

        # ==================================================
        # INTERPOLACIÓN LINEAL: campo donde la frecuencia cruza BX
        # ==================================================

        f_primera = float(re(matriz[0][1]))
        f_ultima = float(re(matriz[-1][1]))

        if f_primera >= BX:
            raise ValueError(f'{valor:.0f}°: la resonancia está por DEBAJO de {campos[0]:.0f} Oe. '
                             f'{consejo} o revisá Ms.')

        for i in range(1, len(matriz)):
            if re(matriz[i][1]) >= BX:
                H0, H1 = float(matriz[i-1][0]), float(matriz[i][0])
                f0, f1 = float(re(matriz[i-1][1])), float(re(matriz[i][1]))
                h_res = H0 + (BX - f0) * (H1 - H0) / (f1 - f0)

                angulo_OP.append(valor)
                ang_eq.append(float(matriz[i][2]))
                Hr.append(h_res)
                print(f'{valor:5.1f}°  Hr = {h_res:.1f} Oe   ángulo de M = {float(matriz[i][2]):.1f}°')
                break
        else:
            raise ValueError(f'{valor:.0f}°: la resonancia está por ENCIMA de {campos[-1]:.0f} Oe '
                             f'(f máx = {f_ultima/(2*np.pi)/1e9:.2f} GHz). '
                             f'{consejo} o revisá Ms.')

    angulo_OP = np.array(angulo_OP)
    ang_eq = np.array(ang_eq)
    Hr = np.array(Hr)

    # ==================================================
    # GUARDAR (en la misma carpeta que el archivo experimental)
    # ==================================================

    carpeta = _carpeta_resultados(archivo, carpeta_salida)
    nombre = f'output_angular_OP_teoria_magn{magn}'

    np.savetxt(os.path.join(carpeta, nombre + '.txt'), np.column_stack((angulo_OP, ang_eq, Hr)),
               delimiter=',', header='anguloH,anguloM,Hr', comments='')

    # ==================================================
    # GRÁFICA (el PDF se guarda siempre; la ventana solo si graficar=True)
    # ==================================================

    fig, ax = plt.subplots(figsize=(7, 5))
    ax.plot(angulo_OP, Hr, 'o--', label='Teoría', markersize=3)
    if Hr_exp is not None:
        ax.plot(angulo_exp - defasaje_deg, Hr_exp, 's', label='Experimento', markersize=4)
    ax.set_xlabel('Ángulo (deg)')
    ax.set_ylabel('Hr (Oe)')
    ax.set_title('OP angular variation')
    ax.legend()
    ax.grid(True)
    fig.savefig(os.path.join(carpeta, nombre + '.pdf'), bbox_inches='tight')

    if figuras is not None:
        figuras.append(fig)
    if graficar:
        plt.show()
    elif figuras is None:
        plt.close(fig)

    print(f'Tiempo: {time.time() - inicio:.1f} s')

    return angulo_OP, ang_eq, Hr


if __name__ == '__main__':
    # se ejecuta solo si corrés el archivo directamente, no cuando se importa
    archivo = r"C:\Disco D\Study\Phd Bariloche\FeCoB\datos\output_1peak.txt"
    variacion_angular_ip(archivo)
