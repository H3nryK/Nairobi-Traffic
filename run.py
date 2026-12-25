import sys, time
import numpy as np
import nairobi_traffic as nt
from morning import morning

road = sys.argv[1] if len(sys.argv) > 1 else "Uhuru Highway"
cars = int(sys.argv[2]) if len(sys.argv) > 2 else 20_000
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
smart = int(sys.argv[4]) if len(sys.argv) > 4 else 0   # % of drivers who avoid jams
gap = int(sys.argv[5]) if len(sys.argv) > 5 else 0     # minutes between matatus on each line, 0 = none

m = np.load("nairobi.npz")
shut = np.char.find(m["name"], road) >= 0
if not shut.any():
    sys.exit(f"No road called {road!r} on the map")

nodes = int(m["nodes"])
day = morning(m, cars, seed, smart, gap)   # who travels where: see morning.py

def timed(label, job, *args):
    t = time.perf_counter()
    out = job(*args)
    print(f"  {label}: {time.perf_counter() - t:.1f}s")
    return out

# Rust keeps the map in memory; Python decides what to ask it
city = timed("Load the city", nt.City, nodes, m["u"].tolist(), m["v"].tolist(),
             m["length"].tolist(), m["speed"].tolist(), m["lanes"].astype(float).tolist())

print(f"Drivers who avoid jams: {smart}%")
print("Normal day")
normal = timed("Plan routes", city.plan, day["start"], day["end"], day["via"])
a = np.array(timed("Drive", city.drive, normal, day["depart"], 4 * 3600, day["avoid"]))

print(f"{road} closed ({shut.sum()} segments)")
detour = timed("Plan detours", city.replan, normal, shut.tolist())
b = np.array(timed("Drive", city.drive, detour, day["depart"], 4 * 3600, day["avoid"]))

everyone = len(a)
empty = np.array(normal.empty_road_times())
print(f"Vehicles that needed a new route: {detour.searched} of {everyone}")
for name, group in (("car", slice(0, cars)), ("matatu", slice(cars, everyone))):
    x, y, z = a[group], b[group], empty[group]
    if len(x) == 0:
        continue
    ok = (x >= 0) & (y >= 0)
    print(f"Average {name} trip: {x[ok].mean()/60:.1f} -> {y[ok].mean()/60:.1f} min"
          f" (empty roads{', no stops' if name == 'matatu' else ''}: {z[ok].mean()/60:.1f})")
    print(f"  Did not arrive: {(x < 0).sum()} -> {(y < 0).sum()} of {len(x)}")
if gap > 0:
    before, after = sum(normal.stages_served()), sum(detour.stages_served())
    print(f"Matatu stops missed because of the closure: {before - after} of {before} ({1 - after/before:.0%})")
