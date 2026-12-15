#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]]
[[ -f Cargo.lock && ! -e dist ]]
cargo build --locked --release
version=$(target/release/buildspace --version)
version=${version#buildspace }
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+([-][a-zA-Z0-9.]+)?$ ]]
name="buildspace-$version-linux-x86_64"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/$name"
install -m 755 target/release/buildspace "$work/$name/buildspace"
install -m 644 README.md LICENSE "$work/$name/"
mkdir "$work/$name/docs" "$work/$name/benchmarks"
install -m 644 docs/*.md "$work/$name/docs/"
install -m 644 benchmarks/README.md benchmarks/*.py benchmarks/*.json "$work/$name/benchmarks/"
python3 scripts/dependency_notices.py "$work/$name/third-party"
mkdir dist
# Deterministic archive metadata, not a claim of bit-identical compilation.
TZ=UTC tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$work" -cf - "$name" | gzip -n > "dist/$name.tar.gz"
(cd dist && sha256sum "$name.tar.gz" > SHA256SUMS)
