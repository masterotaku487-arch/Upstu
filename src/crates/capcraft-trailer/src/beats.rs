// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! Where the music hits: onsets from spectral flux, a tempo and a beat grid
//! fitted to them, and the moment the music drops. What `librosa` does for the
//! Python tool, in one pass and without a model.

use serde::{Deserialize, Serialize};

use crate::fft::{Fft, hann};

/// Seconds per step of the energy curve.
pub const ENERGY_STEP: f64 = 0.25;

/// What was found in a piece of music.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct BeatMap {
    /// Seconds long.
    pub duration: f64,
    /// Beats per minute; 0 when no steady pulse was found.
    pub tempo: f64,
    /// Where the first beat falls, seconds.
    pub offset: f64,
    /// The beat grid, seconds.
    pub beats: Vec<f64>,
    /// The hits, seconds.
    pub onsets: Vec<f64>,
    /// How hard each hit is, 0..1, one per onset.
    pub strength: Vec<f64>,
    /// Loudness every [`ENERGY_STEP`] seconds, 0..1.
    pub energy: Vec<f64>,
    /// The step the energy is given at.
    pub energy_step: f64,
    /// Where the loudness jumps up for good: the drop, seconds.
    pub drop: Option<f64>,
}

impl BeatMap {
    /// A grid made up, for a trailer that has no music of its own to follow.
    pub fn synthetic(bpm: f64, duration: f64, offset: f64) -> Self {
        let period = 60.0 / bpm.clamp(40.0, 240.0);
        let mut beats = Vec::new();
        let mut t = offset.max(0.0);
        while t < duration {
            beats.push(t);
            t += period;
        }
        let steps = (duration / ENERGY_STEP).ceil() as usize;
        Self {
            duration,
            tempo: 60.0 / period,
            offset,
            onsets: beats.clone(),
            strength: beats
                .iter()
                .enumerate()
                .map(|(i, _)| if i.is_multiple_of(4) { 1.0 } else { 0.7 })
                .collect(),
            beats,
            energy: (0..steps)
                .map(|i| 0.3 + 0.7 * i as f64 / steps.max(1) as f64)
                .collect(),
            energy_step: ENERGY_STEP,
            drop: None,
        }
    }

    /// Where a cut may fall: the beats cut into `sub` parts each, plus the
    /// hits at least `min_strength` hard. Sorted, with near-duplicates joined.
    pub fn cuts(&self, sub: u32, min_strength: f64) -> Vec<f64> {
        let sub = sub.max(1);
        let mut all: Vec<f64> = Vec::new();
        for pair in self.beats.windows(2) {
            for k in 0..sub {
                all.push(pair[0] + (pair[1] - pair[0]) * f64::from(k) / f64::from(sub));
            }
        }
        if let Some(last) = self.beats.last() {
            all.push(*last);
        }
        for (t, s) in self.onsets.iter().zip(&self.strength) {
            if *s >= min_strength {
                all.push(*t);
            }
        }
        all.sort_by(f64::total_cmp);
        let mut out: Vec<f64> = Vec::with_capacity(all.len());
        for t in all {
            if out.last().is_none_or(|last| t - last > 0.03) {
                out.push(t);
            }
        }
        out
    }
}

/// The FFT size for a sample rate: about 46 ms, a power of two.
fn fft_size(rate: u32) -> usize {
    1usize << (f64::from(rate) * 0.0464).log2().round().clamp(8.0, 13.0) as u32
}

/// Finds the hits, the tempo, the grid and the drop in `mono` (at `rate`).
pub fn analyze(mono: &[f32], rate: u32) -> BeatMap {
    let duration = mono.len() as f64 / f64::from(rate.max(1));
    let mut map = BeatMap {
        duration,
        energy_step: ENERGY_STEP,
        ..Default::default()
    };
    map.energy = energy_curve(mono, rate);
    map.drop = find_drop(&map.energy, duration);
    let n = fft_size(rate);
    let hop = ((f64::from(rate) * 0.0116).round() as usize).max(64);
    if mono.len() < n * 4 {
        return map;
    }
    let frame_s = hop as f64 / f64::from(rate);
    // an onset's flux peaks a quarter window after the window starts
    let lag = (n / 4) as f64 / f64::from(rate);
    let env = normalise(&flux(mono, n, hop), frame_s);
    let (frames, strength) = pick_peaks(&env, frame_s);
    map.onsets = frames.iter().map(|&i| i as f64 * frame_s + lag).collect();
    map.strength = strength;
    if let Some((period, phase, confidence)) = fit_grid(&env, frame_s)
        && confidence >= 1.6
    {
        let period_s = period * frame_s;
        map.tempo = 60.0 / period_s;
        let first = phase * frame_s + lag;
        map.offset = first;
        let mut t = first;
        while t < duration {
            map.beats.push(t);
            t += period_s;
        }
    }
    map
}

/// How much new sound each frame brings: log-compressed spectral flux.
fn flux(x: &[f32], n: usize, hop: usize) -> Vec<f32> {
    let fft = Fft::new(n);
    let win = hann(n);
    let bins = n / 2;
    let frames = (x.len() - n) / hop + 1;
    let scale = 4.0 / n as f32;
    let (mut re, mut im) = (vec![0f32; n], vec![0f32; n]);
    let mut prev = vec![0f32; bins];
    let mut out = Vec::with_capacity(frames);
    for f in 0..frames {
        let s = f * hop;
        for i in 0..n {
            re[i] = x[s + i] * win[i];
            im[i] = 0.0;
        }
        fft.transform(&mut re, &mut im);
        let mut sum = 0f32;
        for k in 1..bins {
            let level = (1.0 + 1000.0 * re[k].hypot(im[k]) * scale).ln();
            if f > 0 {
                sum += (level - prev[k]).max(0.0);
            }
            prev[k] = level;
        }
        out.push(sum);
    }
    out
}

/// The flux with its local average taken off, scaled so the loud hits are near 1.
fn normalise(env: &[f32], frame_s: f64) -> Vec<f32> {
    let w = ((0.5 / frame_s).round() as usize).max(2);
    let mut prefix = Vec::with_capacity(env.len() + 1);
    prefix.push(0f64);
    for v in env {
        prefix.push(prefix.last().unwrap() + f64::from(*v));
    }
    let mut out: Vec<f32> = (0..env.len())
        .map(|i| {
            let (a, b) = (i.saturating_sub(w), (i + w + 1).min(env.len()));
            let avg = (prefix[b] - prefix[a]) / (b - a) as f64;
            (f64::from(env[i]) - avg).max(0.0) as f32
        })
        .collect();
    let mut sorted = out.clone();
    sorted.sort_by(f32::total_cmp);
    let top = sorted
        .get(sorted.len() * 995 / 1000)
        .copied()
        .unwrap_or(0.0);
    if top > 1e-6 {
        for v in &mut out {
            *v = (*v / top).min(1.0);
        }
    }
    out
}

/// Frames that stand out as hits, with their strength.
fn pick_peaks(env: &[f32], frame_s: f64) -> (Vec<usize>, Vec<f64>) {
    let radius = ((0.045 / frame_s).round() as usize).max(2);
    let mean = env.iter().map(|v| f64::from(*v)).sum::<f64>() / env.len().max(1) as f64;
    let var = env
        .iter()
        .map(|v| (f64::from(*v) - mean).powi(2))
        .sum::<f64>()
        / env.len().max(1) as f64;
    let thr = (mean + var.sqrt()).max(0.08) as f32;
    let (mut at, mut strength) = (Vec::new(), Vec::new());
    for i in 0..env.len() {
        if env[i] < thr {
            continue;
        }
        let (a, b) = (i.saturating_sub(radius), (i + radius + 1).min(env.len()));
        let left = env[a..i].iter().all(|v| *v < env[i]);
        let right = env[i + 1..b].iter().all(|v| *v <= env[i]);
        if left && right {
            at.push(i);
            strength.push(f64::from(env[i]));
        }
    }
    (at, strength)
}

/// The grid that best matches the hits: its period and where it starts, in
/// frames, and how much better than chance it scores.
fn fit_grid(env: &[f32], frame_s: f64) -> Option<(f64, f64, f64)> {
    let min_lag = (60.0 / 190.0 / frame_s) as usize;
    let max_lag = (60.0 / 65.0 / frame_s) as usize;
    let n = env.len();
    if n < max_lag * 6 {
        return None;
    }
    let mean = env.iter().sum::<f32>() / n as f32;
    let centred: Vec<f32> = env.iter().map(|v| v - mean).collect();
    // the tempo most hits agree on, leaning towards the usual 120
    let mut best = (0usize, f64::MIN);
    for lag in min_lag..=max_lag {
        let ac: f64 = (0..n - lag)
            .map(|i| f64::from(centred[i] * centred[i + lag]))
            .sum::<f64>()
            / (n - lag) as f64;
        let bpm = 60.0 / (lag as f64 * frame_s);
        let prior = (-0.5 * ((bpm / 120.0).log2() / 0.9).powi(2)).exp();
        if ac * prior > best.1 {
            best = (lag, ac * prior);
        }
    }
    if best.1 <= 0.0 {
        return None;
    }
    let at = |t: f64| -> f64 {
        if t < 0.0 || t >= (n - 1) as f64 {
            return 0.0;
        }
        let (i, f) = (t.floor() as usize, t - t.floor());
        f64::from(env[i]) * (1.0 - f) + f64::from(env[i + 1]) * f
    };
    // refine period and phase against the whole track
    let p0 = best.0 as f64;
    let (mut top, mut found) = (f64::MIN, (p0, 0.0));
    let mut period = p0 * 0.97;
    while period <= p0 * 1.03 {
        let mut phase = 0.0;
        while phase < period {
            let (mut sum, mut count) = (0.0, 0);
            let mut t = phase;
            while t < (n - 1) as f64 {
                sum += at(t) + 0.5 * (at(t - 1.0) + at(t + 1.0));
                count += 1;
                t += period;
            }
            let score = sum / count.max(1) as f64;
            if score > top {
                top = score;
                found = (period, phase);
            }
            phase += 0.5;
        }
        period += p0 * 0.0005;
    }
    let overall = f64::from(env.iter().sum::<f32>()) / n as f64 * 2.0;
    Some((found.0, found.1, top / overall.max(1e-9)))
}

/// Loudness every [`ENERGY_STEP`] seconds, 0 = -60 dB, 1 = 0 dB.
fn energy_curve(x: &[f32], rate: u32) -> Vec<f64> {
    let step = (f64::from(rate) * ENERGY_STEP) as usize;
    if step == 0 {
        return Vec::new();
    }
    x.chunks(step)
        .map(|c| {
            let rms =
                (c.iter().map(|v| f64::from(*v).powi(2)).sum::<f64>() / c.len() as f64).sqrt();
            ((20.0 * (rms + 1e-5).log10() + 60.0) / 60.0).clamp(0.0, 1.0)
        })
        .collect()
}

/// The moment the music gets loud and stays: the biggest rise of the average
/// of the next two seconds over the last two, in the middle of the track.
fn find_drop(energy: &[f64], duration: f64) -> Option<f64> {
    let w = (2.0 / ENERGY_STEP) as usize;
    if energy.len() < w * 3 {
        return None;
    }
    let mean = |s: &[f64]| s.iter().sum::<f64>() / s.len() as f64;
    let (mut best, mut at) = (0.0, None);
    for i in w..energy.len() - w {
        let t = i as f64 * ENERGY_STEP;
        if t < duration * 0.2 || t > duration * 0.97 {
            continue;
        }
        let rise = mean(&energy[i..i + w]) - mean(&energy[i - w..i]);
        if rise > best {
            best = rise;
            at = Some(t);
        }
    }
    if best >= 0.10 { at } else { None }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Clicks (short decaying bursts) every `period` seconds from `offset`.
    pub fn clicks(rate: u32, seconds: f64, period: f64, offset: f64) -> Vec<f32> {
        let n = (seconds * f64::from(rate)) as usize;
        let mut x = vec![0f32; n];
        let mut seed = 12345u32;
        let mut t = offset;
        while t < seconds {
            let start = (t * f64::from(rate)) as usize;
            for i in 0..(0.05 * f64::from(rate)) as usize {
                if start + i < n {
                    seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
                    let noise = (seed >> 8) as f32 / 8_388_608.0 - 1.0;
                    x[start + i] = noise * (-(i as f32) / (0.01 * rate as f32)).exp() * 0.8;
                }
            }
            t += period;
        }
        x
    }

    #[test]
    fn onsets_land_on_the_clicks() {
        let rate = 22050;
        let map = analyze(&clicks(rate, 20.0, 0.5, 0.3), rate);
        assert!(map.onsets.len() >= 35, "{} onsets", map.onsets.len());
        for t in map.onsets.iter().take(30) {
            let off = ((t - 0.3) / 0.5).round() * 0.5 + 0.3 - t;
            assert!(off.abs() < 0.03, "onset {t} is {off} from a click");
        }
    }

    #[test]
    fn the_tempo_and_the_grid_are_found() {
        for (period, bpm) in [(0.5, 120.0), (60.0 / 140.0, 140.0), (60.0 / 95.0, 95.0)] {
            let rate = 44100;
            let map = analyze(&clicks(rate, 30.0, period, 0.2), rate);
            assert!(
                (map.tempo - bpm).abs() < 1.5,
                "tempo {} for {bpm}",
                map.tempo
            );
            let off = ((map.offset - 0.2) / period).round() * period + 0.2 - map.offset;
            assert!(off.abs() < 0.03, "grid starts {off} from the clicks");
            let last = map.beats.last().unwrap();
            let k = ((last - 0.2) / period).round();
            assert!(
                (0.2 + k * period - last).abs() < 0.05,
                "grid drifted by the end: {last}"
            );
        }
    }

    #[test]
    fn the_drop_is_where_the_music_gets_loud() {
        let rate = 22050;
        let x: Vec<f32> = (0..rate as usize * 30)
            .map(|i| {
                let loud = if i > rate as usize * 18 { 0.6 } else { 0.05 };
                loud * (i as f32 * 0.1).sin()
            })
            .collect();
        let drop = analyze(&x, rate).drop.expect("a drop");
        assert!((drop - 18.0).abs() < 0.6, "{drop}");
    }

    #[test]
    fn silence_has_no_beats() {
        let map = analyze(&vec![0.0; 22050 * 10], 22050);
        assert!(map.beats.is_empty() && map.drop.is_none());
    }

    #[test]
    fn cuts_subdivide_the_beats() {
        let map = BeatMap::synthetic(120.0, 4.0, 0.0);
        let c = map.cuts(2, 2.0);
        assert!((c[1] - 0.25).abs() < 1e-9 && (c[2] - 0.5).abs() < 1e-9);
    }
}
