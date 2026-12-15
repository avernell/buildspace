# BUILD-006 — targeted confirmation

No engine patch. Reuse the exact BUILD-005 executable whose SHA-256 is recorded in the user's prior report. This separates protocol changes from binary changes. No root, mounts, global configuration, cache dropping or installation. The monitor observes filesystem-wide capacity, not per-process allocation. The host must be reasonably quiet for wall-overhead evaluation.

## Audit findings
- The first observed minimum is retained even when subsequent samples tie. A peak timestamp alone cannot show every time the same peak was observed. The prior six early peaks are not evidence of missed allocations; they also cannot be retroactively certified without the missing reference timestamps.
- BUILD-005 records the syscall's absolute monotonic bracket. It is comparable only within the same time namespace; it is not a wall-clock timestamp. A missing timestamp cannot be certified.
- The monitor reports successful attempts, not continuous coverage. Skipped deadlines and maximum observed gaps must be interpreted separately from `complete`. Different paths may alias a filesystem. A blocked syscall on remote/FUSE filesystems has no guaranteed timeout. Interactive terminal commands and descendants outliving the leader are outside scope. No new Rust functionality is introduced by this package.

## Protocol
The worker measures available bytes before allocation; clocks the start and successful return of posix_fallocate; verifies allocated blocks with fstat and available bytes with statvfs; waits; checks available bytes again; then closes/unlinks the file. One 16 MiB temporary file at a time. The independent reference is valid when st_blocks accounts for at least 16 MiB and before/after/recovery differences satisfy the pre-existing 10% tolerance. This is not isolation from concurrent storage changes. 

For each valid reference and >=90% observed amplitude, report three nested criteria separately:
- verified_dwell: entire peak syscall bracket lies in the original independently checked dwell window (strict gate, unchanged in substance).
- allocated_dwell: bracket lies after successful allocation and before release begins.
- allocation_event: bracket lies within allocation start through release start; supplementary metric, not the strict gate.

Run 30 trials each for 50 and 100 ms at 10 ms nominal interval, separately on the primary filesystem and /dev/shm if writable tmpfs with sufficient memory/space. Do not interpret tmpfs as a disk-backed FS or claim Btrfs/XFS coverage. Skips are explicit. Require 30 valid reference trials and at least 29 strict certifications per duration to meet the original empirical 95% threshold; not a population guarantee. Do not pool filesystems or substitute the broader metrics. No silent exclusion of invalid references. No claim of exact attribution.

CPU: 12 balanced randomized pairs, calibrated fixed PBKDF2 workload targeting 10–14 seconds, matching digest required. Record monitor CPU, child CPU, busy percentage, order effects, paired wall ratios, descriptive bootstrap interval. For reference acceptance: all 12 direct runs >=10s, monitor median <1% of one core, paired median <=2%, bootstrap upper endpoint <=2% as a conservative additional confidence check (not a formal confidence guarantee under system activity). Otherwise report uncertainty; do not claim acceleration from negative ratios. This is still a synthetic CPU workload, not a representative compilation benchmark.

## Run

```
python3 validate.py /path/to/buildspace /path/to/new-results.json
```

`--quick` is plumbing only, `--skip-cpu` runs only allocation checks, neither is a full validation. Main directory defaults to home, use `--directory` to choose another writable local filesystem. Output is exclusively created; absolute paths are replaced with view labels. Check results before sharing. Ctrl-C normally cleans temporary directories; a forced kill may leave temporary files until manually removed. No CPU-affinity or priority changes are made.

## Validation performed here
Nine classifier unit tests pass; Python syntax check passes. The actual reference worker, run as nobody on /tmp (OverlayFS) and /dev/shm (tmpfs), allocates 16777216 bytes and observes a 16777216-byte available-capacity drop, followed by exact recovery and file deletion. Full campaign with the Rust binary has not been executed here. The Rust compiler remains unavailable in this environment. The earlier benchmark results remain unmodified.
