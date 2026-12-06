"""Timing table and timeline plot of a sequence run.

    python analyse_run.py ../run/<stamp>

Writes timing_table.csv, timing_table.md and run_timeline.png into the run folder.
"""
import csv
import sys
from collections import defaultdict

import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({"font.size": 9.5, "axes.labelsize": 10, "legend.fontsize": 9.5})

FIRST_FIELD_MM, FIELD_PITCH_MM, STEPS_PER_MM = 60.0, 15.0, 25
HAND_S = (5, 10)               # assumed operator time per slide: drop it in and take it off


def load(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def timing(run):
    ph = load(f"{run}/phases.csv"); at = load(f"{run}/attempts.csv")
    for p in ph:
        p["slide"] = int(p["slide"]); p["duration"] = float(p["duration"]); p["t_start"] = float(p["t_start"])
    slides = sorted({p["slide"] for p in ph if p["slide"] > 0})
    retaken = {int(a["slide"]) for a in at if int(a["attempt"]) > 0}
    flagged = {int(a["slide"]) for a in at if a["passed"] == "0"}
    clean = [s for s in slides if s not in retaken and s not in flagged and s > 1]   # slide 1 starts nearer the tower
    per = defaultdict(lambda: defaultdict(float))
    for p in ph:
        if p["slide"] > 0:
            per[p["slide"]][p["phase"]] += p["duration"]
    order = ["to tower", "drop slide", "move", "settle", "capture", "check", "push out"]
    label = {"to tower": "tray back to the tower", "drop slide": "slide drops and rests",
             "move": "moves to the 4 fields", "settle": "settle (4 x 0.3 s)",
             "capture": "capture (4 x 0.5 s, assumed)", "check": "quality check (4 pictures)",
             "push out": "push out to the platform"}
    rows = [(label[k], np.mean([per[s][k] for s in clean])) for k in order]
    t_clean = sum(v for _, v in rows)
    t_all = np.mean([sum(per[s].values()) for s in slides if s > 1])
    start = sum(p["duration"] for p in ph if p["slide"] == 0 and p["phase"] in ("home", "calibration"))
    n_pic = len(at); n_retake = sum(int(a["attempt"]) > 0 for a in at)
    retake_s = np.mean([per[s]["settle"] + per[s]["capture"] + per[s]["check"] for s in clean]) / 4
    out = [("Once per run: home + dark and flat frame", start)] + rows + [
        ("Machine time per slide, no retakes", t_clean),
        ("Machine time per slide, this run (faults, retakes)", t_all),
        ("One retake (settle + capture + check)", retake_s + 0.5)]
    sph = [("Slides per hour, machine only", 3600 / t_clean)] + \
          [(f"Slides per hour with {h} s hand time per slide", 3600 / (t_clean + h)) for h in HAND_S] + \
          [("Slides per hour, this run with 10 s hand time", 3600 / (t_all + HAND_S[1]))]
    with open(f"{run}/timing_table.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["step", "value"])
        w.writerows([(a, f"{b:.2f} s") for a, b in out] + [(a, f"{b:.0f}") for a, b in sph])
    with open(f"{run}/timing_table.md", "w") as f:
        f.write("| Step | Time |\n|---|---|\n")
        f.writelines(f"| {a} | {b:.1f} s |\n" for a, b in out)
        f.writelines(f"| {a} | {b:.0f} |\n" for a, b in sph)
        final = {(a["slide"], a["field"]): a for a in at}
        f.write(f"\n{len(slides)} slides, {n_pic} pictures, {n_retake} retakes, "
                f"{sum(a['passed'] == '0' for a in final.values())} flagged fields.\n")
    print(open(f"{run}/timing_table.md").read())
    return ph, at


def timeline(run, ph, at):
    """Tray position against machine time (picture rendering left out) with every capture."""
    tr = load(f"{run}/tray_trace.csv")
    segs = [(float(p["wall_start"]), float(p["wall_end"]), float(p["t_start"]), p["duration"]) for p in ph]
    t, x = [], []
    k = 0
    for r in tr:
        tw = float(r["time_s"])
        while k < len(segs) and segs[k][1] < tw:
            k += 1
        if k < len(segs) and segs[k][0] <= tw <= segs[k][1]:
            ws, we, vs, vd = segs[k]
            t.append(vs + (tw - ws) * (vd / (we - ws) if we > ws else 0)); x.append(int(r["tray_steps"]) / STEPS_PER_MM)
    fig, ax = plt.subplots(figsize=(7.4, 3.1), dpi=300)
    ax.plot(t, x, color="#2f4f7f", lw=1.3, label="tray position")
    caps = [p for p in ph if p["phase"] == "capture" and p["slide"] > 0]
    last = {}
    for a in at:
        last[(a["slide"], a["field"])] = a
    style = {"pass": ("#2e9e5b", "o", "passed"), "retake": ("#e08a1e", "o", "failed, retaken"),
             "flag": ("#c0392b", "X", "failed, flagged")}
    used = set()
    for p, a in zip(caps, at):
        final = last[(a["slide"], a["field"])]
        kind = "pass" if a["passed"] == "1" else ("flag" if a is final else "retake")
        c, mk, lab = style[kind]
        pos = FIRST_FIELD_MM + (int(a["field"]) - 1) * FIELD_PITCH_MM
        ax.scatter(p["t_start"] + p["duration"] / 2, pos, s=34 if mk == "X" else 22, color=c, marker=mk,
                   zorder=4, label=None if kind in used else lab)
        used.add(kind)
    for s in sorted({p["slide"] for p in ph if p["slide"] > 0}):
        ts = [p["t_start"] for p in caps if p["slide"] == s]
        ax.text(np.mean(ts), 128, f"slide {s}", fontsize=9.5, color="#333", ha="center")
    # one short note per kind of event
    notes = {}
    for p, a in zip(caps, at):
        s = int(a["slide"])
        if s in notes:
            continue
        if "defocus_um" in a["injected"]:
            notes[s] = (None, "not flat:\nflagged")
        elif a["action"] == "exposure corrected":
            notes[s] = (None, "LED weak:\nexposure fixed")
        elif "shake_um" in a["injected"] and a["passed"] == "0":
            notes[s] = (None, "shaking:\nretaken")
    for s, (_, txt) in notes.items():
        tn = np.mean([p["t_start"] for p in caps if p["slide"] == s])
        ax.text(tn, 48, txt, fontsize=8, color="#7a3b00", ha="center", va="top")
    ax.set_xlabel("time (s)"); ax.set_ylabel("tray position (mm)")
    ax.set_ylim(-5, 190); ax.set_xlim(0, max(t))
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.16))
    fig.tight_layout(); fig.savefig(f"{run}/run_timeline.png")


if __name__ == "__main__":
    run = sys.argv[1].rstrip("/")
    ph, at = timing(run)
    timeline(run, ph, at)
