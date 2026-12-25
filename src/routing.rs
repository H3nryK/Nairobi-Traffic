//! Finding the way: the fastest route for each car, and matatu lines through their stages.

use crate::city::{City, FAR, NO_ROAD};
use pyo3::prelude::*;
use rayon::prelude::*;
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

/// Working memory for one search, reused so each car does not start from scratch.
pub struct Search {
    dist: Vec<u64>,
    prev: Vec<usize>,
    touched: Vec<usize>,
    heap: BinaryHeap<Reverse<(u64, u64, usize)>>,
}

impl Search {
    pub fn new(nodes: usize) -> Self {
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

impl City {
    /// Fastest route from `s` to `t`, looking towards `t` first (A*).
    /// Gives up as soon as it must cost more than `limit`.
    pub fn route(&self, search: &mut Search, closed: &[bool], cost: &[u64],
                 s: usize, t: usize, limit: u64) -> Option<Arc<Route>> {
        search.reset();
        search.dist[s] = 0;
        search.touched.push(s);
        search.heap.push(Reverse((self.at_least(s, t), 0, s)));
        while let Some(Reverse((_, d, n))) = search.heap.pop() {
            if n == t { break; }
            if d > search.dist[n] { continue; }
            for &e in &self.out[n] {
                if closed[e] { continue; }
                let (m, nd) = (self.v[e], d + cost[e]);
                if nd < search.dist[m] {
                    let total = nd.saturating_add(self.at_least(m, t));
                    if total > limit { continue; }
                    if search.dist[m] == FAR { search.touched.push(m); }
                    search.dist[m] = nd;
                    search.prev[m] = e;
                    search.heap.push(Reverse((total, nd, m)));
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
        Some(Arc::new(Route { roads, millis: search.dist[t], stages: Vec::new() }))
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
            .map_init(|| Search::new(self.out.len()),
                      |search, c| self.journey(search, &closed, start[c], &via[c], end[c]))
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
            .map_init(|| Search::new(self.out.len()),
                      |search, &c| self.journey(search, &closed, trips.start[c], &trips.via[c], trips.end[c]))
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
            .map_init(|| Search::new(self.out.len()), |search, c| {
                let (s, t, via) = (trips.start[c], trips.end[c], &trips.via[c]);
                let limit = trips.routes[c].as_ref().map_or(Some(FAR), |r| r.millis.checked_sub(1))?;
                if via.is_empty() { return self.route(search, &closed, &self.cost, s, t, limit); }
                self.journey(search, &closed, s, via, t).filter(|r| r.millis <= limit)
            })
            .collect();
        let searched = faster.iter().flatten().count();
        let routes = faster.into_iter().zip(&trips.routes).map(|(new, old)| new.or(old.clone())).collect();
        Trips { start: trips.start.clone(), end: trips.end.clone(), via: trips.via.clone(),
                closed, routes, searched }
    }
}
