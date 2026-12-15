use serde::Serialize;
#[derive(Clone, Copy, Debug)]
pub struct Sample { pub bytes: u64, pub offset_ns: u64, pub query_ns: u64, pub monotonic_window_ns: Option<[u64;2]> }
#[derive(Debug, Serialize)]
pub struct ViewReport {
    pub path: String,
    pub baseline_available_bytes: u64,
    pub minimum_available_bytes: u64,
    pub final_available_bytes: Option<u64>,
    pub peak_available_drop_bytes: u64,
    pub final_available_drop_bytes: Option<i128>,
    pub available_rebound_from_min_bytes: Option<u64>,
    pub peak_offset_ns: u64,
    pub peak_monotonic_window_ns: Option<[u64;2]>,
    pub periodic_attempts: u64,
    pub periodic_failures: u64,
    pub skipped_deadlines: u64,
    pub max_success_gap_ns: u64,
    pub max_query_duration_ns: u64,
    pub coverage: &'static str,
    pub error_count: u64,
    pub first_error: Option<String>,
    pub last_error: Option<String>,
}
pub struct Aggregate {
    path: String, baseline: u64, minimum: u64, peak_offset: u64, peak_window: Option<[u64;2]>,
    last_success: u64, max_gap: u64, max_query: u64,
    attempts: u64, failures: u64, errors: u64,
    first_error: Option<String>, last_error: Option<String>,
    final_value: Option<u64>,
}
impl Aggregate {
    pub fn new(path: String, b: Sample) -> Self {
        Self { path, baseline:b.bytes, minimum:b.bytes, peak_offset:b.offset_ns,peak_window:b.monotonic_window_ns,
            last_success:b.offset_ns, max_gap:0,max_query:b.query_ns,attempts:0,failures:0,
            errors:0,first_error:None,last_error:None,final_value:None }
    }
    fn observe(&mut self, s: Sample) {
        self.max_gap=self.max_gap.max(s.offset_ns.saturating_sub(self.last_success));
        self.last_success=s.offset_ns;
        self.max_query=self.max_query.max(s.query_ns);
        if s.bytes < self.minimum { self.minimum=s.bytes; self.peak_offset=s.offset_ns; self.peak_window=s.monotonic_window_ns; }
    }
    fn error(&mut self, error: String, query_ns: u64) {
        self.errors=self.errors.saturating_add(1);
        self.max_query=self.max_query.max(query_ns);
        let bounded: String = error.chars().take(256).collect();
        if self.first_error.is_none() { self.first_error=Some(bounded.clone()); }
        self.last_error=Some(bounded);
    }
    pub fn periodic(&mut self, s: Result<Sample,(String,u64)>) {
        self.attempts=self.attempts.saturating_add(1);
        match s { Ok(s)=>self.observe(s), Err((e,q))=>{ self.failures=self.failures.saturating_add(1); self.error(e,q); } }
    }
    pub fn finish(mut self, s: Result<Sample,(String,u64)>, skipped: u64) -> ViewReport {
        match s { Ok(s)=>{self.final_value=Some(s.bytes); self.observe(s);}, Err((e,q))=>self.error(e,q) }
        ViewReport {path:self.path,baseline_available_bytes:self.baseline,minimum_available_bytes:self.minimum,
            final_available_bytes:self.final_value,peak_available_drop_bytes:self.baseline-self.minimum,
            final_available_drop_bytes:self.final_value.map(|f|i128::from(self.baseline)-i128::from(f)),
            available_rebound_from_min_bytes:self.final_value.map(|f|f-self.minimum),peak_offset_ns:self.peak_offset,peak_monotonic_window_ns:self.peak_window,
            periodic_attempts:self.attempts,periodic_failures:self.failures,skipped_deadlines:skipped,
            max_success_gap_ns:self.max_gap,max_query_duration_ns:self.max_query,
            coverage:if self.errors==0 {"complete"}else{"partial"},error_count:self.errors,
            first_error:self.first_error,last_error:self.last_error}
    }
}
