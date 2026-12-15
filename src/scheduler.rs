/// Absolute periodic deadlines measured from the post-spawn epoch.
/// Once a sweep begins, all elapsed deadlines after its chosen slot are skipped.
pub struct Schedule { interval: u64, next: u64, pub skipped: u64 }
impl Schedule {
    pub fn new(interval_ns:u64)->Self {assert!(interval_ns>0);Self{interval:interval_ns,next:interval_ns,skipped:0}}
    pub fn next(&self)->u64 {self.next}
    pub fn begin(&mut self, now:u64) {
        assert!(now>=self.next);
        let late=(now-self.next)/self.interval;
        self.skipped=self.skipped.saturating_add(late);
        self.next=self.next.saturating_add(self.interval.saturating_mul(late.saturating_add(1)));
    }
    pub fn finish(&mut self, now:u64) {
        if now>=self.next {
            let late=(now-self.next)/self.interval+1;
            self.skipped=self.skipped.saturating_add(late);
            self.next=self.next.saturating_add(self.interval.saturating_mul(late));
        }
    }
}
