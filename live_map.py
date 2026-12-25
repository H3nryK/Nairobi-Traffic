"""Film a normal day and a day with a road closed, then open both as a live map.

    python live_map.py "Uhuru Highway" 20000 1 50 5

The numbers are: cars, seed, % of drivers who avoid jams, and minutes between matatus (0 = none).
"""
import base64, json, sys, webbrowser
from pathlib import Path
import numpy as np
import nairobi_traffic as nt
from morning import morning

road = sys.argv[1] if len(sys.argv) > 1 else "Uhuru Highway"
cars = int(sys.argv[2]) if len(sys.argv) > 2 else 20_000
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
smart = int(sys.argv[4]) if len(sys.argv) > 4 else 0   # % of drivers who avoid jams
gap = int(sys.argv[5]) if len(sys.argv) > 5 else 0     # minutes between matatus on each line, 0 = none
EVERY = 30   # seconds between frames

m = np.load("nairobi.npz")
if "x" not in m:
    sys.exit("The map file has no coordinates yet. Run: python get_map.py")
u, v, names = m["u"], m["v"], m["name"]
shut = np.char.find(names, road) >= 0
if not shut.any():
    sys.exit(f"No road called {road!r} on the map")

# 1. Same experiment as run.py, but filmed
nodes = int(m["nodes"])
day = morning(m, cars, seed, smart, gap)   # who travels where: see morning.py

print("Planning and filming...")
city = nt.City(nodes, u.tolist(), v.tolist(), m["length"].tolist(),
               m["speed"].tolist(), m["lanes"].astype(float).tolist())
normal = city.plan(day["start"], day["end"], day["via"])
detour = city.replan(normal, shut.tolist())
a, film_a = city.film(normal, day["depart"], 4 * 3600, EVERY, day["avoid"])
b, film_b = city.film(detour, day["depart"], 4 * 3600, EVERY, day["avoid"])
a, b = np.array(a), np.array(b)
ok = (a >= 0) & (b >= 0)
is_car = np.arange(len(a)) < cars

def average(times, group):
    return times[ok & group].mean() / 60 if (ok & group).any() else None

# Share of matatu stops that the closure cuts off
missed = 1 - sum(detour.stages_served()) / sum(normal.stages_served()) if gap > 0 else 0

# 2. Longitude/latitude -> flat metres -> whole numbers from 0 to 65535 (small to store)
x = (m["x"] - m["x"].min()) * 111_320 * np.cos(np.radians(m["y"].mean()))
y = (m["y"].max() - m["y"]) * 110_570
shrink = 65535 / max(x.max(), y.max())
x, y = x * shrink, y * shrink

def pack(values, kind):
    return base64.b64encode(np.asarray(values).astype(kind).tobytes()).decode()

def pack_film(film):
    r = np.concatenate([np.array(f[0], int) for f in film])
    along = np.concatenate([np.array(f[1], float) for f in film])
    pace = np.concatenate([np.array(f[2], float) for f in film])
    who = np.concatenate([np.array(f[3], int) for f in film])
    state = np.where(pace >= 0.6, 0, np.where(pace >= 0.3, 1, 2))   # flowing, slow, jammed
    state[who >= cars] = 3                                           # matatu
    return {
        "sizes": [len(f[0]) for f in film],
        "x": pack(x[u[r]] + (x[v[r]] - x[u[r]]) * along, "<u2"),
        "y": pack(y[u[r]] + (y[v[r]] - y[u[r]]) * along, "<u2"),
        "state": pack(state, "u1"),
    }

def tidy(name):   # "['A Road', 'B Road']" -> "A Road / B Road"
    if name == "nan":
        return ""
    return name[1:-1].replace("', '", " / ").strip("'\"") if name.startswith("[") else name

# 3. Hand everything to the web page
unique, which = np.unique(names, return_inverse=True)
data = {
    "road": road, "cars": cars, "matatus": len(a) - cars, "missed": missed, "every": EVERY, "smart": smart, "rerouted": detour.searched,
    "noRoute": int((b < 0).sum() - (a < 0).sum()),
    "metres": 1 / shrink, "width": float(x.max()), "height": float(y.max()),
    "x": pack(x, "<u2"), "y": pack(y, "<u2"), "u": pack(u, "<u4"), "v": pack(v, "<u4"),
    "big": pack(m["lanes"] >= 2, "u1"), "shut": np.flatnonzero(shut).tolist(),
    "names": [tidy(n) for n in unique], "which": pack(which, "<u4"),
    "days": [
        {"title": "Normal day", "average": average(a, is_car), "matatu": average(a, ~is_car),
         **pack_film(film_a)},
        {"title": f"{road} closed", "average": average(b, is_car), "matatu": average(b, ~is_car),
         **pack_film(film_b)},
    ],
}
page = Path("map_template.html").read_text(encoding="utf-8")
page = page.replace("__DATA__", json.dumps(data).replace("<", "\\u003c"))
out = Path("live_map.html").resolve()
out.write_text(page, encoding="utf-8")
print(f"Average car trip: {average(a, is_car):.1f} -> {average(b, is_car):.1f} min")
if gap > 0:
    print(f"Average matatu trip: {average(a, ~is_car):.1f} -> {average(b, ~is_car):.1f} min, {missed:.0%} of stops missed")
print(f"Saved {out} ({out.stat().st_size / 1e6:.0f} MB)")
webbrowser.open(out.as_uri())
