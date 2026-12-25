use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use rayon::prelude::*;
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::sync::Arc;

const FAR: u64 = u64::MAX;
const NO_ROAD: usize = usize::MAX;
const LANDMARKS: usize = 8;

/// A car on the move: which car, how many roads it has finished, metres along this one.
type Car = (usize, usize, f64);

/// One moment of film, one entry per moving car:
/// its road, how far along it (0 to 1), and its share of full speed.
type Frame = (Vec<usize>, Vec<f64>, Vec<f64>);

/// Drive times in milliseconds between one junction and every landmark.
#[derive(Clone, Copy)]
struct Signpost {
    to: [u64; LANDMARKS],
    from: [u64; LANDMARKS],
}

/// Working memory for one search, reused so each car does not start from scratch.
struct Search {
    dist: Vec<u64>,
    prev: Vec<usize>,
    touched: Vec<usize>,
    heap: BinaryHeap<Reverse<(u64, u64, usize)>>,
}

impl Search {
    fn new(nodes: usize) -> Self {
        Search {
            dist: vec![FAR; nodes],
            prev: vec![NO_ROAD; nodes],
            touched: Vec::new(),
            heap: BinaryHeap::new(),
        }
    }

    fn reset(&mut self) {
        for &n in &self.touched {
            self.dist[n] = FAR;
            self.prev[n] = NO_ROAD;
        }
        self.touched.clear();
        self.heap.clear();
    }
}

struct Route {
    roads: Vec<usize>,
    millis: u64,
}

/// The road map. Python builds it once, then asks it questions.
#[pyclass(frozen)]
struct City {
    u: Vec<usize>,
    v: Vec<usize>,
    length: Vec<f64>,
    speed: Vec<f64>,
    room: Vec<f64>,
    cost: Vec<u64>,
    out: Vec<Vec<usize>>,
    signposts: Vec<Signpost>,
}

/// One planned route per car.
#[pyclass(frozen)]
struct Trips {
    start: Vec<usize>,
    end: Vec<usize>,
    closed: Vec<bool>,
    routes: Vec<Option<Arc<Route>>>,
    /// How many cars had to be searched for, rather than reusing a known route.
    #[pyo3(get)]
    searched: usize,
}

#[pymethods]
impl Trips {
    /// Seconds each trip would take on empty roads; -1 means there is no route.
    fn empty_road_times(&self) -> Vec<f64> {
        self.routes.iter()
            .map(|r| r.as_ref().map_or(-1.0, |r| r.millis as f64 / 1000.0))
            .collect()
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

impl City {
    /// A drive time from `n` to `t` that is never too high. It only uses known
    /// landmark times, and closing roads can only make real trips longer.
    fn at_least(&self, n: usize, t: usize) -> u64 {
        let (a, b) = (&self.signposts[n], &self.signposts[t]);
        let mut best = 0;
        for k in 0..LANDMARKS {
            best = best
                .max(a.to[k].saturating_sub(b.to[k]))
                .max(b.from[k].saturating_sub(a.from[k]));
        }
        best
    }

    /// Fastest route from `s` to `t`, looking towards `t` first (A*).
    fn route(&self, search: &mut Search, closed: &[bool], s: usize, t: usize) -> Option<Arc<Route>> {
        search.reset();
        search.dist[s] = 0;
        search.touched.push(s);
        search.heap.push(Reverse((self.at_least(s, t), 0, s)));
        while let Some(Reverse((_, d, n))) = search.heap.pop() {
            if n == t { break; }
            if d > search.dist[n] { continue; }
            for &e in &self.out[n] {
                if closed[e] { continue; }
                let (m, nd) = (self.v[e], d + self.cost[e]);
                if nd < search.dist[m] {
                    if search.dist[m] == FAR { search.touched.push(m); }
                    search.dist[m] = nd;
                    search.prev[m] = e;
                    search.heap.push(Reverse((nd.saturating_add(self.at_least(m, t)), nd, m)));
                }
            }
        }
        if search.dist[t] == FAR { return None; }
        let mut roads = Vec::new();
        let mut n = t;
        while n != s {
            roads.push(search.prev[n]);
            n = self.u[search.prev[n]];
        }
        roads.reverse();
        Some(Arc::new(Route { roads, millis: search.dist[t] }))
    }

    /// Share of full speed on a road. Fuller road = slower, never below 10%.
    /// A car only counts the others, so one car alone drives at full speed.
    fn pace(&self, e: usize, count: &[f64]) -> f64 {
        (1.0 - (count[e] - 1.0) / self.room[e]).max(0.1)
    }

    fn check(&self, trips: &Trips, depart: &[usize]) -> PyResult<()> {
        if depart.len() != trips.routes.len() || trips.closed.len() != self.u.len() {
            return Err(PyValueError::new_err("every car needs a departure time"));
        }
        Ok(())
    }

    /// The driving rules. `look` gets to see all the cars after every second.
    fn simulate(&self, trips: &Trips, depart: &[usize], seconds: usize,
                mut look: impl FnMut(usize, &[Car], &[f64])) -> Vec<f64> {
        let mut leaving = vec![Vec::new(); seconds];
        for (c, &d) in depart.iter().enumerate() {
            if d < seconds { leaving[d].push(c); }
        }
        let last = depart.iter().copied().max().unwrap_or(0);
        let mut times = vec![-1.0; depart.len()];
        let mut count = vec![0.0f64; self.u.len()];
        let mut active: Vec<Car> = Vec::new();

        for now in 0..seconds {
            for &c in &leaving[now] {
                match &trips.routes[c] {
                    Some(r) if r.roads.is_empty() => times[c] = 0.0,
                    Some(r) => { count[r.roads[0]] += 1.0; active.push((c, 0, 0.0)); }
                    None => {}
                }
            }
            let mut i = 0;
            while i < active.len() {
                let (c, mut step, mut pos) = active[i];
                let r = &trips.routes[c].as_ref().unwrap().roads;
                let e = r[step];
                pos += self.speed[e] * self.pace(e, &count);
                while step < r.len() && pos >= self.length[r[step]] {
                    pos -= self.length[r[step]];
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
            look(now, &active, &count);
            if active.is_empty() && now >= last { break; } // everyone is home
        }
        times
    }
}

#[pymethods]
impl City {
    #[new]
    fn new(py: Python<'_>, nodes: usize, u: Vec<usize>, v: Vec<usize>, length: Vec<f64>,
           speed: Vec<f64>, lanes: Vec<f64>) -> PyResult<Self> {
        let roads = u.len();
        if [v.len(), length.len(), speed.len(), lanes.len()].iter().any(|&n| n != roads) {
            return Err(PyValueError::new_err("every road needs u, v, length, speed and lanes"));
        }
        if nodes == 0 || u.iter().chain(&v).any(|&n| n >= nodes) {
            return Err(PyValueError::new_err("a road points to a junction that does not exist"));
        }
        if speed.iter().any(|&s| s.is_nan() || s <= 0.0) {
            return Err(PyValueError::new_err("every road needs a speed above zero"));
        }
        py.detach(|| {
            let mut out = vec![Vec::new(); nodes];
            let mut into = vec![Vec::new(); nodes];
            for e in 0..roads {
                out[u[e]].push(e);
                into[v[e]].push(e);
            }
            let cost: Vec<u64> = (0..roads)
                .map(|e| (length[e] / speed[e] * 1000.0) as u64 + 1).collect();
            let room = (0..roads)
                .map(|e| (length[e] * lanes[e] / 7.0).max(1.0)).collect();

            // Landmarks spread around the edge of the city: each one is the
            // junction furthest from those already picked.
            let mut signposts =
                vec![Signpost { to: [FAR; LANDMARKS], from: [FAR; LANDMARKS] }; nodes];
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
            Ok(City { u, v, length, speed, room, cost, out, signposts })
        })
    }

    /// Plan the fastest route for every car with all roads open.
    fn plan(&self, py: Python<'_>, start: Vec<usize>, end: Vec<usize>) -> PyResult<Trips> {
        let nodes = self.out.len();
        if start.len() != end.len() || start.iter().chain(&end).any(|&n| n >= nodes) {
            return Err(PyValueError::new_err("every car needs a start and end on the map"));
        }
        let closed = vec![false; self.u.len()];
        let routes = py.detach(|| (0..start.len()).into_par_iter()
            .map_init(|| Search::new(nodes), |s, c| self.route(s, &closed, start[c], end[c]))
            .collect());
        Ok(Trips { searched: start.len(), start, end, closed, routes })
    }

    /// Plan again with some roads closed. Cars that never used them keep their route.
    fn replan(&self, py: Python<'_>, trips: &Trips, closed: Vec<bool>) -> PyResult<Trips> {
        if closed.len() != self.u.len() || trips.closed.len() != self.u.len() {
            return Err(PyValueError::new_err("closed needs one True/False per road"));
        }
        // A known route is only still the fastest if no road has reopened.
        let reopened = trips.closed.iter().zip(&closed).any(|(&was, &is)| was && !is);
        let keeps = |c: usize| !reopened && trips.routes[c].as_ref()
            .is_none_or(|r| r.roads.iter().all(|&e| !closed[e]));
        let (routes, searched) = py.detach(|| {
            let todo: Vec<usize> = (0..trips.routes.len()).filter(|&c| !keeps(c)).collect();
            let found: Vec<_> = todo.par_iter()
                .map_init(|| Search::new(self.out.len()),
                          |s, &c| self.route(s, &closed, trips.start[c], trips.end[c]))
                .collect();
            let mut routes = trips.routes.clone();
            for (&c, r) in todo.iter().zip(found) { routes[c] = r; }
            (routes, todo.len())
        });
        Ok(Trips { start: trips.start.clone(), end: trips.end.clone(), closed, routes, searched })
    }

    /// Drive every car, second by second. Gives seconds per trip; -1 means it never arrived.
    fn drive(&self, py: Python<'_>, trips: &Trips, depart: Vec<usize>, seconds: usize)
             -> PyResult<Vec<f64>> {
        self.check(trips, &depart)?;
        Ok(py.detach(|| self.simulate(trips, &depart, seconds, |_, _, _| {})))
    }

    /// Same as `drive`, but also records where the cars are every `every` seconds.
    fn film(&self, py: Python<'_>, trips: &Trips, depart: Vec<usize>, seconds: usize,
            every: usize) -> PyResult<(Vec<f64>, Vec<Frame>)> {
        self.check(trips, &depart)?;
        if every == 0 {
            return Err(PyValueError::new_err("every must be at least 1 second"));
        }
        Ok(py.detach(|| {
            let mut frames = Vec::new();
            let times = self.simulate(trips, &depart, seconds, |now, active, count| {
                if now % every != 0 { return; }
                let mut frame: Frame = Default::default();
                for &(c, step, pos) in active {
                    let e = trips.routes[c].as_ref().unwrap().roads[step];
                    frame.0.push(e);
                    frame.1.push(pos / self.length[e]);
                    frame.2.push(self.pace(e, count));
                }
                frames.push(frame);
            });
            (times, frames)
        }))
    }
}

#[pymodule]
fn nairobi_traffic(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<City>()?;
    m.add_class::<Trips>()?;
    Ok(())
}
