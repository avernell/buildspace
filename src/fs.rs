use crate::aggregate::Sample;
use std::{fs::{File,OpenOptions},io,mem::MaybeUninit,os::unix::{fs::OpenOptionsExt,io::AsRawFd},path::Path,time::Instant};

pub fn ns(start: Instant, end: Instant) -> u64 {
    end.saturating_duration_since(start).as_nanos().min(u128::from(u64::MAX)) as u64
}
pub fn available_bytes(blocks: u64, unit: u64) -> io::Result<u64> {
    if unit==0 { return Err(io::Error::new(io::ErrorKind::InvalidData,"zero f_frsize")); }
    blocks.checked_mul(unit).ok_or_else(||io::Error::new(io::ErrorKind::InvalidData,"capacity overflow"))
}
// Absolute monotonic timestamps allow cross-process comparison on Linux
// within the same time namespace. Failure leaves the timestamp unavailable.
fn monotonic_ns() -> Option<u64> {
    let mut raw = MaybeUninit::<libc::timespec>::uninit();
    if unsafe { libc::clock_gettime(libc::CLOCK_MONOTONIC, raw.as_mut_ptr()) } != 0 { return None; }
    let raw = unsafe { raw.assume_init() };
    let nanos = u64::try_from(raw.tv_nsec).ok()?;
    if nanos >= 1_000_000_000 { return None; }
    u64::try_from(raw.tv_sec).ok()?.checked_mul(1_000_000_000)?.checked_add(nanos)
}
pub struct View { pub path: String, file: File }
impl View {
    pub fn open(p:&Path)->io::Result<Self> {
        let path=p.to_str().ok_or_else(||io::Error::new(io::ErrorKind::InvalidInput,"non-UTF8 observation path"))?.to_owned();
        let file=OpenOptions::new().read(true).custom_flags(libc::O_DIRECTORY|libc::O_CLOEXEC).open(p)?;
        Ok(Self{path,file})
    }
    pub fn sample(&self, origin:Instant)->Result<Sample,(String,u64)> {
        let start=Instant::now();
        let mut raw=MaybeUninit::<libc::statvfs>::uninit();
        // SAFETY: a live directory descriptor and writable correctly typed storage.
        let mono_start = monotonic_ns();
        let rc=unsafe{libc::fstatvfs(self.file.as_raw_fd(),raw.as_mut_ptr())};
        let err=if rc!=0 {Some(io::Error::last_os_error())}else{None};
        let mono_end = monotonic_ns();
        let end=Instant::now(); let duration=ns(start,end);
        if let Some(e)=err {return Err((e.to_string(),duration));}
        // SAFETY: fstatvfs returned success.
        let raw=unsafe{raw.assume_init()};
        let bytes=available_bytes(raw.f_bavail as u64,raw.f_frsize as u64).map_err(|e|(e.to_string(),duration))?;
        let window = mono_start.zip(mono_end).and_then(|(a,b)| if a <= b { Some([a,b]) } else { None });
        Ok(Sample{bytes,offset_ns:ns(origin,start).saturating_add(duration/2),query_ns:duration,monotonic_window_ns:window})
    }
}
