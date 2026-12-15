# Validation evidence — engineering candidate

Historical executable: `buildspace 0.1.0-dev.1`, SHA-256
`66f97e054b8702270536676ceeb8157e0ec2114f7646630bf5758c95c0657184`.
Native Linux x86-64, 2 logical CPUs, ext4 and tmpfs. Raw historical results are
included in `benchmarks/`. The staged candidate was subsequently built on
Arch Linux with the original lockfile: 8 Rust tests and 14 integration scenarios
passed, and the local binary archive checksum was verified. This local
validation does not establish Ubuntu compatibility or performance of the new
archive.

| Observation | Result |
| --- | --- |
| BUILD-005 integration | 14 pass, 0 fail, 0 skip |
| BUILD-006 ext4, 50 ms | 30/30 strict verified observations |
| BUILD-006 ext4, 100 ms | 30/30 strict verified observations |
| BUILD-006 tmpfs, 50 ms | 30/30 strict verified observations |
| BUILD-006 tmpfs, 100 ms | 30/30 strict verified observations |
| BUILD-006 CPU workload, monitor median | 0.3696% of one logical CPU |
| BUILD-006 CPU workload, monitor maximum | 0.4079% |
| Paired wall overhead, median | -2.3244% |
| Descriptive bootstrap median interval | -15.50% to +3.61% |

Each pulse was a controlled 16 MiB allocation at nominal 10 ms sampling. Strict
certification required sufficient amplitude and the whole observed peak syscall
window inside the independently verified allocation dwell. Results are finite
sample observations, not a guarantee of 95% population detection or perfect
measurement. tmpfs is memory-backed. Other local filesystems are unvalidated.

The host was busy (median system utilization ~97% during CPU trials). Paired
wall ratios ranged from -32.28% to +58.54%; **the 2% wall-overhead target is not
demonstrated**. Negative ratios do not demonstrate acceleration. CPU consumption
is measured by the monitor, not total system impact. Earlier Python-prototype
comparisons with repeated GNU df subprocesses are not performance claims for the
Rust binary or comparisons with specialized profilers.

Reproduction: `benchmarks/validate.py` intentionally checks the exact historical
binary hash for full runs. `--quick` is a plumbing check for a different binary,
not a performance benchmark. See `benchmarks/README.md`. Public CI only runs
functional tests and package smoke checks; it is not a controlled benchmark.


## Remote candidate validation

GitHub Actions validation #2 completed successfully on Ubuntu
22.04 and 24.04: 8 Rust tests, 9 Python protocol tests,
14 integration scenarios and package smoke checks per environment.

These functional checks do not extend the historical benchmark
claims to the distribution binary.
