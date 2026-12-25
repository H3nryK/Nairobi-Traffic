"""Download Nairobi's roads from OpenStreetMap and save them as data/nairobi.npz."""
import re

import numpy as np
import osmnx as ox

from ..places import DATA

ROUNDABOUT_SPEED = 30 / 3.6   # nobody drives round at the speed of the road before it


def lanes(x, oneway):
    """Lanes in one direction. OpenStreetMap counts both directions of a two-way street together."""
    m = re.search(r"\d+", str(x))
    total = int(m.group()) if m else 1
    return max(1, total if oneway else total // 2)


def is_roundabout(x):
    """OSMnx gives 'roundabout', nan, or a list if it joined several pieces into one road."""
    return x == "roundabout" or isinstance(x, list) and "roundabout" in x


def main():
    DATA.mkdir(exist_ok=True)
    ox.settings.cache_folder = DATA / "cache"
    G = ox.graph_from_place("Nairobi, Kenya", network_type="drive")
    G = ox.truncate.largest_component(G, strongly=True)
    for *_, road in G.edges(data=True):   # OSMnx shuffles mixed values; sort them so every rebuild matches
        for key, value in road.items():
            if isinstance(value, list):
                road[key] = sorted(value, key=str)
    G = ox.add_edge_speeds(G)
    e = ox.graph_to_gdfs(G, nodes=False).reset_index()
    ids = {n: i for i, n in enumerate(G.nodes)}

    has_lanes = "lanes" in e
    roundabout = np.array([is_roundabout(x) for x in e.junction]) if "junction" in e else np.zeros(len(e), bool)
    speed = e.speed_kph.to_numpy(float) / 3.6
    shapes = [np.array(line.coords) for line in e.geometry]   # the points a road bends through
    np.savez(
        DATA / "nairobi.npz",
        nodes=len(ids),
        x=[G.nodes[n]["x"] for n in G.nodes],   # longitude
        y=[G.nodes[n]["y"] for n in G.nodes],   # latitude
        u=[ids[x] for x in e.u],
        v=[ids[x] for x in e.v],
        length=e["length"].to_numpy(float),     # e.length would be in degrees!
        speed=np.where(roundabout, np.minimum(speed, ROUNDABOUT_SPEED), speed),
        lanes=[lanes(x, one) for x, one in zip(e.lanes, e.oneway)] if has_lanes else [1] * len(e),
        name=np.array([str(x) for x in e.name]),
        roundabout=roundabout,                  # is it a piece of one?
        shape=np.concatenate(shapes),           # all points of all roads in one long list...
        shape_at=np.cumsum([0] + [len(s) for s in shapes]),   # ...road i has shape_at[i] to shape_at[i + 1]
    )
    print(len(ids), "junctions,", len(e), "road segments,", roundabout.sum(), "of them on roundabouts")
