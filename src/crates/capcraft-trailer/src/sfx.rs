// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! The sound effects, made from scratch so there is nothing to license:
//! `boom`, `riser`, `whoosh` and `hit`. Drop a file of the same name in the
//! `assets/sfx` folder and it replaces the made one.

use std::f64::consts::PI;
use std::path::Path;

use crate::error::Result;
use crate::wav;

/// The rate everything is mixed at.
pub const RATE: u32 = 48_000;

/// The effect names.
pub const NAMES: [&str; 4] = ["boom", "riser", "whoosh", "hit"];

/// One effect: interleaved stereo at [`RATE`].
#[derive(Debug, Clone, Default)]
pub struct Sound {
    /// Interleaved stereo samples.
    pub data: Vec<f32>,
}

impl Sound {
    /// Seconds long.
    pub fn seconds(&self) -> f64 {
        self.data.len() as f64 / 2.0 / f64::from(RATE)
    }
}

/// The four effects.
#[derive(Debug, Clone)]
pub struct Bank {
    /// A deep impact for a title or a drop.
    pub boom: Sound,
    /// A rise in tension that ends on a cut.
    pub riser: Sound,
    /// A rush between two scenes.
    pub whoosh: Sound,
    /// A dry hit for a quick cut.
    pub hit: Sound,
}

impl Bank {
    /// The effect called `name`.
    pub fn get(&self, name: &str) -> Option<&Sound> {
        match name {
            "boom" => Some(&self.boom),
            "riser" => Some(&self.riser),
            "whoosh" => Some(&self.whoosh),
            "hit" => Some(&self.hit),
            _ => None,
        }
    }

    /// The made effects.
    pub fn synth() -> Self {
        Self {
            boom: boom(),
            riser: riser(),
            whoosh: whoosh(),
            hit: hit(),
        }
    }

    /// The files in `dir` where there are any, the made effects for the rest.
    pub fn load(dir: Option<&Path>) -> Self {
        let mut bank = Self::synth();
        let Some(dir) = dir else { return bank };
        for name in NAMES {
            let Ok(audio) = wav::read(&dir.join(format!("{name}.wav"))) else {
                continue;
            };
            let sound = Sound {
                data: audio.to_stereo(RATE),
            };
            if sound.data.is_empty() {
                continue;
            }
            match name {
                "boom" => bank.boom = sound,
                "riser" => bank.riser = sound,
                "whoosh" => bank.whoosh = sound,
                _ => bank.hit = sound,
            }
        }
        bank
    }

    /// Writes the four effects to `dir` as `boom.wav` and so on.
    pub fn write(&self, dir: &Path) -> Result<()> {
        for name in NAMES {
            wav::write(
                &dir.join(format!("{name}.wav")),
                RATE,
                2,
                &self.get(name).expect("a name").data,
            )?;
        }
        Ok(())
    }
}

struct Rng(u64);

impl Rng {
    fn next(&mut self) -> f32 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        ((self.0 >> 40) as f32 / 8_388_608.0) - 1.0
    }
}

fn frames(seconds: f64) -> usize {
    (seconds * f64::from(RATE)) as usize
}

/// Mono to stereo, the right side a hair late so it is not a point in the middle.
fn widen(mono: &[f32]) -> Sound {
    let delay = 24;
    let mut data = Vec::with_capacity(mono.len() * 2);
    for i in 0..mono.len() {
        data.push(mono[i]);
        data.push(if i >= delay { mono[i - delay] } else { 0.0 });
    }
    Sound { data }
}

fn normalise(x: &mut [f32], peak: f32) {
    let top = x.iter().fold(0f32, |m, v| m.max(v.abs()));
    if top > 1e-9 {
        for v in x.iter_mut() {
            *v *= peak / top;
        }
    }
}

/// A deep impact: a sine that falls from 110 to 38 Hz, a burst of low noise on top.
pub fn boom() -> Sound {
    let n = frames(2.4);
    let mut rng = Rng(0x9E37_79B9_7F4A_7C15);
    let (mut phase, mut lp) = (0.0f64, 0.0f32);
    let mut x = Vec::with_capacity(n);
    for i in 0..n {
        let t = i as f64 / f64::from(RATE);
        phase += 2.0 * PI * (38.0 + 72.0 * (-t * 7.0).exp()) / f64::from(RATE);
        lp += 0.06 * (rng.next() - lp);
        let body = phase.sin() as f32 * (-t * 1.9).exp() as f32;
        let crack = lp * 3.0 * (-t * 13.0).exp() as f32;
        x.push(body + 0.5 * crack);
    }
    normalise(&mut x, 0.95);
    widen(&x)
}

/// Rising tension: noise that brightens and a sweep that climbs, louder to the end.
pub fn riser() -> Sound {
    let len = 3.0;
    let n = frames(len);
    let mut rng = Rng(0xD1B5_4A32_D192_ED03);
    let (mut phase, mut lp) = (0.0f64, 0.0f32);
    let mut x = Vec::with_capacity(n);
    for i in 0..n {
        let u = i as f64 / n as f64;
        let t = i as f64 / f64::from(RATE);
        phase += 2.0 * PI * (150.0 + 1900.0 * u * u) / f64::from(RATE);
        lp += (0.02 + 0.5 * (u * u) as f32) * (rng.next() - lp);
        let amp = u.powf(2.2) as f32;
        let tail = if len - t < 0.02 {
            ((len - t) / 0.02) as f32
        } else {
            1.0
        };
        x.push((0.7 * lp + 0.22 * phase.sin() as f32) * amp * tail);
    }
    normalise(&mut x, 0.9);
    widen(&x)
}

/// A rush: band-passed noise that sweeps up, in a bell of volume.
pub fn whoosh() -> Sound {
    let n = frames(0.7);
    let mut rng = Rng(0xA076_1D64_78BD_642F);
    let (mut fast, mut slow) = (0.0f32, 0.0f32);
    let mut x = Vec::with_capacity(n);
    for i in 0..n {
        let u = i as f64 / n as f64;
        let noise = rng.next();
        fast += (0.04 + 0.45 * u as f32) * (noise - fast);
        slow += 0.015 * (noise - slow);
        let bell = (PI * u).sin().powi(2) as f32;
        x.push((fast - slow) * bell);
    }
    normalise(&mut x, 0.8);
    widen(&x)
}

/// A dry hit: a short thump and a metallic burst.
pub fn hit() -> Sound {
    let n = frames(0.4);
    let mut rng = Rng(0xE703_7ED1_A0B4_28DB);
    let (mut lp, mut phase) = (0.0f32, 0.0f64);
    let mut x = Vec::with_capacity(n);
    for i in 0..n {
        let t = i as f64 / f64::from(RATE);
        phase += 2.0 * PI * (60.0 + 120.0 * (-t * 30.0).exp()) / f64::from(RATE);
        let noise = rng.next();
        lp += 0.3 * (noise - lp);
        let metal = (noise - lp) * (-t * 28.0).exp() as f32;
        let ring = (2.0 * PI * 2300.0 * t).sin() as f32 * (-t * 40.0).exp() as f32;
        x.push(0.8 * phase.sin() as f32 * (-t * 18.0).exp() as f32 + 0.5 * metal + 0.15 * ring);
    }
    normalise(&mut x, 0.9);
    widen(&x)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_effects_are_there_and_the_right_length() {
        let bank = Bank::synth();
        for (name, secs) in [("boom", 2.4), ("riser", 3.0), ("whoosh", 0.7), ("hit", 0.4)] {
            let s = bank.get(name).unwrap();
            assert!((s.seconds() - secs).abs() < 0.01, "{name}");
            let peak = s.data.iter().fold(0f32, |m, v| m.max(v.abs()));
            assert!(peak > 0.5 && peak <= 1.0, "{name} peak {peak}");
        }
    }

    #[test]
    fn the_riser_gets_louder_and_the_boom_dies_away() {
        let rms = |s: &[f32]| (s.iter().map(|v| v * v).sum::<f32>() / s.len() as f32).sqrt();
        let r = riser().data;
        assert!(rms(&r[r.len() * 3 / 4..]) > 4.0 * rms(&r[..r.len() / 4]));
        let b = boom().data;
        assert!(rms(&b[..b.len() / 8]) > 4.0 * rms(&b[b.len() * 3 / 4..]));
    }

    #[test]
    fn a_file_in_the_folder_replaces_the_made_effect() {
        let dir = std::env::temp_dir().join(format!("cct-sfx-{}", std::process::id()));
        wav::write(&dir.join("hit.wav"), 24000, 1, &vec![0.25; 2400]).unwrap();
        let bank = Bank::load(Some(&dir));
        assert!((bank.hit.seconds() - 0.1).abs() < 0.01);
        assert!((bank.boom.seconds() - 2.4).abs() < 0.01);
        std::fs::remove_dir_all(dir).ok();
    }
}
