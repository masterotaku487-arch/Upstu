// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! The cinematic trailer engine.
//!
//! Four jobs, none of them needing a model or a network:
//!
//! - [`beats`]: where the music hits, its tempo and beat grid, and its drop.
//! - [`schedule`]: the three-act cut schedule (a hook, a ramp that speeds up,
//!   a climax of flash cuts, a silence, the title and a stinger), with every
//!   cut snapped to the music.
//! - [`sfx`]: the sound effects (boom, riser, whoosh, hit) made from scratch.
//! - [`mix`]: the score under it all: music or a made-up bed, turned down
//!   under every line of speech, cut to nothing for the silence, with the
//!   effects laid on the cuts.
//!
//! The `trailer-engine` binary puts these behind JSON so the Python Trailer
//! Maker can call it; the same functions are there for the app to link.

pub mod beats;
pub mod error;
pub mod fft;
pub mod mix;
pub mod schedule;
pub mod sfx;
pub mod wav;

pub use beats::BeatMap;
pub use error::{Result, TrailerError};
pub use schedule::{Kind, Options, Role, Schedule, Slot, Style};
