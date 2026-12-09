// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! The one error type of the engine.

/// What can go wrong reading, planning or mixing.
#[derive(Debug, thiserror::Error)]
pub enum TrailerError {
    /// A file could not be read or written.
    #[error("{0}")]
    Io(#[from] std::io::Error),
    /// A WAV file the engine cannot read.
    #[error("WAV: {0}")]
    Wav(String),
    /// JSON that does not match what the engine expects.
    #[error("JSON: {0}")]
    Json(#[from] serde_json::Error),
    /// A request that makes no sense (an unknown style, an empty schedule).
    #[error("{0}")]
    Invalid(String),
}

/// The engine's result.
pub type Result<T> = std::result::Result<T, TrailerError>;
