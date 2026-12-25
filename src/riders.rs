//! Matatu passengers: waiting at a stage, boarding if there is a seat, riding to town.

use pyo3::prelude::*;
use std::collections::{HashMap, VecDeque};

/// The people who travel by matatu. All lines end in town, so everyone takes the
/// first matatu with a free seat and rides it to the end.
#[pyclass(frozen)]
pub struct Riders {
    /// Where each person waits, and the second they get there.
    pub stage: Vec<usize>,
    pub arrive: Vec<usize>,
    /// Junctions close together share one stage: `platform[junction]` is the one that stands for all.
    pub platform: Vec<usize>,
    pub seats: usize,
}

/// Who is waiting where and who is on which matatu, right now.
pub struct Boarding<'a> {
    riders: Option<&'a Riders>,
    queues: HashMap<usize, VecDeque<usize>>,
    onboard: Vec<Vec<usize>>,
    /// The second each person got on and got off; -1 means never.
    pub boarded: Vec<f64>,
    pub arrived: Vec<f64>,
}

impl<'a> Boarding<'a> {
    pub fn new(riders: Option<&'a Riders>, vehicles: usize) -> Self {
        let people = riders.map_or(0, |r| r.stage.len());
        let mut queues: HashMap<usize, VecDeque<usize>> = HashMap::new();
        if let Some(r) = riders {
            let mut order: Vec<usize> = (0..people).collect();
            order.sort_by_key(|&p| r.arrive[p]); // first come, first served
            for p in order { queues.entry(r.platform[r.stage[p]]).or_default().push_back(p); }
        }
        Boarding { riders, queues, onboard: vec![Vec::new(); vehicles],
                   boarded: vec![-1.0; people], arrived: vec![-1.0; people] }
    }

    /// A matatu stands at a junction: people who are already waiting take the free seats.
    pub fn stop(&mut self, matatu: usize, junction: usize, now: usize) {
        let Some(riders) = self.riders else { return };
        let Some(queue) = self.queues.get_mut(&riders.platform[junction]) else { return };
        while self.onboard[matatu].len() < riders.seats {
            let Some(&person) = queue.front() else { break };
            if riders.arrive[person] > now { break; }
            queue.pop_front();
            self.boarded[person] = now as f64;
            self.onboard[matatu].push(person);
        }
    }

    /// A matatu reached the end of its line: everyone gets off.
    pub fn finish(&mut self, matatu: usize, second: usize) {
        for person in self.onboard[matatu].drain(..) { self.arrived[person] = second as f64; }
    }
}
