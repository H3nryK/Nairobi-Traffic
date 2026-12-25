import re
import numpy as np
import osmnx as ox

G = ox.graph_from_place("Nairobi, Kenya", network_type="drive")
G = ox.truncate.largest_component(G, strongly=True)
for *_, road in G.edges(data=True):   # OSMnx shuffles mixed values; sort them so every rebuild matches
    for key, value in road.items():
        if isinstance(value, list):
            road[key] = sorted(value, key=str)
G = ox.add_edge_speeds(G)
e = ox.graph_to_gdfs(G, nodes=False).reset_index()
ids = {n: i for i, n in enumerate(G.nodes)}

def lanes(x):
    m = re.search(r"\d+", str(x))
    return max(1, int(m.group())) if m else 1

has_lanes = "lanes" in e
np.savez(
    "nairobi.npz",
    nodes=len(ids),
    x=[G.nodes[n]["x"] for n in G.nodes],   # longitude
    y=[G.nodes[n]["y"] for n in G.nodes],   # latitude
    u=[ids[x] for x in e.u],
    v=[ids[x] for x in e.v],
    length=e["length"].to_numpy(float),
    speed=e.speed_kph.to_numpy(float) / 3.6,
    lanes=[lanes(x) for x in e.lanes] if has_lanes else [1] * len(e),
    name=np.array([str(x) for x in e.name]),
)
print(len(ids), "junctions,", len(e), "road segments")