"""Plot a run: tray position over time, LED state and the moments images were taken.

    python plot_run.py ../run/<stamp>
"""
import csv
import sys

import matplotlib.pyplot as plt

plt.rcParams.update({"font.size": 12, "axes.labelsize": 13, "legend.fontsize": 11})

STEPS_PER_MM = 25
run_dir = sys.argv[1].rstrip("/")

t, x, led = [], [], []
with open(f"{run_dir}/tray_trace.csv") as f:
    for row in csv.DictReader(f):
        t.append(float(row["time_s"])); x.append(int(row["tray_steps"]) / STEPS_PER_MM)
        led.append(int(row["led"]) > 0)

shots = []
with open(f"{run_dir}/images.csv") as f:
    for row in csv.DictReader(f):
        shots.append((float(row["time_s"]), float(row["pos_mm"]), int(row["slide"])))

fig, ax = plt.subplots(figsize=(10, 4.6), dpi=220)
# shade the time the LED is on
on = None
for ti, li in zip(t, led):
    if li and on is None:
        on = ti
    if not li and on is not None:
        ax.axvspan(on, ti, color="#fff1c9", lw=0); on = None
if on is not None:
    ax.axvspan(on, t[-1], color="#fff1c9", lw=0)

ax.plot(t, x, color="#2f4f7f", lw=2.2, label="tray position")
ax.fill_between([], [], color="#fff1c9", label="LED on")
colours = {0: "#888888", 1: "#d0782f", 2: "#2f9c95", 3: "#9b4dca"}
for s in sorted({s for _, _, s in shots}):
    pts = [(ts, xs) for ts, xs, ss in shots if ss == s]
    ax.scatter(*zip(*pts), s=55, zorder=3, color=colours.get(s, "black"),
               label="calibration frames" if s == 0 else f"slide {s} images")
ax.set_xlabel("time (s)"); ax.set_ylabel("distance from home switch (mm)")
ax.set_xlim(0, t[-1]); ax.set_ylim(-5, 185)
ax.spines[["top", "right"]].set_visible(False)
ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.30))
fig.tight_layout()
fig.savefig(f"{run_dir}/run_plot.png")
print("saved", f"{run_dir}/run_plot.png")
