//! The engine behind the `nairobi_traffic` Python package: Python asks, Rust crunches.
//!
//! This file is the list of everything Python can call. The work happens in:
//! - `city`:    the road map
//! - `routing`: finding routes for cars and matatus
//! - `traffic`: moving every vehicle, second by second
//! - `riders`:  matatu passengers
//! - `junctions`: traffic lights and roundabouts

mod city;
mod junctions;
mod riders;
mod routing;
mod traffic;

use city::City;
use junctions::Junctions;
use pyo3::exceptions::{PyInterruptedError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use riders::Riders;
use routing::Trips;
use traffic::{Day, Orders, Stop};

fn wrong<T>(message: &'static str) -> PyResult<T> {
    Err(PyValueError::new_err(message))
}

#[pymethods]
impl City {
    #[new]
    fn new(py: Python<'_>, nodes: usize, u: Vec<usize>, v: Vec<usize>, length: Vec<f64>,
           speed: Vec<f64>, lanes: Vec<f64>) -> PyResult<Self> {
        py.detach(|| City::build(nodes, u, v, length, speed, lanes)).or_else(wrong)
    }

    /// Plan the fastest route for every vehicle with all roads open.
    /// `via` lists the stages each one must pass (empty for cars); leave it out if all are cars.
    #[pyo3(signature = (start, end, via=vec![]))]
    fn plan(&self, py: Python<'_>, start: Vec<usize>, end: Vec<usize>, mut via: Vec<Vec<usize>>)
            -> PyResult<Trips> {
        let nodes = self.out.len();
        if start.len() != end.len() || start.iter().chain(&end).any(|&n| n >= nodes) {
            return wrong("every vehicle needs a start and end on the map");
        }
        if via.is_empty() { via = vec![Vec::new(); start.len()]; }
        if via.len() != start.len() || via.iter().flatten().any(|&n| n >= nodes) {
            return wrong("via needs one list of junctions per vehicle");
        }
        Ok(py.detach(|| self.plan_all(start, end, via)))
    }

    /// Plan again with some roads closed. Vehicles that never used them keep their route.
    fn replan(&self, py: Python<'_>, trips: &Trips, closed: Vec<bool>) -> PyResult<Trips> {
        if closed.len() != self.u.len() || trips.closed.len() != self.u.len() {
            return wrong("closed needs one True/False per road");
        }
        Ok(py.detach(|| self.replan_all(trips, closed)))
    }

    /// The routes on this map, for trips planned on the same map before it got new roads. New roads
    /// must come last in the lists of this City. Only vehicles that a new road helps will change.
    fn improve(&self, py: Python<'_>, trips: &Trips) -> PyResult<Trips> {
        if trips.closed.len() > self.u.len() || trips.routes.iter().flatten().flat_map(|r| &r.roads).any(|&e| e >= self.u.len()) {
            return wrong("these trips belong to another map");
        }
        Ok(py.detach(|| self.improve_all(trips)))
    }

    /// The junctions where each vehicle picks people up, its first stage included. Empty for cars.
    fn stages_served(&self, trips: &Trips) -> Vec<Vec<usize>> {
        trips.routes.iter().zip(trips.via.iter()).map(|(route, via)| match route {
            Some(r) if !via.is_empty() && !r.roads.is_empty() => {
                let first = self.u[r.roads[0]];
                [first].into_iter().chain(r.stages.iter().map(|&s| self.v[r.roads[s]])).collect()
            }
            _ => Vec::new(),
        }).collect()
    }

    /// Simulate the day, second by second.
    ///
    /// - `smart`: which drivers reroute around jams (leave out for none)
    /// - `stage_time`: seconds a matatu stands at each stage
    /// - `riders`: people waiting for matatus
    /// - `film_every`: seconds between pictures of the traffic, 0 for none
    /// - `junctions`: the lights and roundabouts; without them everyone drives straight on
    /// - `stop`: set it to end the day early, with an InterruptedError
    #[pyo3(signature = (trips, depart, seconds, smart=vec![], stage_time=20, riders=None, film_every=0, junctions=None, stop=None))]
    #[allow(clippy::too_many_arguments)]
    fn drive(&self, py: Python<'_>, trips: &Trips, depart: Vec<usize>, seconds: usize,
             smart: Vec<bool>, stage_time: usize, riders: Option<PyRef<'_, Riders>>, film_every: usize,
             junctions: Option<PyRef<'_, Junctions>>, stop: Option<PyRef<'_, Stop>>) -> PyResult<Day> {
        if depart.len() != trips.routes.len() || trips.closed.len() != self.u.len() {
            return wrong("every vehicle needs a departure time");
        }
        if !smart.is_empty() && smart.len() != depart.len() {
            return wrong("smart needs one True/False per vehicle");
        }
        let riders = riders.as_deref();
        if riders.is_some_and(|r| r.platform.len() != self.out.len()) {
            return wrong("platform needs one entry per junction");
        }
        if riders.is_some() && stage_time == 0 {
            return wrong("matatus must stop (stage_time above 0) for people to get on");
        }
        let junctions = junctions.as_deref();
        if junctions.is_some_and(|j| j.light.len() != self.u.len()) {
            return wrong("junctions needs one entry per road");
        }
        let stop = stop.as_deref();
        let orders = Orders { trips, depart: &depart, seconds, smart: &smart, stage_time, riders, film_every, junctions, stop };
        let day = py.detach(|| self.simulate(&orders));
        if stop.is_some_and(Stop::is_set) { return Err(PyInterruptedError::new_err("stopped")); }
        Ok(day)
    }
}

#[pymethods]
impl Trips {
    /// How many vehicles could not simply keep a known route.
    #[getter]
    fn searched(&self) -> usize {
        self.searched
    }

    /// Seconds each trip would take on empty roads, without stops; -1 means there is no route.
    fn empty_road_times(&self) -> Vec<f64> {
        self.routes.iter()
            .map(|r| r.as_ref().map_or(-1.0, |r| r.millis as f64 / 1000.0))
            .collect()
    }
}

#[pymethods]
impl Riders {
    /// `stage` and `arrive` have one entry per person; `platform` has one per junction and
    /// gives the junction that stands for its stage, so nearby stops can share a queue.
    #[new]
    fn new(stage: Vec<usize>, arrive: Vec<usize>, platform: Vec<usize>, seats: usize) -> PyResult<Self> {
        if stage.len() != arrive.len() || stage.iter().any(|&n| n >= platform.len()) {
            return wrong("every person needs a stage on the map and an arrival time");
        }
        Ok(Riders { stage, arrive, platform, seats })
    }
}

#[pymethods]
impl Junctions {
    /// One entry per road, about its end:
    ///
    /// - `light`: (which light, which of its turns), or None without a light
    /// - `first`: the roads on a roundabout whose cars go first
    ///
    /// And one entry per light:
    ///
    /// - `turns`: how many seconds each of its turns lasts
    /// - `adjusts`: does it end a turn early when nobody comes through any more?
    #[new]
    fn new(light: Vec<Option<(usize, usize)>>, turns: Vec<Vec<usize>>, adjusts: Vec<bool>, first: Vec<Vec<usize>>)
           -> PyResult<Self> {
        let roads = light.len();
        if first.len() != roads || first.iter().flatten().any(|&e| e >= roads) {
            return wrong("every road needs a light or None, and the roads that go first");
        }
        if adjusts.len() != turns.len() || turns.iter().any(|t| t.is_empty() || t.contains(&0)) {
            return wrong("every light needs turns of at least a second, and whether it adjusts");
        }
        if light.iter().flatten().any(|&(l, turn)| l >= turns.len() || turn >= turns[l].len()) {
            return wrong("a road waits for a light or a turn that does not exist");
        }
        Ok(Junctions { light, turns, adjusts, first })
    }
}

#[pymethods]
impl Day {
    /// How many vehicles drove on at least one of the chosen roads (one True/False per road).
    fn vehicles_on(&self, chosen: Vec<bool>) -> usize {
        let mut seen = vec![false; self.trip_times.len()];
        for &(vehicle, road) in &self.visits {
            if chosen.get(road as usize) == Some(&true) { seen[vehicle as usize] = true; }
        }
        seen.into_iter().filter(|&s| s).count()
    }

    /// The film as raw numbers: sizes, road, along, pace, vehicle (see `nairobi_traffic.film`).
    #[allow(clippy::type_complexity)]
    fn film_bytes<'py>(&self, py: Python<'py>) -> [Bound<'py, PyBytes>; 5] {
        let whole = |x: &[u32]| PyBytes::new(py, &x.iter().flat_map(|n| n.to_le_bytes()).collect::<Vec<u8>>());
        let part = |x: &[f32]| PyBytes::new(py, &x.iter().flat_map(|n| n.to_le_bytes()).collect::<Vec<u8>>());
        let f = &self.film;
        [whole(&f.sizes), whole(&f.road), part(&f.along), part(&f.pace), whole(&f.vehicle)]
    }
}

#[pymodule]
fn _engine(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<City>()?;
    m.add_class::<Trips>()?;
    m.add_class::<Riders>()?;
    m.add_class::<Junctions>()?;
    m.add_class::<Day>()?;
    m.add_class::<Stop>()?;
    Ok(())
}
