// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! `trailer-engine`: the trailer engine behind JSON and WAV files, for the
//! Python Trailer Maker (and for a shell).

use std::path::{Path, PathBuf};

use capcraft_trailer::beats::{self, BeatMap};
use capcraft_trailer::error::{Result, TrailerError};
use capcraft_trailer::mix::{self, MixOptions};
use capcraft_trailer::schedule::{self, Options, Style};
use capcraft_trailer::sfx::{Bank, RATE};
use capcraft_trailer::wav;
use clap::{Parser, Subcommand};

#[derive(Parser)]
#[command(
    name = "trailer-engine",
    version,
    about = "Beats, three-act schedule, sound effects and score for cinematic trailers"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Finds the hits, tempo, beat grid and drop of a WAV file.
    Beats {
        /// The audio.
        wav: PathBuf,
        /// Where to write the JSON (stdout when left out).
        #[arg(short, long)]
        out: Option<PathBuf>,
    },
    /// A made-up beat grid, for a trailer with no music.
    Grid {
        /// Beats per minute.
        #[arg(long, default_value_t = 120.0)]
        bpm: f64,
        /// Seconds.
        #[arg(long)]
        duration: f64,
        /// Where the first beat is.
        #[arg(long, default_value_t = 0.0)]
        offset: f64,
        /// Where to write the JSON.
        #[arg(short, long)]
        out: Option<PathBuf>,
    },
    /// Lays out the three-act schedule.
    Schedule {
        /// Seconds.
        #[arg(long, default_value_t = 60.0)]
        target: f64,
        /// shonen, suspense or epic.
        #[arg(long, default_value = "epic")]
        style: String,
        /// Text cards, 0 to 3.
        #[arg(long, default_value_t = 3)]
        cards: usize,
        /// Leave out the scene after the title.
        #[arg(long)]
        no_stinger: bool,
        /// The beat map JSON from `beats` or `grid`.
        #[arg(long)]
        beats: Option<PathBuf>,
        /// Without a beat map: a made-up grid at this tempo.
        #[arg(long, default_value_t = 120.0)]
        bpm: f64,
        /// Where to write the JSON.
        #[arg(short, long)]
        out: Option<PathBuf>,
    },
    /// Writes boom.wav, riser.wav, whoosh.wav and hit.wav to a folder.
    Sfx {
        /// The folder.
        dir: PathBuf,
    },
    /// Renders the score (music, ducking, silence, effects) to a stereo WAV.
    Mix {
        /// The schedule JSON.
        #[arg(long)]
        schedule: PathBuf,
        /// A JSON list of [start, end] seconds where somebody speaks.
        #[arg(long)]
        duck: Option<PathBuf>,
        /// The music (WAV). A bed is made when left out.
        #[arg(long)]
        music: Option<PathBuf>,
        /// A folder of boom/riser/whoosh/hit WAVs that replace the made ones.
        #[arg(long)]
        sfx: Option<PathBuf>,
        /// Effects: 0 none, 1 the usual, more for louder.
        #[arg(long, default_value_t = 1.0)]
        intensity: f32,
        /// The music's level.
        #[arg(long, default_value_t = 0.8)]
        music_vol: f32,
        /// The output WAV.
        #[arg(short, long)]
        out: PathBuf,
    },
}

fn emit<T: serde::Serialize>(value: &T, out: Option<&Path>) -> Result<()> {
    let text = serde_json::to_string(value)?;
    match out {
        Some(path) => std::fs::write(path, text)?,
        None => println!("{text}"),
    }
    Ok(())
}

fn run(cli: Cli) -> Result<()> {
    match cli.command {
        Command::Beats { wav: path, out } => {
            let audio = wav::read(&path)?;
            emit(&beats::analyze(&audio.mono(), audio.rate), out.as_deref())
        }
        Command::Grid {
            bpm,
            duration,
            offset,
            out,
        } => emit(&BeatMap::synthetic(bpm, duration, offset), out.as_deref()),
        Command::Schedule {
            target,
            style,
            cards,
            no_stinger,
            beats: map,
            bpm,
            out,
        } => {
            let style = Style::parse(&style)?;
            let map: BeatMap = match map {
                Some(path) => serde_json::from_slice(&std::fs::read(path)?)?,
                None => BeatMap::synthetic(bpm, target + 5.0, 0.0),
            };
            emit(
                &schedule::build(
                    &Options {
                        target,
                        style,
                        cards,
                        stinger: !no_stinger,
                    },
                    &map,
                ),
                out.as_deref(),
            )
        }
        Command::Sfx { dir } => {
            Bank::synth().write(&dir)?;
            println!("{}", dir.display());
            Ok(())
        }
        Command::Mix {
            schedule: path,
            duck,
            music,
            sfx,
            intensity,
            music_vol,
            out,
        } => {
            let schedule: schedule::Schedule = serde_json::from_slice(&std::fs::read(path)?)?;
            let duck: Vec<(f64, f64)> = match duck {
                Some(path) => serde_json::from_slice(&std::fs::read(path)?)?,
                None => Vec::new(),
            };
            let music = music.map(|p| wav::read(&p)).transpose()?;
            let bank = Bank::load(sfx.as_deref());
            let opts = MixOptions {
                intensity,
                music_vol,
                ..MixOptions::default()
            };
            let score = mix::render(&schedule, &duck, music.as_ref(), &bank, &opts);
            if score.is_empty() {
                return Err(TrailerError::Invalid("the schedule is empty".into()));
            }
            wav::write(&out, RATE, 2, &score)
        }
    }
}

fn main() {
    if let Err(error) = run(Cli::parse()) {
        eprintln!("trailer-engine: {error}");
        std::process::exit(1);
    }
}
