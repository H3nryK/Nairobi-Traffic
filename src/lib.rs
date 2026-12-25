use pyo3::prelude::*;
use rayon::prelude::*;
use std::cmp::Reverse;
use std::collections::BinaryHeap;

fn route(adj: &[Vec<usize>], u: &[usize], v: &[usize], cost: &[u64],
         s: usize, t: usize) -> Option<Vec<usize>> {
    let mut dist = vec![u64::MAX; adj.len()];
    let mut prev = vec![usize::MAX; adj.len()];
    let mut heap = BinaryHeap::new();
    dist[s] = 0;
    heap.push(Reverse((0u64, s)));
    while let Some(Reverse((d, n))) = heap.pop() {
        if n == t { break; }
        if d > dist[n] { continue; }
        for &e in &adj[n] {
            let nd = d + cost[e];
            if nd < dist[v[e]] {
                dist[v[e]] = nd;
                prev[v[e]] = e;
                heap.push(Reverse((nd, v[e])));
            }
        }
    }
    if dist[t] == u64::MAX { return None; }
    let mut path = Vec::new();
    let mut n = t;
    while n != s {
        path.push(prev[n]);
        n = u[prev[n]];
    }
    path.reverse();
    Some(path)
}

/// Travel time per car in seconds; -1 means it never arrived.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn simulate(nodes: usize, u: Vec<usize>, v: Vec<usize>, length: Vec<f64>,
            speed: Vec<f64>, lanes: Vec<f64>, closed: Vec<bool>,
            start: Vec<usize>, end: Vec<usize>, depart: Vec<usize>,
            seconds: usize) -> Vec<f64> {
    let mut adj = vec![Vec::new(); nodes];
    for e in 0..u.len() {
        if !closed[e] { adj[u[e]].push(e); }
    }
    let cost: Vec<u64> = (0..u.len())
        .map(|e| (length[e] / speed[e] * 1000.0) as u64 + 1).collect();
    let room: Vec<f64> = (0..u.len())
        .map(|e| (length[e] * lanes[e] / 7.0).max(1.0)).collect();

    // Every CPU core plans routes here
    let routes: Vec<Option<Vec<usize>>> = (0..start.len()).into_par_iter()
        .map(|c| route(&adj, &u, &v, &cost, start[c], end[c])).collect();

    let mut leaving = vec![Vec::new(); seconds];
    for c in 0..start.len() {
        if depart[c] < seconds { leaving[depart[c]].push(c); }
    }
    let mut times = vec![-1.0; start.len()];
    let mut count = vec![0.0f64; u.len()];
    let mut active: Vec<(usize, usize, f64)> = Vec::new(); // car, step, metres

    for now in 0..seconds {
        for &c in &leaving[now] {
            match &routes[c] {
                Some(r) if r.is_empty() => times[c] = 0.0,
                Some(r) => { count[r[0]] += 1.0; active.push((c, 0, 0.0)); }
                None => {}
            }
        }
        let mut i = 0;
        while i < active.len() {
            let (c, mut step, mut pos) = active[i];
            let r = routes[c].as_ref().unwrap();
            let e = r[step];
            // Fuller road = slower, never below 10% speed
            pos += speed[e] * (1.0 - count[e] / room[e]).max(0.1);
            while step < r.len() && pos >= length[r[step]] {
                pos -= length[r[step]];
                count[r[step]] -= 1.0;
                step += 1;
                if step < r.len() { count[r[step]] += 1.0; }
            }
            if step == r.len() {
                times[c] = (now + 1 - depart[c]) as f64;
                active.swap_remove(i);
            } else {
                active[i] = (c, step, pos);
                i += 1;
            }
        }
    }
    times
}

#[pymodule]
fn nairobi_traffic(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(simulate, m)?)?;
    Ok(())
}