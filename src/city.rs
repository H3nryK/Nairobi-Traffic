//! The road map, and quick lower bounds on drive times.

use pyo3::prelude::*;
use std::cmp::Reverse;
use std::collections::BinaryHeap;

pub const FAR: u64 = u64::MAX;
pub const NO_ROAD: usize = usize::MAX;
const LANDMARKS: usize = 8;

/// Drive times in milliseconds between one junction and every landmark.
#[derive(Clone, Copy)]
struct Signpost {
    to: [u64; LANDMARKS],
    from: [u64; LANDMARKS],
}

/// The road map. Python builds it once, then asks it questions.
/// Road `e` runs one way, from junction `u[e]` to junction `v[e]`.
#[pyclass(frozen)]
pub struct City {
    pub u: Vec<usize>,
    pub v: Vec<usize>,
    pub length: Vec<f64>,
    pub speed: Vec<f64>,
    pub lanes: Vec<f64>,
    /// How many cars fit on each road.
    pub room: Vec<f64>,
    /// Milliseconds to drive each road when it is empty.
    pub cost: Vec<u64>,
    /// The roads that leave each junction.
    pub out: Vec<Vec<usize>>,
    signposts: Vec<Signpost>,
}

impl City {
    /// Returns a message if the map does not make sense.
    pub fn build(nodes: usize, u: Vec<usize>, v: Vec<usize>, length: Vec<f64>, speed: Vec<f64>,
                 lanes: Vec<f64>) -> Result<Self, &'static str> {
        let roads = u.len();
        if [v.len(), length.len(), speed.len(), lanes.len()].iter().any(|&n| n != roads) {
            return Err("every road needs u, v, length, speed and lanes");
        }
        if nodes == 0 || u.iter().chain(&v).any(|&n| n >= nodes) {
            return Err("a road points to a junction that does not exist");
        }
        if speed.iter().chain(&lanes).any(|&s| s.is_nan() || s <= 0.0) {
            return Err("every road needs a speed and lanes above zero");
        }
        let mut out = vec![Vec::new(); nodes];
        let mut into = vec![Vec::new(); nodes];
        for e in 0..roads {
            out[u[e]].push(e);
            into[v[e]].push(e);
        }
        let cost: Vec<u64> = (0..roads)
            .map(|e| (length[e] / speed[e] * 1000.0) as u64 + 1).collect();
        let room = (0..roads).map(|e| (length[e] * lanes[e] / 7.0).max(1.0)).collect();

        // Landmarks spread around the edge of the city: each one is the
        // junction furthest from those already picked.
        let mut signposts = vec![Signpost { to: [FAR; LANDMARKS], from: [FAR; LANDMARKS] }; nodes];
        let mut nearest = times_from(0, &out, &v, &cost);
        for k in 0..LANDMARKS {
            let spot = (0..nodes).filter(|&n| nearest[n] != FAR)
                .max_by_key(|&n| nearest[n]).unwrap_or(0);
            let (from, to) = rayon::join(
                || times_from(spot, &out, &v, &cost),
                || times_from(spot, &into, &u, &cost),
            );
            for n in 0..nodes {
                signposts[n].from[k] = from[n];
                signposts[n].to[k] = to[n];
                nearest[n] = if k == 0 { from[n] } else { nearest[n].min(from[n]) };
            }
        }
        Ok(City { u, v, length, speed, lanes, room, cost, out, signposts })
    }

    /// A drive time from `n` to `t` that is never too high. It only uses known
    /// landmark times; closed roads and traffic can only make real trips longer.
    pub fn at_least(&self, n: usize, t: usize) -> u64 {
        let (a, b) = (&self.signposts[n], &self.signposts[t]);
        let mut best = 0;
        for k in 0..LANDMARKS {
            best = best
                .max(a.to[k].saturating_sub(b.to[k]))
                .max(b.from[k].saturating_sub(a.from[k]));
        }
        best
    }
}

/// Plain search outwards from one junction to all others.
fn times_from(source: usize, next: &[Vec<usize>], far_end: &[usize], cost: &[u64]) -> Vec<u64> {
    let mut dist = vec![FAR; next.len()];
    let mut heap = BinaryHeap::new();
    dist[source] = 0;
    heap.push(Reverse((0u64, source)));
    while let Some(Reverse((d, n))) = heap.pop() {
        if d > dist[n] { continue; }
        for &e in &next[n] {
            let nd = d + cost[e];
            if nd < dist[far_end[e]] {
                dist[far_end[e]] = nd;
                heap.push(Reverse((nd, far_end[e])));
            }
        }
    }
    dist
}
