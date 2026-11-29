# `theory.spin_waves`

Spin-wave dispersion of an **in-plane magnetised thin film** (Kalinikos–Slavin), for the
thickness modes n = 0, 1, 2, … Two functions:

| Function | Modes | What it computes |
|---|---|---|
| `frecuencia_vs_campo_sw` | surface (SW, Damon–Eshbach) | f vs H at a fixed wave number k |
| `frecuencia_vs_k` | surface (SW) **and** backward volume (BVW) | f vs k at a fixed field H |

```python
from fmrtoolkit.theory.spin_waves import frecuencia_vs_campo_sw, frecuencia_vs_k

r1 = frecuencia_vs_campo_sw(k=2*3.14159/8.5e-4, modos=(0, 1, 2), carpeta="results")
r2 = frecuencia_vs_k(campo=500, magn=140, modos=0, carpeta="results")
```

## Model

M is in the plane, along the field. With k_n² = k² + (nπ/d)²:

```
X   = ω_H + ω_M λ² k_n²
SW  (k ⟂ M):  ω² = (X + ω_M P_n) · (X + ω_M (1 − Q − P_n))
BVW (k ∥ M):  ω² =  X · (X + ω_M (1 − Q − P_n))

P_n = (k²/k_n²) · [1 − (2/(1+δ_n0)) (k²/k_n²) (1 − (−1)^n e^(−kd)) / (kd)]
```

ω_H = γμ0H, ω_M = γμ0M_s, λ² = 2A/(μ0M_s²), γ = 2π · 13.996 GHz/T · g, and Q is a
perpendicular anisotropy given as a fraction of 4πM_s (it reduces the effective
magnetisation). For k → 0 and n = 0 both modes give the in-plane Kittel frequency with
M_eff = M_s(1 − Q). The exchange term uses k_n² in both factors.

The inputs are in **CGS** (like the rest of the toolkit); the equations are evaluated in
SI internally. Outputs: field in Oe, frequency in GHz, **k in µm⁻¹**.

Unit reminders: 1 emu/cm³ = 1 kA/m (780 emu/cm³ = 780 kA/m); 1 pJ/m = 10⁻⁷ erg/cm;
1 µm⁻¹ = 10⁴ cm⁻¹; 1 nm = 10⁻⁷ cm; 10 Oe = 1 mT.

## `frecuencia_vs_campo_sw(magn=780, A_ex=1.18e-6, espesor=280e-7, g=2.12, Q=0.025, k=2π/8.5e-4, modos=(0, 1, 2), campo_min=0, campo_max=1100, paso_campo=10, carpeta='.', graficar=True, figuras=None)`

Surface mode only.

| Parameter | Default | Unit | Description |
|---|---|---|---|
| `magn` | `780` | emu/cm³ | Saturation magnetisation M_s (780 emu/cm³ = 780 kA/m, Py) |
| `A_ex` | `1.18e-6` | erg/cm | Exchange constant (1.18e-6 erg/cm = 11.8 pJ/m) |
| `espesor` | `280e-7` | cm | Film thickness d (280 nm) |
| `g` | `2.12` | — | g factor |
| `Q` | `0.025` | — | Perpendicular anisotropy, fraction of 4πM_s |
| `k` | `2π/8.5e-4` | cm⁻¹ | Wave number (2π/8.5 µm = 7392 cm⁻¹ = 0.739 µm⁻¹) |
| `modos` | `(0, 1, 2)` | — | One mode (`0`) or several (`(0, 1, 2)`) |
| `campo_min`, `campo_max`, `paso_campo` | `0`, `1100`, `10` | Oe | Fields (`campo_max` included) |
| `carpeta` | `'.'` | — | Output folder (must exist) |
| `graficar` | `True` | — | Show the figure (the `.jpg` is saved anyway) |
| `figuras` | `None` | — | Optional list; the figure is appended and not closed |

**Returns** `{'campos': array (Oe), 'frecuencias': {n: array (GHz)}}`.

**Files** (in `carpeta`): `SW_f_vs_H_k<k>um-1_d<d>nm.txt` with columns
`Campo (Oe), f SW n=0 (GHz), f SW n=1 (GHz), …`, and the `.jpg` (300 dpi) with the same name.

## `frecuencia_vs_k(campo=500, magn=140, A_ex=3.7e-7, espesor=100e-7, g=2.05, Q=0.0, modos=(0, 1, 2), k_min=0, k_max=1e5, n_puntos=200, carpeta='.', graficar=True, figuras=None)`

Surface and backward-volume modes.

| Parameter | Default | Unit | Description |
|---|---|---|---|
| `campo` | `500` | Oe | In-plane applied field |
| `magn` | `140` | emu/cm³ | Saturation magnetisation (140 emu/cm³ = 140 kA/m, YIG) |
| `A_ex` | `3.7e-7` | erg/cm | Exchange constant (3.7 pJ/m) |
| `espesor` | `100e-7` | cm | Film thickness (100 nm) |
| `g` | `2.05` | — | g factor |
| `Q` | `0.0` | — | Perpendicular anisotropy, fraction of 4πM_s |
| `modos` | `(0, 1, 2)` | — | One mode or several |
| `k_min`, `k_max` | `0`, `1e5` | cm⁻¹ | Range of wave numbers (1e5 cm⁻¹ = 10 µm⁻¹) |
| `n_puntos` | `200` | — | Number of k values |
| `carpeta`, `graficar`, `figuras` | `'.'`, `True`, `None` | — | As above |

**Returns** `{'k': array (µm⁻¹), 'SW': {n: array (GHz)}, 'BVW': {n: array (GHz)}}`.

**Files** (in `carpeta`): `SW_BVW_f_vs_k_H<H>Oe_d<d>nm.txt` with columns
`k (um-1), f SW n=0 (GHz), …, f BVW n=0 (GHz), …`, and the `.jpg`. In the plot each mode has
one colour: SW solid line, BVW dashed.

## Notes

- Where ω² < 0 (unstable configuration) the frequency is stored as `nan`.
- At k = 0 the dipolar factor P_n is set to its limit (0), so the curves start at the
  Kittel frequency instead of giving a division by zero.
- Checks: the surface mode reproduces the original f vs H script exactly; for n = 0 the f vs k
  results reproduce the original SW/BVW script; for n ≥ 1 they differ because the exchange term
  now uses k_n² in both factors (as in Kalinikos–Slavin).
- Reference: B. A. Kalinikos and A. N. Slavin, *J. Phys. C* **19**, 7013 (1986).
