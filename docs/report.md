# Report schema 1

All sizes are integer bytes; times are integer nanoseconds except the requested
interval in milliseconds. Use an integer-preserving JSON parser if needed.

Top level: `schema_version`, `scope` (`filesystem_view`), `monitor_status`,
`requested_interval_ms`, `command_duration_ns`, `child` (`kind`, `code`,
`signal`), ordered `views`, `monitor_cpu_ns`, `monitor_error`, `notes`.
Duration is observed spawn-to-reap wall time, not child CPU time. Monitor CPU
is process CPU time measured internally, excluding child CPU; it does not
include every startup/reporting operation.

Each view contains its path, `baseline_available_bytes`,
`minimum_available_bytes`, `final_available_bytes`,
`peak_available_drop_bytes`, `final_available_drop_bytes`,
`available_rebound_from_min_bytes`, `peak_offset_ns`,
`peak_monotonic_window_ns`, `periodic_attempts`, `periodic_failures`,
`skipped_deadlines`, `max_success_gap_ns`, `max_query_duration_ns`,
`coverage`, `error_count`, `first_error`, `last_error`.

Peak offset is relative to monitor start; the absolute monotonic window brackets
the syscall that observed the first minimum (ties retain the first observation).
The window is nullable if the clock cannot be read; comparable only within the
same monotonic time namespace, never a UTC timestamp. A failed final observation
leaves final and rebound quantities null. Baselines/finals are sequential, not
atomic across views. Reports can contain local path names: review before sharing.
