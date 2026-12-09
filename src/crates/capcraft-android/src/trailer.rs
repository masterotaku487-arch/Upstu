// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! The Android-facing cinematic trailer planner.

use capcraft_trailer::beats::BeatMap;
use capcraft_trailer::schedule::{self, Options, Style};

use crate::MobileError;

/// Builds the cinematic three-act plan used by the Trailer Maker screen.
///
/// The plan is returned as JSON so the Kotlin UI can show its summary while
/// the existing native timeline remains responsible for applying the edit.
#[uniffi::export]
pub fn trailer_plan(
    target_seconds: u32,
    style: String,
    cards: u32,
    stinger: bool,
) -> Result<String, MobileError> {
    let style = Style::parse(&style).map_err(|error| error.to_string())?;
    let target = f64::from(target_seconds.max(15));
    let beats = BeatMap::synthetic(120.0, target + 5.0, 0.0);
    let plan = schedule::build(
        &Options {
            target,
            style,
            cards: cards.min(3) as usize,
            stinger,
        },
        &beats,
    );
    serde_json::to_string(&plan).map_err(|error| error.to_string().into())
}
