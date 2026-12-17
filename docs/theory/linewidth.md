# `theory.linewidth`

Theoretical **angular dependence of the FMR linewidth** of a single layer, split into its
contributions, compared with an experimental angular series (for example
`output_1peak.txt` from [`fit_positive`](../experiment/fit_positive.md)).

For every field angle the resonance field Hr is computed by Smit–Beljers (same free
energy and same matrix as [`single_layer`](single_layer.md)) and, from it, the
peak-to-peak linewidth:

$$\Delta H_{pp} = \Delta H_0 + \Delta H_{\text{Gilbert}} + \Delta H_{\text{TMS}} + \Delta H_M + \Delta H_\theta$$

| Contribution | Parameter | How it is computed | IP | OP |
|---|---|---|:-:|:-:|
| Gilbert with dragging | `damp` | $\Delta H = 2\Gamma / (\sqrt{3}\,\partial\omega_r/\partial H)$ | ✓ | ✓ |
| Constant inhomogeneous width | `dH0` | Added as is | ✓ | ✓ |
| Magnetisation spread | `dM` | $\lvert\partial H_r/\partial M\rvert \cdot \Delta M$ | ✓ | ✓ |
| Mosaicity | `dtheta_deg` | $\lvert\partial H_r/\partial \theta_H\rvert \cdot \Delta\theta$ | ✓ | ✓ |
| Two-magnon scattering | `G_tms`, `ang_tms` | See below | ✓ | — |

Each contribution is **zero when its parameter is zero**, so the user chooses which ones
to include. The parameters are **not fitted**: they are chosen by hand. Only the angular
offset between theory and experiment can be fitted automatically (`defasaje_deg=None`).

```python
from fmrtoolkit.theory.linewidth import ancho_linea_ip, ancho_linea_op

# Theory only, in plane, every contribution switched on
r = ancho_linea_ip(magn=790, g=2.2, frecuencia=9.76e9, Hu=59, damp=0.0089,
                   dH0=5, dM=10, dtheta_deg=1, G_tms=20, ang_tms=0, paso_ang=2)

# Out of plane, with the experiment and automatic angular offset
r = ancho_linea_op("path/to/output_1peak.txt", magn=692.1, g=2.0948, frecuencia=9.38e9,
                   damp=0.0081, dH0=5, dM=0.557, dtheta_deg=0.01,
                   col_err_ancho=4, defasaje_deg=None, ang_fin=180, paso_ang=1)
```

## How it is computed

Everything is **numerical**, from the free energies [`e_libre_IP_1L`](free_energy.md) and
[`e_libre_OP_1L`](free_energy.md) and the matrix [`matriz_1capa`](smit_beljers.md); there
are no closed formulas for Hr.

- **Equilibrium of M:** coarse search on a 1° grid over the full turn, refined with
  `brentq` on dE/dφ (symbolic derivative).
- **Resonance field:** `brentq` on the Smit–Beljers frequency (xtol = 1e-9 Oe), without
  damping, recomputing the equilibrium at every field. This is more accurate than the
  linear interpolation of `single_layer`, which matters because three contributions are
  derivatives of Hr.
- **Gilbert with dragging** (Eq. 8 of Suhl, as used by Dubowik): Γ is the imaginary
  part of the eigenvalue of the matrix **with** damping α; ∂ω_r/∂H is the total
  derivative of the frequency **without** damping, recomputing the equilibrium (so it
  includes the dragging of M behind the field). To first order in α it reduces to
  $2\alpha\omega/(\sqrt{3}\gamma)$ when M is parallel to the field.
- **ΔM and mosaicity:** centred differences of Hr with respect to `magn` (Hu and Hc kept
  fixed) and to the field angle.
- **TMS** (in plane only), with $\omega_0 = \gamma\,4\pi M$ and φ_M the equilibrium angle of M:

$$\Delta H_{\text{TMS}} = G_{\text{tms}}\cos^2(\varphi_M - \varphi_{\text{tms}})\,
\arcsin\sqrt{\frac{\sqrt{\omega^2 + (\omega_0/2)^2} - \omega_0/2}{\sqrt{\omega^2 + (\omega_0/2)^2} + \omega_0/2}}$$

**Automatic angular offset** (`defasaje_deg=None`, needs `archivo`): the offset d that
minimises Σ[Hr_exp − Hr_teo(angle_exp − d)]² is searched with a 1° sweep over
±`rango_defasaje_deg` and refined with `minimize_scalar`. The function prints the offset
and the RMS of Hr, and returns it in the dictionary.

## `ancho_linea_ip(archivo=None, magn=790, g=2.2, frecuencia=9.76e9, Hu=59, Hc=0, ang_u=0, damp=0.042, dH0=0, dM=0, dtheta_deg=0, G_tms=0, ang_tms=0, col_angulo=0, col_Hr=1, col_ancho=2, col_err_ancho=None, defasaje_deg=0, rango_defasaje_deg=45, ang_inicio=0, ang_fin=180, paso_ang=5, graficar=True, carpeta_salida=None, figuras=None)`

Field rotating **in the plane**. Energy: `e_libre_IP_1L` (Zeeman, shape, uniaxial and cubic).

### Parameters

| Parameter | Default | Unit | Description |
|---|---|---|---|
| `archivo` | `None` | — | Experimental angular file (`output_*.txt`). Optional: without it only the theory is computed |
| `magn` | `790` | emu/cm³ | Magnetisation |
| `g` | `2.2` | — | g factor |
| `frecuencia` | `9.76e9` | **Hz** | Measurement frequency |
| `Hu`, `Hc` | `59`, `0` | Oe | Uniaxial and cubic anisotropy fields |
| `ang_u` | `0` | deg | Direction of the uniaxial easy axis |
| `damp` | `0.042` | — | Gilbert damping α. `0` = no Gilbert contribution |
| `dH0` | `0` | Oe | Constant inhomogeneous width |
| `dM` | `0` | emu/cm³ | Spread of the magnetisation |
| `dtheta_deg` | `0` | deg | Mosaicity: spread of the angle between the field and the anisotropy axes |
| `G_tms` | `0` | Oe | Two-magnon scattering strength. `0` = no TMS |
| `ang_tms` | `0` | deg | Direction of maximum TMS |
| `col_angulo`, `col_Hr`, `col_ancho` | `0`, `1`, `2` | — | Columns of angle, Hr and peak-to-peak width in `archivo` |
| `col_err_ancho` | `None` | — | Column of the width error (`4` in `output_1peak.txt`), for error bars |
| `defasaje_deg` | `0` | deg | Shift of the experimental angles (plotted at `angle − defasaje_deg`). `None` = fitted automatically |
| `rango_defasaje_deg` | `45` | deg | The automatic offset is searched within ± this value |
| `ang_inicio`, `ang_fin`, `paso_ang` | `0`, `180`, `5` | deg | Field angles that are computed (`ang_fin` included) |
| `graficar` | `True` | — | Show the figure (the `.txt` and `.pdf` are saved anyway) |
| `carpeta_salida` | `None` | — | Folder for the output files. `None` = folder of `archivo` (current folder without a file) |
| `figuras` | `None` | — | Optional list. If given, the figure is appended to it and not closed (used by the GUI) |

### Return value

A dictionary with the arrays `angulo`, `Hr`, `ang_M`, `dH_gilbert`, `dH0`, `dH_tms`,
`dH_M`, `dH_theta`, `dH_total` (deg and Oe) and the float `defasaje_deg`.

### Output files

| File | Content |
|---|---|
| `output_ancho_IP_magn<magn>_dM<dM>_dtheta<dtheta_deg>.txt` | Columns `angulo, Hr, ang_M, dH_gilbert, dH0, dH_tms, dH_M, dH_theta, dH_total` |
| `output_ancho_IP_magn<magn>_dM<dM>_dtheta<dtheta_deg>.pdf` | Top: Hr, theory and experiment. Bottom: total ΔH_pp and each contribution, with the measured width |

## `ancho_linea_op(archivo=None, magn=790, g=2.2, frecuencia=9.76e9, damp=0.042, dH0=0, dM=0, dtheta_deg=0, col_angulo=0, col_Hr=1, col_ancho=2, col_err_ancho=None, defasaje_deg=0, rango_defasaje_deg=45, ang_inicio=0, ang_fin=90, paso_ang=5, graficar=True, carpeta_salida=None, figuras=None)`

Field rotating **out of plane**, for a single layer without in-plane anisotropy. Energy:
`e_libre_OP_1L`. Angle of the field: **0° = in the film plane, 90° = along the normal**.
There is no TMS contribution.

Same parameters as `ancho_linea_ip`, without `Hu`, `Hc`, `ang_u`, `G_tms` and `ang_tms`,
and with these differences:

| Parameter | Default | Unit | Description |
|---|---|---|---|
| `magn` | `790` | emu/cm³ | **Effective** magnetisation M_eff (includes any perpendicular anisotropy) |
| `dM` | `0` | emu/cm³ | Spread of M_eff. In terms of 4πM_eff: Δ(4πM_eff) [Oe] = 4π·`dM` |
| `dtheta_deg` | `0` | deg | Mosaicity: spread of the local film normal |
| `ang_fin` | `90` | deg | Last field angle |

### Return value and output files

As in `ancho_linea_ip`, without `dH_tms` (dictionary and `.txt`), and with `OP` instead of
`IP` in the file names.

## Warnings and errors

The functions do not stop on a bad angle. They print a line containing `AVISO` (shown as a
warning in the GUI) when:

- no resonance is found at some angle: that row is left as NaN;
- `damp` > 0.3: the damped eigenvalue no longer identifies the mode reliably;
- `defasaje_deg=None` without `archivo`: an offset of 0 is used.

## Self-test

`_pruebas()` runs eight checks against analytical limits (Gilbert = 2αω/(√3γ) when M is
parallel to the field, ΔM against Kittel, mosaicity zero at the extrema of Hr, TMS formula,
total = sum of the contributions):

```python
from fmrtoolkit.theory.linewidth import _pruebas
_pruebas()          # prints OK/FALLA for each check and returns True if all pass
```

## Known limitations

- Mosaicity is first order in Δθ: it vanishes where Hr has a maximum or a minimum
  (for example 0° and 90° out of plane), where the second-order term would dominate.
- The out-of-plane geometry has no in-plane anisotropy; a perpendicular anisotropy is
  included only through M_eff.
- The Gilbert width is first order in α (Γ is linear in α).
