# BuildSpace — BUILD-001 engineering specification

Status: proposed implementation contract, not a released product. Linux x86_64 first; Rust stable. No user-facing name, repository, or license committed yet. No claim of independent adoption or specialized competitor superiority.

## 1. Scope and non-goals

Run one explicitly supplied command and observe available capacity of selected filesystem views over its lifetime. A view is a selected directory opened before launch and held by a descriptor. All values are filesystem-wide observations, not allocations attributable to the command, its descendants, or a particular file. Background workloads, filesystem quotas, metadata, caching, delayed allocation, compression, CoW, and concurrent frees can change results. Observed peaks are lower bounds on the maximum of the defined sampled quantity over the observation window, not exact continuous peaks or bounds on the command's own disk needs. No inotify, recursive scan, per-process attribution, daemon, telemetry, auto-remediation, root privileges, mount changes, or automatic filesystem discovery in v0.1. No guarantee for network/FUSE filesystems; local filesystems only in initial validation. Commands may themselves write or change the system: the monitor is observational, not a sandbox.

## 2. CLI and execution contract

```
buildspace [--path DIR ...] [--interval-ms N] [--json] [--report NEW_FILE] -- PROGRAM [ARG ...]
```

Default path is the starting working directory; explicit paths replace that default. Accept 1–16 paths, nonempty directory paths, interval integer 1–60000 ms (default 10), with no claim that every requested interval is achievable. Reject missing command or delimiter, repeated single-value options, invalid interval, non-directory/inaccessible targets, or missing baseline before launching the command. Support `--help` and `--version` alone. Keep argv as OsString; no shell, no environment capture, no raw argv in report by default. Child inherits cwd, environment, stdout and stderr. Non-interactive workload runner: piped/file stdin inherited, terminal stdin mapped to /dev/null; full interactive TTY/job control is out of scope and documented. No automatic retries. Default report to stderr after child ends; JSON users should select --report for a clean machine-readable stream, since child stderr shares default output. Report file opened before launch with create_new and 0600 (subject to stricter umask), never overwrite, no report bytes written until completion. An early failure may leave an empty newly-created file; document this. A failure writing report is a monitor error. Do not launch a command if the report target cannot be created. No report file path is printed in JSON unless requested; selected paths are local metadata and should be reviewed before sharing. Non-UTF8 path encoding must be explicit (e.g. lossy label plus byte-safe representation or reject before launch); v0.1 chooses reject non-UTF8 observation paths before spawn, but preserves non-UTF8 child arguments.

## 3. Measurements and formulas

Open directories with O_DIRECTORY|O_CLOEXEC (read-only directory descriptor) and use fstatvfs per view. f_frsize is the accounting unit; use f_bavail, not f_bfree, for available capacity as reported to unprivileged users. Record f_bfree separately only if needed for future diagnostics, not as the primary measure. Use checked conversion/multiplication into u64; reject zero f_frsize and invalid overflow, don't invent zero capacity. Compute signed differences in i128 and serialize exact integers. Never sum views: two directories may expose the same storage or different quota views; even identical device IDs do not establish independent capacity. Preserve per-view measurements and explain aliasing. The descriptor fixes the initial object/mount; remounts, namespace changes, or replacement of the path name are not followed. No automatic detection of mount identity changes is promised. Record filesystem type if available only as optional context. fstatvfs can block; no hard runtime bound is promised for a blocked syscall, hence remote/unresponsive mounts are unsupported initially.

For each path:
- A0: successful baseline bytes available immediately before command spawn.
- Ai: successful periodic observations, including the final attempt after child exit is observed/reaped.
- Amin: minimum of baseline and all successful observations, even for partial data.
- Af: final attempt value, null if failed. Never substitute last successful sample for final.
- peak_available_drop_bytes = A0 - Amin (>=0).
- final_available_drop_bytes = A0 - Af (signed; negative means more available space).
- available_rebound_from_min_bytes = Af - Amin (>=0); null if no valid final. This is the net recovery from the observed minimum, not proof of temporary allocations or deallocation by the child.
- minimum_available_bytes = Amin.
- peak timestamp = first observation of minimum, monotonic offset from monitor start, not a wall-clock time.

Never label the peak as exact allocated disk space. A command may fill storage and free it before the next observation; net concurrent changes can hide or exaggerate it. All values include the monitor and unrelated processes to the extent they affect the sampled view. Baselines and finals for multiple views are sequential, not atomic. No inode-space or quota-specific guarantee in v0.1.

## 4. Timing and memory

Use monotonic Instant, record per-observation start/end; representative time is midpoint with uncertainty up to syscall duration. Record initial baseline and final observation, not included in periodic missed-deadline counts; include them in extrema. Set absolute periodic deadlines relative to post-spawn epoch, skip elapsed deadlines rather than burst/catch-up. Capture actual per-view max gap between successful observations (including baseline/final) and max query duration, attempted/valid/failed sample counts, skipped deadlines. Document minimum two endpoint observations if command exits before first period. No claim that every short peak is detected. An error in periodic observation marks coverage partial but does not kill the child; continue best-effort. On completion stop periodic scheduling, serialize final sweep, then produce report. O(number of paths) aggregation memory; no unbounded per-sample history. Bound stored error diagnostics to first/last per path plus count. Report duration as spawn-to-reap observed wall time (includes wrapper observation/wait latency), not exact process CPU time. Optionally track monitor CPU using process CPU clock only; do not include child CPU. No printing while sampling.

## 5. Child lifecycle and error semantics

Spawn with std::process::Command directly. Use a separate child process group for noninteractive commands, forward SIGINT/SIGTERM/SIGHUP to that group while live (synchronize forwarding and reaping to avoid stale PID/PGID; test with process descendants). Minimal signal handler, no allocation/locking/I/O in handler; use safe signal integration or a narrowly reviewed libc boundary. Reap child exactly once; no polling busy loop, no detached child on ordinary errors. A child can escape its process group, daemonize or outlive the leader: explicitly unsupported, no guarantee of cleanup or observation of descendants after leader exit. Do not signal a group after leader reaped. Terminal job control, SIGTSTP/SIGCONT and interactive input are out of scope; no promise of transparent TTY semantics. SIGKILL or monitor crash cannot guarantee cleanup. Keep child nonzero status (1–255) or conventional 128+signal on signaled termination, even if monitor partial. Launch failure 127 if program not found, 126 for other exec/permission failure, wrapper misuse/preflight error 125; if child succeeded but monitor/report incomplete return 125. Record distinct child status and monitor status so exit-code collisions are not mistaken for identity. `--help`/`--version` success 0. A successful child with valid full report returns 0. Report output failures may prevent emitting JSON; emit best-effort stderr diagnostic, never overwrite child failure status. Test failure modes before release.

## 6. Structured report v1 (proposed)

Top-level fields: schema_version (1), scope ("filesystem_view"), monitor_status ("complete" or "partial"), requested_interval_ms, command_duration_ns (u64), child {kind: "exited"/"signaled", code: integer|null, signal: integer|null}, views [ordered objects]. Each view: path (string), baseline_available_bytes, minimum_available_bytes, final_available_bytes (nullable), peak_available_drop_bytes, final_available_drop_bytes (nullable signed), available_rebound_from_min_bytes (nullable), peak_offset_ns, periodic_attempts, periodic_failures, skipped_deadlines, max_success_gap_ns, max_query_duration_ns, coverage ("complete"/"partial"), error_count. Preflight/launch errors may emit stderr-only error before a report exists. No environment, PID, full argv, hostname, username, or journal content by default. Complete means all attempts succeeded, not continuous coverage. JSON integer bytes and nanoseconds are exact on the wire; clients with IEEE-754 number limits should use integer-preserving parsers for very large filesystems. Version schema changes explicitly. Text and JSON use the same summary struct; every report prominently states filesystem-wide scope and sampled nature, warns if partial or aliases possible, and shows min available, signed final drop, peak observed drop, timing gaps and child status. No filesystem-wide sums.

## 7. Rust module boundaries

- cli: pure argument parsing, validation and help.
- fs: directory handle ownership, checked Linux fstatvfs FFI, raw samples; keep unsafe localized to narrow audited boundary.
- scheduler: monotonic absolute deadlines, skip accounting and test clock abstraction.
- aggregate: pure streaming min/final/time/error arithmetic, independent of syscall and process.
- runner: child spawn, lifecycle, signal/reap contract, coordination with sampler.
- report: stable JSON and text serialization, output policy.
- main: orchestration only.

Prefer stable Rust standard library and narrowly scoped audited crates (libc for system calls, serde/serde_json if justified, signal handling crate if necessary). No manually guessed C ABI struct. Pin Cargo.lock for binaries; declare MSRV after verifying actual dependencies. No additional installed runtime packages intended beyond compatible Linux C runtime; glibc baseline/static distribution to be tested separately, not promised. Cargo dependencies are not the same as runtime packages. No network requirement at runtime. No repository created at BUILD-001.

## 8. Validation gates (before public release)

A. Pure unit tests: exact bytes incl. reserved blocks, invalid size/overflow, signed final delta, tie timestamp, missing final, partial sample, zero-length command, skipped deadline arithmetic, multi-view no sum, report parity. Test vectors included. Fuzz/parser/property tests for invalid argv and aggregate invariants.

B. Linux integration as normal user: success, child nonzero, missing binary, no shell injection, unusual arguments, stdout/stderr preserved, stdin pipe, report existing path refusal, invalid path before command, signal to wrapper/child, descendant in group, no orphan under supported shutdown, slow/failed sample injection, short command, no runaway memory. Use a controlled small allocation (e.g. 16 MiB posix_fallocate), verify actual capacity changes independently and cleanup in disposable directories. Exercise both shared filesystem interference and alias paths; never assert attribution. Test installed/release binary, not merely an equivalent build.

C. Performance: 10 ms, one local filesystem view, >=10 randomized paired trials of >=10 s under a steady controlled workload. Measure monitor-only user+system CPU relative to one logical CPU, excluding child, compare to 1% median target; record p95/worst and actual gap distribution. Separate command wall time paired with no monitor; target median overhead <=2% on workloads >=1 s; report variation and confidence, no claims if noisy. Run also with 2 and 4 views; no extrapolated 1% guarantee. Controlled pulses of 20/50/100 ms, randomized phase, >=30 each at 10 ms; goal >=95% for 50 ms and longer (detection defined as >=90% of verified drop with observation midpoint in dwell interval); report 20 ms as exploratory, not guarantee. Include slower 50 ms setting. No forced cache drops or root.

D. Filesystem coverage: overlayfs plus actual ext4 and Btrfs or XFS where available, ordinary user, report exact environment. Validate quota/reserved-block semantics as limitations. Avoid destructive mounts on the development host; use isolated CI/disposable VM if necessary. No production support claim for untested filesystems. Compare against a fair specialized competitor if practical (Green Metrics Tool statvfs provider or equivalent); if not, say unbenchmarked, do not claim faster. Product gate: simple standalone UX, real use case, at least one external feedback attempt after release readiness; no claim of users until confirmed. Set a finite budget: BUILD-002 through BUILD-005 for core/CLI, integration, performance/compatibility, release decision; stop or revise if gates fail, not endless polishing. AUR publication remains separate and suspended.

## References and provenance

- Linux statvfs/fstatvfs API: https://man7.org/linux/man-pages/man3/statvfs.3.html
- Rust Child lifecycle: https://doc.rust-lang.org/std/process/struct.Child.html
- Rust Unix ExitStatusExt: https://doc.rust-lang.org/std/os/unix/process/trait.ExitStatusExt.html
- EXP-008 archived results: 3 trials per method/interval, Python prototype direct statvfs vs GNU df subprocesses; at 10 ms 10.05 vs 257.795 ms median CPU over ~1.45 s, not a Rust engine result. OverlayFS only, no specialized competitor measured. The <=1% CPU and other targets above are unverified acceptance goals.
