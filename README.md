# BuildSpace

Observe peak filesystem space pressure while a command runs.

**Release candidate preparation — not yet released.** Linux, x86-64 first.

BuildSpace wraps a noninteractive command and periodically samples the available
capacity of selected filesystem views using `fstatvfs`. It reports the lowest
observed capacity, its change from baseline, the final change, and sampling gaps.
No root, daemon, recursive directory scanning, or runtime network access.

## Quick start

Build from a source checkout containing the validated `Cargo.lock`:

```sh
cargo build --locked --release
./target/release/buildspace -- cargo build --release
./target/release/buildspace --path . --path /tmp -- make -j2
./target/release/buildspace --json --report build-report.json -- make
```

`--report` requires a new file; existing destinations are never overwritten.
Without it, reports share stderr with the wrapped command. A failed preflight
or launch may leave an empty newly created report. Child arguments are passed
without invoking a shell. Terminal stdin is replaced with `/dev/null`;
piped/file stdin is inherited. The wrapper is not a sandbox.

## What it measures

- Available bytes: `f_bavail * f_frsize` (available to unprivileged users).
- Observed peak drop: baseline minus minimum observed available bytes.
- Final drop: baseline minus final available bytes; can be negative.
- Rebound: final minus observed minimum, not proof of temporary allocation.
- Default sampling interval 10 ms, configurable from 1 to 60,000 ms; up to
  16 directory paths. Paths may refer to the same filesystem; never sum views.

Measurements are **filesystem-wide, not per-command attribution**. Other
processes, delayed allocation, quotas and filesystem behavior can affect them.
Peaks between samples can be missed. `complete` means attempted observations
succeeded, not continuous observation or zero skipped deadlines. See
[report contract](docs/report.md) and [benchmark evidence](docs/validation.md).

## Exit status

Child nonzero exits are preserved, including on report failure. Signals are
represented as 128 + signal. Wrapper failures use 125, launch failures 126 or
127. These values can overlap child exits; inspect JSON for distinct status
when available. Interactive job control, remote/unresponsive mounts, children
escaping the process group or outliving the leader, and cleanup after forced
termination of the wrapper are not supported.

## Verification

```sh
cargo test --locked
cargo build --locked --release
python3 tests/smoke.py target/release/buildspace
python3 tests/integration.py target/release/buildspace /tmp/buildspace-new-report.json
```

Choose a fresh report filename. CI is prepared, not yet executed. The historical
benchmark is not a binary compatibility or performance guarantee.

Proposed license: Apache-2.0 (pending publication approval). Binary archives include dependency license inventories and upstream notices; review these before distribution. No published
binary, crates.io package, or AUR package is claimed.
