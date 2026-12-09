#!/usr/bin/env sh
# Compila o motor Rust (crate capcraft-trailer, do workspace do Upstu) e coloca o binário onde o Trailer Maker o encontra.
# Funciona no PC e no Termux (pkg install rust). Sem o binário, o Trailer Maker usa o fallback em Python.
set -e
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
if [ ! -f "$ROOT/src/Cargo.toml" ]; then echo "Rode dentro do repositório Upstu (trailer-maker/ ao lado de src/)." >&2; exit 1; fi
cd "$ROOT/src"
cargo build --release -p capcraft-trailer
mkdir -p "$ROOT/trailer-maker/trailer_maker/bin"
cp target/release/trailer-engine "$ROOT/trailer-maker/trailer_maker/bin/"
echo "Pronto: trailer_maker/bin/trailer-engine"
"$ROOT/trailer-maker/trailer_maker/bin/trailer-engine" --version
