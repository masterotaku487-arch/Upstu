// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! The cut schedule: a trailer's tension curve in three acts, as a list of
//! slots in time that something is then put into.
//!
//! - Act 1, the hook: slow cuts (4 s down to 2.5 s), the atmosphere, one
//!   mysterious line.
//! - Act 2, the climb: the cuts speed up from 2 s to 0.8 s, action and
//!   reactions taking turns.
//! - Act 3, the climax: flash cuts of 0.5 s down to 0.2 s.
//!
//! Then a silence, the title, and a black gap with a last scene after it (the
//! stinger). Text cards sit at the start, between acts 1 and 2 and just before
//! act 3. Every cut is snapped to a beat or a hit of the music, and the climax
//! starts on the drop when the music has one.

use serde::{Deserialize, Serialize};

use crate::beats::BeatMap;
use crate::error::{Result, TrailerError};

/// The pace and shape of the trailer.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Style {
    /// Frantic: a short hook, a long climb, a long climax.
    Shonen,
    /// Slow burn: a long hook and a short, sharp end.
    Suspense,
    /// The balanced epic: 30% / 45% / 25%.
    Epic,
}

impl Style {
    /// Reads a style by name (the Portuguese names the UI uses work too).
    pub fn parse(name: &str) -> Result<Self> {
        match name.trim().to_lowercase().as_str() {
            "shonen" | "acao" | "ação" | "action" => Ok(Self::Shonen),
            "suspense" | "misterio" | "mistério" | "mystery" => Ok(Self::Suspense),
            "epic" | "epico" | "épico" | "drama" => Ok(Self::Epic),
            other => Err(TrailerError::Invalid(format!("unknown style `{other}`"))),
        }
    }

    /// The share of the body each act takes, and how much each act's cut
    /// length is stretched.
    fn shape(self) -> ([f64; 3], [f64; 3]) {
        match self {
            Self::Shonen => ([0.22, 0.46, 0.32], [0.8, 0.9, 0.9]),
            Self::Suspense => ([0.40, 0.42, 0.18], [1.25, 1.15, 1.0]),
            Self::Epic => ([0.30, 0.45, 0.25], [1.0, 1.0, 1.0]),
        }
    }
}

/// What a slot holds.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    /// A piece of the video.
    Clip,
    /// White text on black.
    Card,
    /// Black and no sound at all, before the title.
    Silence,
    /// The title card, with its boom.
    Title,
    /// Black, between the title and the stinger.
    Black,
    /// The last scene, after the title.
    Stinger,
}

/// What kind of scene suits a clip slot.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Role {
    /// A landscape or a calm, good-looking shot.
    Atmos,
    /// A scene with one short, striking line.
    Hook,
    /// Motion and impact.
    Action,
    /// A face, a reaction.
    Reaction,
    /// The strongest picture and sound, for the flash cuts.
    Climax,
    /// The joke or reveal after the title.
    Stinger,
    /// Not a clip.
    None,
}

/// One stretch of the trailer.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Slot {
    /// Its place in the list.
    pub i: usize,
    /// 1, 2 or 3; 0 for what comes after the acts.
    pub act: u8,
    /// What it holds.
    pub kind: Kind,
    /// What suits it, for a clip.
    pub role: Role,
    /// Where it starts in the trailer, seconds.
    pub t: f64,
    /// How long it is.
    pub dur: f64,
    /// A white flash on its first frames.
    pub flash: bool,
    /// A whoosh carries the cut into it.
    pub whoosh: bool,
    /// A hit lands on its first frame.
    pub hit: bool,
    /// Which text card this is (0, 1, 2), for a card.
    pub card: Option<usize>,
}

/// What to ask of [`build`].
#[derive(Debug, Clone, Copy)]
pub struct Options {
    /// How long the trailer is, seconds.
    pub target: f64,
    /// Its shape.
    pub style: Style,
    /// How many text cards, 0 to 3.
    pub cards: usize,
    /// Whether a last scene follows the title.
    pub stinger: bool,
}

/// The finished schedule.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Schedule {
    /// The length asked for.
    pub target: f64,
    /// The length it came to.
    pub total: f64,
    /// The shape.
    pub style: Style,
    /// The tempo the cuts follow.
    pub bpm: f64,
    /// Where the first beat is.
    pub beat_offset: f64,
    /// Where each act starts.
    pub act_starts: [f64; 3],
    /// Where the body (the three acts) ends and the silence begins.
    pub body: f64,
    /// Where the title card starts.
    pub title_t: f64,
    /// How long the title card is.
    pub title_dur: f64,
    /// Where the music drops, when it does.
    pub drop: Option<f64>,
    /// Every slot, in order and with no gaps.
    pub slots: Vec<Slot>,
}

/// The cut closest to `target` within `lo..=hi`.
fn nearest_in(cuts: &[f64], target: f64, lo: f64, hi: f64) -> Option<f64> {
    let first = cuts.partition_point(|c| *c < lo);
    cuts[first..]
        .iter()
        .take_while(|c| **c <= hi)
        .copied()
        .min_by(|a, b| (a - target).abs().total_cmp(&(b - target).abs()))
}

fn nearest(cuts: &[f64], target: f64, within: f64) -> Option<f64> {
    nearest_in(cuts, target, target - within, target + within)
}

fn role_for(act: u8, k: usize) -> Role {
    match act {
        1 => match k {
            0 => Role::Atmos,
            1 => Role::Hook,
            _ if k.is_multiple_of(3) => Role::Reaction,
            _ => Role::Atmos,
        },
        2 if k % 3 == 2 => Role::Reaction,
        2 => Role::Action,
        _ => Role::Climax,
    }
}

struct Pace {
    from: f64,
    to: f64,
    min: f64,
}

/// Cuts `a0..a1` into slots whose length goes from `pace.from` to `pace.to`,
/// every end snapped to a cut of the music.
fn fill(slots: &mut Vec<Slot>, act: u8, a0: f64, a1: f64, pace: &Pace, cuts: &[f64]) {
    let len = a1 - a0;
    if len < 0.1 {
        return;
    }
    let (mut t, mut k) = (a0, 0usize);
    while a1 - t > 1e-6 {
        let progress = ((t - a0) / len).clamp(0.0, 1.0);
        let role = role_for(act, k);
        let mut d = pace.from + (pace.to - pace.from) * progress;
        if role == Role::Hook {
            d = d.max(2.4);
        }
        d = d.max(pace.min);
        let mut end = if a1 - t <= d * 1.4 {
            a1
        } else {
            nearest_in(cuts, t + d, (t + 0.6 * d).max(t + pace.min), t + 1.45 * d).unwrap_or(t + d)
        };
        if a1 - end < pace.min * 0.8 {
            end = a1;
        }
        slots.push(Slot {
            i: 0,
            act,
            kind: Kind::Clip,
            role,
            t,
            dur: end - t,
            flash: act == 3,
            whoosh: act == 2 && end - t < 1.4,
            hit: act == 3,
            card: None,
        });
        t = end;
        k += 1;
    }
}

fn plain(act: u8, kind: Kind, t: f64, dur: f64) -> Slot {
    Slot {
        i: 0,
        act,
        kind,
        role: if kind == Kind::Stinger {
            Role::Stinger
        } else {
            Role::None
        },
        t,
        dur,
        flash: false,
        whoosh: false,
        hit: false,
        card: None,
    }
}

/// Lays out the trailer.
pub fn build(opts: &Options, beats: &BeatMap) -> Schedule {
    let target = opts.target.max(15.0);
    let long = target >= 45.0;
    let title_dur = if long { 3.0 } else { 2.5 };
    let stinger = opts.stinger && target >= 25.0;
    let (stinger_len, gap) = if stinger {
        (1.5, if long { 2.0 } else { 1.0 })
    } else {
        (0.0, 0.0)
    };
    let silence = if long { 0.8 } else { 0.6 };
    let body = (target - title_dur - gap - stinger_len - silence).max(6.0);
    let card_len = if long { 1.9 } else { 1.5 };
    let cards = opts.cards.min(3);
    let (share, stretch) = opts.style.shape();

    let beat_cuts = beats.cuts(1, 0.6);
    let mut b1 = nearest(&beat_cuts, body * share[0], 0.6)
        .unwrap_or(body * share[0])
        .max(3.0);
    let by_share = body * (share[0] + share[1]);
    let mut b2 = match beats.drop {
        Some(d) if (d - by_share).abs() <= body * 0.15 => d,
        _ => nearest(&beat_cuts, by_share, 0.6).unwrap_or(by_share),
    };
    b2 = b2.min(body - 1.5).max(b1 + 3.0);
    b1 = b1.min(b2 - 3.0).max(1.0);

    // the text cards: their ends snap to the beat, so the cut after is on it
    let mut cards_at: Vec<(usize, f64, f64)> = Vec::new();
    let snap_end =
        |from: f64, want: f64| nearest(&beat_cuts, from + want, 0.45).unwrap_or(from + want);
    let mut act1_from = 0.0;
    let mut act2_from = b1;
    let mut act2_to = b2;
    if cards >= 1 {
        let end = snap_end(0.0, card_len).min(b1 - 1.0);
        cards_at.push((0, 0.0, end));
        act1_from = end;
    }
    if cards >= 3 {
        let end = snap_end(b1, card_len).min(b2 - 2.0);
        cards_at.push((1, b1, end - b1));
        act2_from = end;
    }
    if cards >= 2 {
        let start = nearest(&beat_cuts, b2 - card_len, 0.45)
            .unwrap_or(b2 - card_len)
            .max(act2_from + 1.0);
        cards_at.push((2, start, b2 - start));
        act2_to = start;
    }

    let mut slots: Vec<Slot> = Vec::new();
    let c1 = beats.cuts(1, 0.6);
    let c2 = beats.cuts(2, 0.5);
    let beat_period = if beats.tempo > 0.0 {
        60.0 / beats.tempo
    } else {
        0.5
    };
    let c3 = beats.cuts(if beat_period > 0.5 { 4 } else { 2 }, 0.35);
    fill(
        &mut slots,
        1,
        act1_from,
        b1,
        &Pace {
            from: 4.0 * stretch[0],
            to: 2.5 * stretch[0],
            min: 1.8,
        },
        &c1,
    );
    fill(
        &mut slots,
        2,
        act2_from,
        act2_to,
        &Pace {
            from: 2.0 * stretch[1],
            to: 0.8 * stretch[1],
            min: 0.6,
        },
        &c2,
    );
    fill(
        &mut slots,
        3,
        b2,
        body,
        &Pace {
            from: 0.5 * stretch[2],
            to: 0.2 * stretch[2],
            min: 0.16,
        },
        &c3,
    );
    for (card, t, dur) in cards_at {
        let act = if t < b1 {
            1
        } else if t < b2 {
            2
        } else {
            3
        };
        let mut s = plain(act, Kind::Card, t, dur);
        s.card = Some(card);
        slots.push(s);
    }
    slots.sort_by(|a, b| a.t.total_cmp(&b.t));

    let mut t = body;
    for (kind, dur) in [
        (Kind::Silence, silence),
        (Kind::Title, title_dur),
        (Kind::Black, gap),
        (Kind::Stinger, stinger_len),
    ] {
        if dur > 0.0 {
            slots.push(plain(0, kind, t, dur));
            t += dur;
        }
    }
    for (i, s) in slots.iter_mut().enumerate() {
        s.i = i;
    }
    let title_t = body + silence;
    Schedule {
        target,
        total: t,
        style: opts.style,
        bpm: beats.tempo,
        beat_offset: beats.offset,
        act_starts: [0.0, b1, b2],
        body,
        title_t,
        title_dur,
        drop: beats.drop,
        slots,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn opts(target: f64, style: Style, cards: usize) -> Options {
        Options {
            target,
            style,
            cards,
            stinger: true,
        }
    }

    #[test]
    fn the_slots_fill_the_trailer_with_no_gaps() {
        let beats = BeatMap::synthetic(128.0, 120.0, 0.1);
        for target in [30.0, 60.0, 90.0, 120.0] {
            for style in [Style::Shonen, Style::Suspense, Style::Epic] {
                for cards in 0..=3 {
                    let s = build(&opts(target, style, cards), &beats);
                    assert!(
                        (s.total - target).abs() < 0.01,
                        "{target} {style:?}: {}",
                        s.total
                    );
                    let mut t = 0.0;
                    for slot in &s.slots {
                        assert!(
                            (slot.t - t).abs() < 1e-6,
                            "gap at {t} (slot {} starts {})",
                            slot.i,
                            slot.t
                        );
                        assert!(slot.dur > 0.0);
                        t += slot.dur;
                    }
                    assert!((t - s.total).abs() < 1e-6);
                }
            }
        }
    }

    #[test]
    fn the_cuts_speed_up_through_the_acts() {
        let beats = BeatMap::synthetic(120.0, 120.0, 0.0);
        let s = build(&opts(90.0, Style::Epic, 3), &beats);
        let avg = |act: u8| {
            let d: Vec<f64> = s
                .slots
                .iter()
                .filter(|x| x.act == act && x.kind == Kind::Clip)
                .map(|x| x.dur)
                .collect();
            d.iter().sum::<f64>() / d.len() as f64
        };
        assert!(avg(1) > 2.4 && avg(1) < 4.2, "act 1 {}", avg(1));
        assert!(avg(2) < avg(1) && avg(2) > 0.7, "act 2 {}", avg(2));
        assert!(avg(3) < 0.6 && avg(3) > 0.15, "act 3 {}", avg(3));
        let act2: Vec<f64> = s
            .slots
            .iter()
            .filter(|x| x.act == 2 && x.kind == Kind::Clip)
            .map(|x| x.dur)
            .collect();
        assert!(act2.first().unwrap() > act2.last().unwrap(), "{act2:?}");
    }

    #[test]
    fn clip_cuts_fall_on_the_beat() {
        let beats = BeatMap::synthetic(120.0, 120.0, 0.0);
        let s = build(&opts(60.0, Style::Epic, 3), &beats);
        let on_grid = |t: f64| ((t / 0.25).round() * 0.25 - t).abs() < 1e-6;
        let clips: Vec<&Slot> = s.slots.iter().filter(|x| x.kind == Kind::Clip).collect();
        let hit = clips.iter().filter(|c| on_grid(c.t)).count();
        assert!(
            hit as f64 / clips.len() as f64 > 0.8,
            "{hit} of {}",
            clips.len()
        );
        assert!(on_grid(s.act_starts[2]), "the climax starts on the beat");
    }

    #[test]
    fn the_climax_starts_on_the_drop() {
        let mut beats = BeatMap::synthetic(120.0, 120.0, 0.0);
        beats.drop = Some(40.5);
        let s = build(&opts(60.0, Style::Epic, 3), &beats);
        assert!((s.act_starts[2] - 40.5).abs() < 1e-9, "{:?}", s.act_starts);
        // a drop nowhere near where the climax belongs is ignored
        beats.drop = Some(8.0);
        let far = build(&opts(60.0, Style::Epic, 3), &beats);
        assert!(far.act_starts[2] > 30.0, "{:?}", far.act_starts);
    }

    #[test]
    fn the_end_is_silence_title_black_stinger() {
        let s = build(
            &opts(60.0, Style::Shonen, 3),
            &BeatMap::synthetic(128.0, 90.0, 0.0),
        );
        let kinds: Vec<Kind> = s.slots.iter().rev().take(4).map(|x| x.kind).collect();
        assert_eq!(
            kinds,
            [Kind::Stinger, Kind::Black, Kind::Title, Kind::Silence]
        );
        assert!((s.slots.last().unwrap().dur - 1.5).abs() < 1e-9);
        let none = build(
            &Options {
                stinger: false,
                ..opts(60.0, Style::Shonen, 3)
            },
            &BeatMap::synthetic(128.0, 90.0, 0.0),
        );
        assert_eq!(none.slots.last().unwrap().kind, Kind::Title);
    }

    #[test]
    fn the_cards_sit_where_asked() {
        let beats = BeatMap::synthetic(120.0, 90.0, 0.0);
        let three = build(&opts(60.0, Style::Epic, 3), &beats);
        let cards: Vec<&Slot> = three
            .slots
            .iter()
            .filter(|x| x.kind == Kind::Card)
            .collect();
        assert_eq!(cards.len(), 3);
        assert_eq!(cards[0].t, 0.0);
        assert!((cards[1].t - three.act_starts[1]).abs() < 1e-9);
        assert!((cards[2].t + cards[2].dur - three.act_starts[2]).abs() < 1e-9);
        assert!(
            build(&opts(60.0, Style::Epic, 0), &beats)
                .slots
                .iter()
                .all(|x| x.kind != Kind::Card)
        );
    }

    #[test]
    fn no_clip_is_shorter_than_its_acts_minimum() {
        for bpm in [90.0, 128.0, 170.0] {
            let beats = BeatMap::synthetic(bpm, 130.0, 0.0);
            for style in [Style::Shonen, Style::Suspense, Style::Epic] {
                for target in [30.0, 60.0, 120.0] {
                    let s = build(&opts(target, style, 3), &beats);
                    for x in s.slots.iter().filter(|x| x.kind == Kind::Clip) {
                        let min = match x.act {
                            1 => 1.8,
                            2 => 0.6,
                            _ => 0.16,
                        };
                        // the one that closes an act may be a little shorter than a full cut
                        let last = s
                            .slots
                            .iter()
                            .rfind(|y| y.kind == Kind::Clip && y.act == x.act)
                            .map(|y| y.i);
                        assert!(
                            x.dur >= min * 0.79 || Some(x.i) == last,
                            "{bpm} {style:?} {target}: {} s in act {}",
                            x.dur,
                            x.act
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn the_hook_gets_room_for_a_line() {
        let s = build(
            &opts(60.0, Style::Shonen, 1),
            &BeatMap::synthetic(140.0, 90.0, 0.0),
        );
        let hook = s
            .slots
            .iter()
            .find(|x| x.role == Role::Hook)
            .expect("a hook");
        assert!(hook.dur >= 2.3, "{}", hook.dur);
    }

    #[test]
    fn no_beats_still_gives_a_schedule() {
        let s = build(&opts(60.0, Style::Epic, 3), &BeatMap::default());
        assert!((s.total - 60.0).abs() < 0.01);
    }

    #[test]
    fn styles_parse() {
        assert_eq!(Style::parse("Ação").unwrap(), Style::Shonen);
        assert!(Style::parse("nope").is_err());
    }
}
