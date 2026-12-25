//! Finding the way: the fastest route for each car, and matatu lines through their stages.

use crate::city::{City, FAR, NO_ROAD};
use pyo3::prelude::*;
use rayon::prelude::*;
use std::cell::RefCell;
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::sync::Arc;

pub struct Route {
    pub roads: Vec<usize>,
    pub millis: u64,
    /// Steps (positions in `roads`) that end at a stage where a matatu stops.
    pub stages: Vec<usize>,
}

/// One planned route per vehicle.
#[pyclass(frozen)]
pub struct Trips {
    pub start: Vec<usize>,
    pub end: Vec<usize>,
    /// Stages each vehicle must pass, in order. Empty for cars.
    pub via: Arc<Vec<Vec<usize>>>,
    pub closed: Vec<bool>,
    pub routes: Vec<Option<Arc<Route>>>,
    /// How many vehicles could not simply keep a known route.
    pub searched: usize,
}

/// What a search knows about a junction.
#[derive(Clone, Copy)]
struct Spot {
    /// The quickest way there so far, and the last road of it.
    dist: u64,
    prev: usize,
    /// How long it takes from there at least.
    rest: u64,
}

const UNKNOWN: Spot = Spot { dist: FAR, prev: NO_ROAD, rest: FAR };

/// Working memory for one search, reused so each car does not start from scratch.
#[derive(Default)]
pub struct Search {
    spots: Vec<Spot>,
    touched: Vec<usize>,
    heap: BinaryHeap<Reverse<(u64, u64, usize)>>,
}

thread_local! {
    static SEARCH: RefCell<Search> = RefCell::default();
}

/// Lends out the memory of this thread.
pub fn with_search<T>(work: impl FnOnce(&mut Search) -> T) -> T {
    SEARCH.with_borrow_mut(work)
}

impl Search {
    fn reset(&mut self, nodes: usize) {
        for &n in &self.touched { self.spots[n] = UNKNOWN; }
        self.touched.clear();
        self.heap.clear();
        if self.spots.len() < nodes { self.spots.resize(nodes, UNKNOWN); }
    }
}

impl City {
    /// Fastest route from `s` to `t`, looking towards `t` first (A*).
    /// Gives up as soon as it must cost more than `limit`.
    pub fn route(&self, search: &mut Search, closed: &[bool], cost: &[u64],
                 s: usize, t: usize, limit: u64) -> Option<Arc<Route>> {
        search.reset(self.out.len());
        let Search { spots, touched, heap } = search;
        spots[s].dist = 0;
        touched.push(s);
        heap.push(Reverse((self.at_least(s, t), 0, s)));
        while let Some(Reverse((_, d, n))) = heap.pop() {
            if n == t { break; }
            if d > spots[n].dist { continue; }
            for &e in &self.out[n] {
                if closed[e] { continue; }
                let (m, nd) = (self.v[e], d + cost[e]);
                let spot = &mut spots[m];
                if nd < spot.dist {
                    if spot.rest == FAR {
                        spot.rest = self.at_least(m, t);
                        touched.push(m);
                    }
                    let total = nd.saturating_add(spot.rest);
                    if total > limit { continue; }
                    spot.dist = nd;
                    spot.prev = e;
                    heap.push(Reverse((total, nd, m)));
                }
            }
        }
        if spots[t].dist == FAR { return None; }
        let mut roads = Vec::new();
        let mut n = t;
        while n != s {
            roads.push(spots[n].prev);
            n = self.u[spots[n].prev];
        }
        roads.reverse();
        Some(Arc::new(Route { roads, millis: spots[t].dist, stages: Vec::new() }))
    }

    /// Route from `s` to `t` through every stage in `via`. Stages cut off by a closed road are
    /// skipped; if that includes the first one, the matatu starts from the next that is open.
    fn journey(&self, search: &mut Search, closed: &[bool], s: usize, via: &[usize], t: usize)
               -> Option<Arc<Route>> {
        if via.is_empty() { return self.route(search, closed, &self.cost, s, t, FAR); }
        let any_closed = closed.contains(&true);
        let mut open = Vec::new();
        for &stage in [s].iter().chain(via) {
            if !any_closed || self.route(search, closed, &self.cost, stage, t, FAR).is_some() {
                open.push(stage);
            }
        }
        let mut here = *open.first()?;
        let mut all = Route { roads: Vec::new(), millis: 0, stages: Vec::new() };
        for &stage in &open[1..] {
            let Some(leg) = self.route(search, closed, &self.cost, here, stage, FAR) else { continue };
            if leg.roads.is_empty() { continue; }
            all.roads.extend(&leg.roads);
            all.millis += leg.millis;
            all.stages.push(all.roads.len() - 1);
            here = stage;
        }
        let leg = self.route(search, closed, &self.cost, here, t, FAR)?;
        all.roads.extend(&leg.roads);
        all.millis += leg.millis;
        Some(Arc::new(all))
    }

    /// Fastest route for every vehicle with all roads open.
    pub fn plan_all(&self, start: Vec<usize>, end: Vec<usize>, via: Vec<Vec<usize>>) -> Trips {
        let closed = vec![false; self.u.len()];
        let routes = (0..start.len()).into_par_iter()
            .map(|c| with_search(|search| self.journey(search, &closed, start[c], &via[c], end[c])))
            .collect();
        Trips { searched: start.len(), start, end, via: Arc::new(via), closed, routes }
    }

    /// Plan again with some roads closed. Vehicles that never used them keep their route.
    pub fn replan_all(&self, trips: &Trips, closed: Vec<bool>) -> Trips {
        // A known route is only still the fastest if no road has reopened.
        let reopened = trips.closed.iter().zip(&closed).any(|(&was, &is)| was && !is);
        let keeps = |c: usize| !reopened && trips.routes[c].as_ref()
            .is_none_or(|r| r.roads.iter().all(|&e| !closed[e]));
        let todo: Vec<usize> = (0..trips.routes.len()).filter(|&c| !keeps(c)).collect();
        let found: Vec<_> = todo.par_iter()
            .map(|&c| with_search(|search| self.journey(search, &closed, trips.start[c], &trips.via[c], trips.end[c])))
            .collect();
        let mut routes = trips.routes.clone();
        for (&c, r) in todo.iter().zip(found) { routes[c] = r; }
        Trips { start: trips.start.clone(), end: trips.end.clone(), via: trips.via.clone(),
                closed, routes, searched: todo.len() }
    }

    /// This city has the same roads as the one `trips` was planned in, plus new ones at the end of
    /// the list. Only vehicles that get there faster by a new road change their route.
    pub fn improve_all(&self, trips: &Trips) -> Trips {
        let mut closed = trips.closed.clone();
        closed.resize(self.u.len(), false);
        let faster: Vec<_> = (0..trips.routes.len()).into_par_iter()
            .map(|c| with_search(|search| {
                let (s, t, via) = (trips.start[c], trips.end[c], &trips.via[c]);
                let limit = trips.routes[c].as_ref().map_or(Some(FAR), |r| r.millis.checked_sub(1))?;
                if via.is_empty() { return self.route(search, &closed, &self.cost, s, t, limit); }
                self.journey(search, &closed, s, via, t).filter(|r| r.millis <= limit)
            }))
            .collect();
        let searched = faster.iter().flatten().count();
        let routes = faster.into_iter().zip(&trips.routes).map(|(new, old)| new.or(old.clone())).collect();
        Trips { start: trips.start.clone(), end: trips.end.clone(), via: trips.via.clone(),
                closed, routes, searched }
    }
}
