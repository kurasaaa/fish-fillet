> **SIMULATED. This is not data.** It is the outcome expected if the assumptions below hold.
> Use it as a planning baseline only; never report these numbers as results.
> The example study (table) was picked to sit at the median of the 1000 simulated studies, not the best one.

n = 30, whole mass 208-799 g

| Model | b (95% CI) | R² | adj R² | 10-fold CV R² | RMSE g | MAPE % | batch error % |
|---|---|---|---|---|---|---|---|
| vision | 1.44 (1.31-1.56) | 0.947 | 0.945 | 0.940 (0.936-0.943) | 15.0 | 7.3 | -0.01 |
| weight | 0.96 (0.89-1.03) | 0.961 | 0.959 | 0.956 (0.953-0.958) | 12.9 | 6.1 | -0.14 |
| combined | -0.16 (-1.06-0.73); 1.07 (0.47-1.66) | 0.960 | 0.957 | 0.952 (0.948-0.955) | 13.7 | 6.3 | -0.10 |

- Delta CV R² (vision + scale vs scale only): **-0.004**
- VIF (log area vs log mass): 74.7
- Yield %: mean 36.1, SD 2.49 pp, CV R² from area -0.08 (not predictable, as expected)
- Bias by size (vision, mean CV residual ± SE): 200-400 g: -2.0 ± 3.2 g (n=10); 400-600 g: -2.3 ± 6.2 g (n=10); 600-800 g: +4.4 ± 4.7 g (n=10)

Spread over 1000 simulated studies of the same size (CV R², 5th / median / 95th percentile):

- vision: 0.89 / 0.93 / 0.96
- weight: 0.93 / 0.95 / 0.98
- combined: 0.92 / 0.95 / 0.97
- yield: -0.23 / -0.12 / 0.01
- fitted b (vision): 1.38 / 1.48 / 1.58

Assumptions:

- whole_mass_g: stratified 200-800 g, equal fish per 100 g band (spec section 10)
- length_weight: W = 0.0175 * K * L_cm^3 (isometric growth, b = 3)
- condition_K: lognormal, SD 6 % (fatter/thinner fish of the same length)
- lateral_area: A = 0.25 * L_mm^2 * K^0.5 (fish lies on its side; the camera sees length x depth)
- area_measurement_error: lognormal, SD 3 % (segmentation, pose, fiducial scale)
- fillet_yield: normal, mean 36 %, SD 2.5 pp, independent of size (spec: pilot SD 2-3 pp)
- scale_error: normal, SD 1 g on whole and fillet mass
