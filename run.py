import sys, time
import numpy as np
import nairobi_traffic as nt

road = sys.argv[1] if len(sys.argv) > 1 else "Uhuru Highway"
cars = int(sys.argv[2]) if len(sys.argv) > 2 else 20_000
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
smart = int(sys.argv[4]) if len(sys.argv) > 4 else 0   # % of drivers who avoid jams

m = np.load("nairobi.npz")
shut = np.char.find(m["name"], road) >= 0
if not shut.any():
    sys.exit(f"No road called {road!r} on the map")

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
print(f"{weight.sum():,.0f} cars owned in the four estates")

start = rng.integers(0, nodes, cars)
end = rng.integers(0, nodes, cars)
commuter = rng.random(cars) < 0.6                  # 60% drive from an estate to town
start[commuter] = rng.choice(nodes, commuter.sum(), p=weight / weight.sum())
end[commuter] = rng.choice(town, commuter.sum())
start, end = start.tolist(), end.tolist()
depart = rng.integers(0, 3600, cars).tolist()   # all leave within 1 hour
avoid = (rng.random(cars) * 100 < smart).tolist()   # which drivers are smart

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
normal = timed("Plan routes", city.plan, start, end)
a = np.array(timed("Drive", city.drive, normal, depart, 4 * 3600, avoid))

print(f"{road} closed ({shut.sum()} segments)")
detour = timed("Plan detours", city.replan, normal, shut.tolist())
b = np.array(timed("Drive", city.drive, detour, depart, 4 * 3600, avoid))

ok = (a >= 0) & (b >= 0)
empty = np.array(normal.empty_road_times())
print(f"Cars that needed a new route: {detour.searched} of {cars}")
print(f"Average trip: {a[ok].mean()/60:.1f} -> {b[ok].mean()/60:.1f} min"
      f" (empty roads: {empty[ok].mean()/60:.1f})")
print(f"Did not arrive: {(a < 0).sum()} -> {(b < 0).sum()} cars")
