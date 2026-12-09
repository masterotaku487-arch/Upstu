// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! The score: music (or a bed made from the cut schedule) turned down under
//! every line of speech with a short fade and back up after, cut to nothing
//! for the silence before the title, with the sound effects laid on the cuts:
//! a riser that ends on the climax, a boom on the drop and on the title, a
//! whoosh into the quick cuts of act 2, a hit on each flash cut of act 3.
//!
//! What comes out is the music and effects only. The clips' own sound is mixed
//! with it afterwards.

use std::f64::consts::PI;

use serde::{Deserialize, Serialize};

use crate::schedule::{Kind, Schedule};
use crate::sfx::{Bank, RATE};
use crate::wav::Audio;

/// One effect to place.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SfxEvent {
    /// When, seconds. With `end`, when the effect should end instead.
    pub t: f64,
    /// `boom`, `riser`, `whoosh` or `hit`.
    pub kind: String,
    /// How loud, 0..1.
    pub gain: f32,
    /// The effect ends at `t` rather than starting there.
    pub end: bool,
    /// Only this many seconds of it (the last ones, for a riser).
    pub len: Option<f64>,
}

/// How to mix.
#[derive(Debug, Clone, Copy)]
pub struct MixOptions {
    /// 0 for no effects at all, 1 for the usual, more for louder and denser.
    pub intensity: f32,
    /// The music's level before ducking.
    pub music_vol: f32,
    /// What the music is turned down to under speech (0.28 is 28%).
    pub duck_level: f32,
    /// The fade down and back up, seconds.
    pub duck_fade: f64,
}

impl Default for MixOptions {
    fn default() -> Self {
        Self {
            intensity: 1.0,
            music_vol: 0.8,
            duck_level: 0.28,
            duck_fade: 0.2,
        }
    }
}

/// The effects for a schedule.
pub fn events(s: &Schedule, intensity: f32) -> Vec<SfxEvent> {
    if intensity <= 0.0 {
        return Vec::new();
    }
    let ev = |t: f64, kind: &str, gain: f32, end: bool, len: Option<f64>| SfxEvent {
        t,
        kind: kind.into(),
        gain: gain * intensity,
        end,
        len,
    };
    let mut out = vec![ev(s.title_t, "boom", 1.0, false, None)];
    let climax = s.act_starts[2];
    out.push(ev(
        climax,
        "riser",
        0.7,
        true,
        Some(3.0f64.min(climax - 0.2)),
    ));
    out.push(ev(climax, "boom", 0.8, false, None));
    if s.body - climax >= 2.0 {
        out.push(ev(s.body, "riser", 0.6, true, Some(1.2)));
    }
    let dense = intensity >= 0.35;
    let mut act3 = 0;
    for slot in &s.slots {
        match slot.kind {
            Kind::Card => out.push(ev(slot.t, "boom", 0.4, false, None)),
            Kind::Stinger if dense => out.push(ev(slot.t, "hit", 0.6, false, None)),
            Kind::Clip if dense && slot.hit => {
                act3 += 1;
                if slot.dur >= 0.3 || act3 % 2 == 1 {
                    out.push(ev(slot.t, "hit", 0.5, false, None));
                }
            }
            Kind::Clip if dense && slot.whoosh => out.push(ev(slot.t, "whoosh", 0.5, false, None)),
            _ => {}
        }
    }
    out.sort_by(|a, b| a.t.total_cmp(&b.t));
    out
}

fn smooth(x: f64) -> f64 {
    let x = x.clamp(0.0, 1.0);
    x * x * (3.0 - 2.0 * x)
}

/// A gain of 1 inside `s..e` that falls to 0 in `fade` seconds on either side.
fn weight(t: f64, s: f64, e: f64, fade: f64) -> f64 {
    smooth((t - (s - fade)) / fade) * (1.0 - smooth((t - e) / fade))
}

/// The gain curve for a set of windows: 1 outside them, `low` inside, with fades.
fn curve(frames: usize, windows: &[(f64, f64)], low: f32, fade: f64) -> Vec<f32> {
    let mut g = vec![1f32; frames];
    let r = f64::from(RATE);
    for &(s, e) in windows {
        let from = (((s - fade) * r).floor().max(0.0)) as usize;
        let to = (((e + fade) * r).ceil() as usize).min(frames);
        for (i, v) in g.iter_mut().enumerate().take(to).skip(from) {
            let w = weight(i as f64 / r, s, e, fade) as f32;
            *v = v.min(1.0 - (1.0 - low) * w);
        }
    }
    g
}

/// The music stretched or looped to `frames`, with a fade in and a fade out,
/// as interleaved stereo.
fn music_bed(music: &Audio, frames: usize, end_at: f64) -> Vec<f32> {
    let src = music.to_stereo(RATE);
    let src_frames = src.len() / 2;
    let mut out = vec![0f32; frames * 2];
    if src_frames == 0 {
        return out;
    }
    let r = f64::from(RATE);
    let last = ((end_at * r) as usize).min(frames);
    for i in 0..last {
        let t = i as f64 / r;
        let fade_in = smooth(t / 0.3);
        let fade_out = 1.0 - smooth((t - (end_at - 1.5)) / 1.5);
        let k = (fade_in * fade_out) as f32;
        let j = i % src_frames;
        out[i * 2] = src[j * 2] * k;
        out[i * 2 + 1] = src[j * 2 + 1] * k;
    }
    out
}

/// A bed for a trailer with no music: a drone that swells, a pulse on the beats
/// from act 2 and a double-time pulse with a hiss in act 3.
fn synth_bed(s: &Schedule, frames: usize, end_at: f64) -> Vec<f32> {
    let r = f64::from(RATE);
    let mut x = vec![0f32; frames];
    let total = frames as f64 / r;
    for (i, v) in x.iter_mut().enumerate() {
        let t = i as f64 / r;
        let swell = 0.45 + 0.55 * (t / total).min(1.0);
        let lfo = 0.6 + 0.4 * (2.0 * PI * 0.15 * t).sin();
        *v = ((0.16 * (2.0 * PI * 55.0 * t).sin()
            + 0.10 * (2.0 * PI * 55.4 * t).sin()
            + 0.07 * (2.0 * PI * 82.4 * t).sin() * lfo)
            * swell) as f32;
    }
    let period = if s.bpm > 0.0 { 60.0 / s.bpm } else { 0.5 };
    let kick: Vec<f32> = (0..(0.35 * r) as usize)
        .map(|i| {
            let t = i as f64 / r;
            ((2.0 * PI * (48.0 + 60.0 * (-t * 25.0).exp()) * t).sin() * (-t * 10.0).exp()) as f32
                * 0.55
        })
        .collect();
    let place = |x: &mut Vec<f32>, t: f64, gain: f32| {
        let at = (t * r) as usize;
        for (k, v) in kick.iter().enumerate() {
            if let Some(slot) = x.get_mut(at + k) {
                *slot += v * gain;
            }
        }
    };
    let mut t = s.beat_offset.max(0.0);
    while t < s.body {
        if t >= s.act_starts[1] && t < s.act_starts[2] {
            place(&mut x, t, 0.8);
        } else if t >= s.act_starts[2] {
            place(&mut x, t, 1.0);
            place(&mut x, t + period / 2.0, 0.6);
        } else if t >= 4.0 {
            place(&mut x, t, 0.25);
        }
        t += period;
    }
    let mut seed = 0x1234_5678_9ABC_DEF0u64;
    let mut lp = 0.0f32;
    for (i, v) in x.iter_mut().enumerate() {
        let t = i as f64 / r;
        if t >= s.act_starts[2] && t < s.body {
            seed ^= seed << 13;
            seed ^= seed >> 7;
            seed ^= seed << 17;
            let n = ((seed >> 40) as f32 / 8_388_608.0) - 1.0;
            lp += 0.5 * (n - lp);
            *v += (n - lp) * 0.04 * (1.0 - ((t * 2.0 / period) % 1.0) as f32);
        }
    }
    let r = f64::from(RATE);
    let mut out = vec![0f32; frames * 2];
    for i in 0..frames {
        let t = i as f64 / r;
        let k = if t > end_at {
            0.0
        } else {
            (1.0 - smooth((t - (end_at - 1.5)) / 1.5)) as f32 * smooth(t / 0.3) as f32
        };
        out[i * 2] = x[i] * k;
        out[i * 2 + 1] = x[i.saturating_sub(24)] * k;
    }
    out
}

/// Renders the score as interleaved stereo at [`RATE`].
///
/// `duck` is where somebody speaks (trailer time, seconds). The silence before
/// the title is cut from everything.
pub fn render(
    s: &Schedule,
    duck: &[(f64, f64)],
    music: Option<&Audio>,
    bank: &Bank,
    o: &MixOptions,
) -> Vec<f32> {
    let frames = (s.total * f64::from(RATE)).ceil() as usize;
    let r = f64::from(RATE);
    // the music ends with the title
    let end_at = s.title_t + s.title_dur;
    let mut score = match music {
        Some(m) => music_bed(m, frames, end_at),
        None => synth_bed(s, frames, end_at),
    };
    let duck_gain = curve(frames, duck, o.duck_level, o.duck_fade);
    for (i, g) in duck_gain.iter().enumerate() {
        score[i * 2] *= g * o.music_vol;
        score[i * 2 + 1] *= g * o.music_vol;
    }
    for ev in events(s, o.intensity) {
        let Some(sound) = bank.get(&ev.kind) else {
            continue;
        };
        let total = sound.data.len() / 2;
        let take = ev.len.map_or(total, |l| ((l * r) as usize).min(total));
        let skip = total - take;
        let start = if ev.kind == "whoosh" {
            ev.t - 0.25
        } else if ev.end {
            ev.t - take as f64 / r
        } else {
            ev.t
        };
        let at = (start * r).round() as i64;
        let ramp = if skip > 0 { (0.15 * r) as usize } else { 0 };
        for k in 0..take {
            let i = at + k as i64;
            if i < 0 || i as usize >= frames {
                continue;
            }
            let fade = if k < ramp {
                k as f32 / ramp as f32
            } else {
                1.0
            };
            let gain = ev.gain * fade;
            score[i as usize * 2] += sound.data[(skip + k) * 2] * gain;
            score[i as usize * 2 + 1] += sound.data[(skip + k) * 2 + 1] * gain;
        }
    }
    let silent: Vec<(f64, f64)> = s
        .slots
        .iter()
        .filter(|x| x.kind == Kind::Silence)
        .map(|x| (x.t, x.t + x.dur))
        .collect();
    let quiet = curve(frames, &silent, 0.0, 0.01);
    for (i, g) in quiet.iter().enumerate() {
        score[i * 2] *= g;
        score[i * 2 + 1] *= g;
    }
    let peak = score.iter().fold(0f32, |m, v| m.max(v.abs()));
    if peak > 0.98 {
        for v in &mut score {
            *v *= 0.98 / peak;
        }
    }
    score
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::beats::BeatMap;
    use crate::schedule::{Options, Style, build};

    fn schedule() -> Schedule {
        build(
            &Options {
                target: 60.0,
                style: Style::Epic,
                cards: 3,
                stinger: true,
            },
            &BeatMap::synthetic(120.0, 90.0, 0.0),
        )
    }

    fn rms(x: &[f32], from: f64, to: f64) -> f32 {
        let (a, b) = ((from * 48000.0) as usize * 2, (to * 48000.0) as usize * 2);
        (x[a..b].iter().map(|v| v * v).sum::<f32>() / (b - a) as f32).sqrt()
    }

    fn loud_music(seconds: f64) -> Audio {
        let n = (seconds * 48000.0) as usize;
        Audio {
            rate: 48000,
            channels: 1,
            data: (0..n).map(|i| 0.5 * (i as f32 * 0.05).sin()).collect(),
        }
    }

    #[test]
    fn music_ducks_under_speech_and_comes_back() {
        let s = schedule();
        let bank = Bank::synth();
        let o = MixOptions {
            intensity: 0.0,
            ..Default::default()
        };
        let plain = render(&s, &[], Some(&loud_music(70.0)), &bank, &o);
        let ducked = render(&s, &[(10.0, 12.0)], Some(&loud_music(70.0)), &bank, &o);
        let ratio = rms(&ducked, 10.5, 11.5) / rms(&plain, 10.5, 11.5);
        assert!((ratio - 0.28).abs() < 0.03, "ducked to {ratio}");
        let back = rms(&ducked, 13.0, 14.0) / rms(&plain, 13.0, 14.0);
        assert!((back - 1.0).abs() < 0.01, "back to {back}");
        let mid = rms(&ducked, 9.85, 9.95) / rms(&plain, 9.85, 9.95);
        assert!(mid > 0.3 && mid < 1.0, "fading, at {mid}");
    }

    #[test]
    fn the_silence_before_the_title_is_total() {
        let s = schedule();
        let x = render(
            &s,
            &[],
            Some(&loud_music(70.0)),
            &Bank::synth(),
            &MixOptions::default(),
        );
        let sil = s.slots.iter().find(|x| x.kind == Kind::Silence).unwrap();
        assert!(rms(&x, sil.t + 0.05, sil.t + sil.dur - 0.05) < 1e-6);
        assert!(rms(&x, sil.t - 1.0, sil.t - 0.2) > 0.01);
        assert!(
            rms(&x, s.title_t + 0.05, s.title_t + 0.5) > 0.05,
            "the boom lands on the title"
        );
    }

    #[test]
    fn a_riser_ends_on_the_climax() {
        let s = schedule();
        let ev = events(&s, 1.0);
        let riser = ev
            .iter()
            .find(|e| e.kind == "riser" && e.end && (e.t - s.act_starts[2]).abs() < 1e-9)
            .expect("riser");
        assert!(riser.len.unwrap() <= 3.0);
        assert!(
            ev.iter()
                .any(|e| e.kind == "boom" && (e.t - s.title_t).abs() < 1e-9)
        );
        assert!(ev.iter().any(|e| e.kind == "hit"));
        assert!(events(&s, 0.0).is_empty());
        assert!(
            events(&s, 0.2)
                .iter()
                .all(|e| e.kind != "hit" && e.kind != "whoosh")
        );
    }

    #[test]
    fn a_made_bed_plays_with_no_music() {
        let s = schedule();
        let x = render(
            &s,
            &[],
            None,
            &Bank::synth(),
            &MixOptions {
                intensity: 0.0,
                ..Default::default()
            },
        );
        assert_eq!(x.len(), (s.total * 48000.0).ceil() as usize * 2);
        assert!(rms(&x, 5.0, 8.0) > 0.005);
        assert!(rms(&x, s.act_starts[2] + 1.0, s.act_starts[2] + 3.0) > rms(&x, 5.0, 8.0));
    }
}
