"""Film a normal day and a day with a road closed, then open both as a live map.

    python live_map.py "Uhuru Highway" 20000 1 50

The numbers are: cars, seed, and % of drivers who avoid jams.
"""
import base64, json, sys, webbrowser
from pathlib import Path
import numpy as np
import nairobi_traffic as nt

road = sys.argv[1] if len(sys.argv) > 1 else "Uhuru Highway"
cars = int(sys.argv[2]) if len(sys.argv) > 2 else 20_000
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
smart = int(sys.argv[4]) if len(sys.argv) > 4 else 0   # % of drivers who avoid jams
EVERY = 30   # seconds between frames

m = np.load("nairobi.npz")
if "x" not in m:
    sys.exit("The map file has no coordinates yet. Run: python get_map.py")
u, v, names = m["u"], m["v"], m["name"]
shut = np.char.find(names, road) >= 0
if not shut.any():
    sys.exit(f"No road called {road!r} on the map")

# 1. Same experiment as run.py, but filmed
rng = np.random.default_rng(seed)
nodes = int(m["nodes"])
def near(lon, lat, radius):                        # junctions within `radius` km of a place
    km = np.hypot((m["x"] - lon) * 111.3, (m["y"] - lat) * 110.6)
    return np.flatnonzero(km < radius)

town = near(36.822, -1.286, 2)

# Cars owned in each estate: households x share that own a car (2019 census, KNBS volumes II and IV)
estates = [
    (near(36.890, -1.284, 1.5), 43_458 * 0.115),                    # Umoja
    (near(36.911, -1.273, 1.5), 40_194 * 0.115 + 23_662 * 0.106),   # Kayole + Kayole North
    (near(36.918, -1.228, 1.5), 66_607 * 0.119),                    # Kasarani + Mwiki
    (near(36.775, -1.306, 1.5), 39_593 * 0.094),                    # Kibera
]
weight = np.zeros(nodes)                           # how likely a commuter starts at each junction
for place, owned in estates:
    weight[place] += owned / len(place)
start = rng.integers(0, nodes, cars)
end = rng.integers(0, nodes, cars)
commuter = rng.random(cars) < 0.6                  # 60% drive from an estate to town
start[commuter] = rng.choice(nodes, commuter.sum(), p=weight / weight.sum())
end[commuter] = rng.choice(town, commuter.sum())
start, end = start.tolist(), end.tolist()
depart = rng.integers(0, 3600, cars).tolist()
avoid = (rng.random(cars) * 100 < smart).tolist()   # which drivers are smart

print("Planning and filming...")
city = nt.City(nodes, u.tolist(), v.tolist(), m["length"].tolist(),
               m["speed"].tolist(), m["lanes"].astype(float).tolist())
normal = city.plan(start, end)
detour = city.replan(normal, shut.tolist())
a, film_a = city.film(normal, depart, 4 * 3600, EVERY, avoid)
b, film_b = city.film(detour, depart, 4 * 3600, EVERY, avoid)
a, b = np.array(a), np.array(b)
ok = (a >= 0) & (b >= 0)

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
    state = np.where(pace >= 0.6, 0, np.where(pace >= 0.3, 1, 2))   # flowing, slow, jammed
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
    "road": road, "cars": cars, "every": EVERY, "smart": smart, "rerouted": detour.searched,
    "noRoute": int((b < 0).sum() - (a < 0).sum()),
    "metres": 1 / shrink, "width": float(x.max()), "height": float(y.max()),
    "x": pack(x, "<u2"), "y": pack(y, "<u2"), "u": pack(u, "<u4"), "v": pack(v, "<u4"),
    "big": pack(m["lanes"] >= 2, "u1"), "shut": np.flatnonzero(shut).tolist(),
    "names": [tidy(n) for n in unique], "which": pack(which, "<u4"),
    "days": [
        {"title": "Normal day", "average": a[ok].mean() / 60, **pack_film(film_a)},
        {"title": f"{road} closed", "average": b[ok].mean() / 60, **pack_film(film_b)},
    ],
}
page = Path("map_template.html").read_text(encoding="utf-8")
page = page.replace("__DATA__", json.dumps(data).replace("<", "\\u003c"))
out = Path("live_map.html").resolve()
out.write_text(page, encoding="utf-8")
print(f"Average trip: {a[ok].mean()/60:.1f} -> {b[ok].mean()/60:.1f} min")
print(f"Saved {out} ({out.stat().st_size / 1e6:.0f} MB)")
webbrowser.open(out.as_uri())
