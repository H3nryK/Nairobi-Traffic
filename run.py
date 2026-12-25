import sys, time
import numpy as np
import nairobi_traffic as nt

road = sys.argv[1] if len(sys.argv) > 1 else "Uhuru Highway"
cars = int(sys.argv[2]) if len(sys.argv) > 2 else 20_000

m = np.load("nairobi.npz")
rng = np.random.default_rng(1)
nodes = int(m["nodes"])
start = rng.integers(0, nodes, cars).tolist()
end = rng.integers(0, nodes, cars).tolist()
depart = rng.integers(0, 3600, cars).tolist()   # all leave within 1 hour

def run(closed):
    t = time.perf_counter()
    out = nt.simulate(
        nodes, m["u"].tolist(), m["v"].tolist(), m["length"].tolist(),
        m["speed"].tolist(), m["lanes"].astype(float).tolist(),
        closed.tolist(), start, end, depart, 4 * 3600)
    print(f"  Rust took {time.perf_counter() - t:.1f}s")
    return np.array(out)

shut = np.char.find(m["name"], road) >= 0
if not shut.any():
    sys.exit(f"No road called {road!r} on the map")

print("Normal day"); a = run(np.zeros(len(shut), bool))
print(f"{road} closed ({shut.sum()} segments)"); b = run(shut)
ok = (a >= 0) & (b >= 0)
print(f"Average trip: {a[ok].mean()/60:.1f} -> {b[ok].mean()/60:.1f} min")
print(f"Did not arrive: {(a < 0).sum()} -> {(b < 0).sum()} cars")