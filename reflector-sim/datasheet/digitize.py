"""digitize the cartesian half of the radiation characteristics plot (datasheet p12, rendered at 200 dpi)"""
from PIL import Image
import numpy as np, json
image = np.array(Image.open('datasheet/p12-12.png').convert('L')).astype(float)
X0, X90, Y1, Y0 = 806, 1279, 1408, 1875.5  # pixel positions of 0 deg, 90 deg, Irel=1, Irel=0 (axis lines found by scan)
angles, values = [], []
for column in range(X0 + 3, X90 - 2):
    dark = image[1390:1880, column] < 90
    runs, start = [], None
    for index, value in enumerate(dark):
        if value and start is None:
            start = index
        if (not value or index == len(dark) - 1) and start is not None:
            runs.append((index - start, start, index)); start = None
    runs = [run for run in runs if 4 <= run[0] <= 14]  # curve stroke; skips 1-2 px gridlines and full-height lines
    if not runs:
        continue
    length, a, b = max(runs)
    y = 1390 + (a + b - 1) / 2
    angles.append((column - X0) / (X90 - X0) * 90); values.append((Y0 - y) / (Y0 - Y1))
angles, values = np.array(angles), np.array(values)
grid = np.arange(0, 91, 1.0)
table = np.interp(grid, angles, values); table[0] = 1.0
json.dump({"source": "OSRAM GW PUSTA1.PM datasheet v1.8 (2024-10-10) p12, Radiation Characteristics, Tj=85C, digitized from the plot",
           "angle_deg": grid.tolist(), "relative_intensity": [round(float(v), 4) for v in table]},
          open('datasheet/radiation_pattern.json', 'w'))
theta = np.radians(grid); flux = table * np.sin(theta); lambert = np.cos(theta) * np.sin(theta)
for a in range(0, 91, 10): print(a, round(float(table[a]), 3), 'lambert', round(np.cos(np.radians(a)), 3))
for a in (30, 45, 60, 75): print('flux within', a, round(np.cumsum(flux)[a] / flux.sum(), 3), 'lambert', round(np.cumsum(lambert)[a] / lambert.sum(), 3))
