// SPDX-License-Identifier: AGPL-3.0-or-later
// SPDX-FileCopyrightText: 2026 CapCraft contributors

//! WAV files in and out: PCM 8/16/24/32-bit and 32-bit float in, 16-bit PCM
//! out. The tool hands the engine audio decoded by FFmpeg, so nothing fancier
//! is needed.

use std::path::Path;

use crate::error::{Result, TrailerError};

/// Decoded audio: interleaved samples in -1..1.
#[derive(Debug, Clone, Default)]
pub struct Audio {
    /// Samples per second.
    pub rate: u32,
    /// Interleaved channels.
    pub channels: usize,
    /// The samples, `channels` per frame.
    pub data: Vec<f32>,
}

impl Audio {
    /// Frames (samples per channel).
    pub fn frames(&self) -> usize {
        self.data.len() / self.channels.max(1)
    }

    /// Seconds long.
    pub fn seconds(&self) -> f64 {
        self.frames() as f64 / f64::from(self.rate.max(1))
    }

    /// The channels averaged to one.
    pub fn mono(&self) -> Vec<f32> {
        let c = self.channels.max(1);
        self.data
            .chunks_exact(c)
            .map(|f| f.iter().sum::<f32>() / c as f32)
            .collect()
    }

    /// Stereo at `rate`, by linear interpolation. Mono is copied to both sides.
    pub fn to_stereo(&self, rate: u32) -> Vec<f32> {
        let c = self.channels.max(1);
        let frames = self.frames();
        if frames == 0 {
            return Vec::new();
        }
        let pick = |frame: usize, side: usize| -> f32 {
            let ch = if c == 1 { 0 } else { side.min(c - 1) };
            self.data[frame.min(frames - 1) * c + ch]
        };
        let out_frames = (frames as f64 * f64::from(rate) / f64::from(self.rate)).round() as usize;
        let mut out = Vec::with_capacity(out_frames * 2);
        for i in 0..out_frames {
            let pos = i as f64 * f64::from(self.rate) / f64::from(rate);
            let (a, frac) = (pos.floor() as usize, (pos - pos.floor()) as f32);
            for side in 0..2 {
                out.push(pick(a, side) * (1.0 - frac) + pick(a + 1, side) * frac);
            }
        }
        out
    }
}

fn u16le(b: &[u8], at: usize) -> u16 {
    u16::from_le_bytes([b[at], b[at + 1]])
}

fn u32le(b: &[u8], at: usize) -> u32 {
    u32::from_le_bytes([b[at], b[at + 1], b[at + 2], b[at + 3]])
}

/// Reads a WAV file.
pub fn read(path: &Path) -> Result<Audio> {
    let bytes = std::fs::read(path)?;
    if bytes.len() < 12 || &bytes[0..4] != b"RIFF" || &bytes[8..12] != b"WAVE" {
        return Err(TrailerError::Wav(format!(
            "{} is not a WAV file",
            path.display()
        )));
    }
    let (mut at, mut fmt, mut data) = (12usize, None, None);
    while at + 8 <= bytes.len() {
        let id = &bytes[at..at + 4];
        let size = u32le(&bytes, at + 4) as usize;
        let body = at + 8;
        let end = body.saturating_add(size).min(bytes.len());
        match id {
            b"fmt " if end - body >= 16 => {
                let mut tag = u16le(&bytes, body);
                if tag == 0xFFFE && end - body >= 26 {
                    tag = u16le(&bytes, body + 24);
                }
                fmt = Some((
                    tag,
                    u16le(&bytes, body + 2) as usize,
                    u32le(&bytes, body + 4),
                    u16le(&bytes, body + 14) as usize,
                ));
            }
            b"data" => {
                data = Some((body, end));
                break;
            }
            _ => {}
        }
        at = body.saturating_add(size).saturating_add(size & 1);
    }
    let (tag, channels, rate, bits) =
        fmt.ok_or_else(|| TrailerError::Wav("no fmt chunk".into()))?;
    let (from, to) = data.ok_or_else(|| TrailerError::Wav("no data chunk".into()))?;
    if channels == 0 || rate == 0 {
        return Err(TrailerError::Wav("empty format".into()));
    }
    let raw = &bytes[from..to];
    let samples: Vec<f32> = match (tag, bits) {
        (1, 8) => raw
            .iter()
            .map(|&b| (f32::from(b) - 128.0) / 128.0)
            .collect(),
        (1, 16) => raw
            .chunks_exact(2)
            .map(|c| f32::from(i16::from_le_bytes([c[0], c[1]])) / 32768.0)
            .collect(),
        (1, 24) => raw
            .chunks_exact(3)
            .map(|c| (i32::from_le_bytes([0, c[0], c[1], c[2]]) >> 8) as f32 / 8_388_608.0)
            .collect(),
        (1, 32) => raw
            .chunks_exact(4)
            .map(|c| i32::from_le_bytes([c[0], c[1], c[2], c[3]]) as f32 / 2_147_483_648.0)
            .collect(),
        (3, 32) => raw
            .chunks_exact(4)
            .map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]]))
            .collect(),
        _ => {
            return Err(TrailerError::Wav(format!(
                "unsupported format {tag} / {bits} bit"
            )));
        }
    };
    let whole = samples.len() / channels * channels;
    Ok(Audio {
        rate,
        channels,
        data: samples[..whole].to_vec(),
    })
}

/// Writes 16-bit PCM.
pub fn write(path: &Path, rate: u32, channels: usize, data: &[f32]) -> Result<()> {
    let bytes = (data.len() * 2) as u32;
    let mut out = Vec::with_capacity(44 + data.len() * 2);
    out.extend_from_slice(b"RIFF");
    out.extend_from_slice(&(36 + bytes).to_le_bytes());
    out.extend_from_slice(b"WAVEfmt ");
    out.extend_from_slice(&16u32.to_le_bytes());
    out.extend_from_slice(&1u16.to_le_bytes());
    out.extend_from_slice(&(channels as u16).to_le_bytes());
    out.extend_from_slice(&rate.to_le_bytes());
    out.extend_from_slice(&(rate * channels as u32 * 2).to_le_bytes());
    out.extend_from_slice(&((channels * 2) as u16).to_le_bytes());
    out.extend_from_slice(&16u16.to_le_bytes());
    out.extend_from_slice(b"data");
    out.extend_from_slice(&bytes.to_le_bytes());
    for &s in data {
        out.extend_from_slice(&((s.clamp(-1.0, 1.0) * 32767.0).round() as i16).to_le_bytes());
    }
    if let Some(dir) = path.parent().filter(|d| !d.as_os_str().is_empty()) {
        std::fs::create_dir_all(dir)?;
    }
    std::fs::write(path, out)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_written_file_reads_back() {
        let dir = std::env::temp_dir().join(format!("cct-wav-{}", std::process::id()));
        let path = dir.join("a.wav");
        let data: Vec<f32> = (0..2000).map(|i| (i as f32 * 0.05).sin() * 0.5).collect();
        write(&path, 22050, 2, &data).unwrap();
        let back = read(&path).unwrap();
        assert_eq!((back.rate, back.channels, back.frames()), (22050, 2, 1000));
        assert!(
            back.data
                .iter()
                .zip(&data)
                .all(|(a, b)| (a - b).abs() < 1e-3)
        );
        std::fs::remove_dir_all(dir).ok();
    }
}
