import unittest
from validate import classify
S=16*1024**2
R=dict(before=4*S,after=3*S,end_available=3*S,recovered=4*S,allocated_bytes=S,allocation_start=10,allocation_end=20,verified_start=30,verified_end=80,release_start=81,release_end=90)
class TestProtocol(unittest.TestCase):
 def run_case(self,w,drop=S,ref=R):return classify(ref,dict(peak_monotonic_window_ns=w,peak_available_drop_bytes=drop),S)
 def test_strict(self): self.assertTrue(self.run_case([30,80])['verified_dwell'])
 def test_early_after_allocation(self):
  x=self.run_case([22,23]);self.assertTrue(x['allocated_dwell']);self.assertFalse(x['verified_dwell'])
 def test_inside_allocation(self):
  x=self.run_case([12,13]);self.assertTrue(x['allocation_event']);self.assertFalse(x['allocated_dwell'])
 def test_before_event(self): self.assertFalse(self.run_case([1,2])['allocation_event'])
 def test_straddles_end(self): self.assertFalse(self.run_case([80,82])['allocation_event'])
 def test_amplitude(self): self.assertFalse(self.run_case([30,31],S//2)['allocation_event'])
 def test_invalid_reference(self): self.assertFalse(self.run_case([30,31],ref={**R,'allocated_bytes':0})['valid_reference'])
 def test_null(self): self.assertFalse(self.run_case(None)['verified_dwell'])
 def test_invalid_order(self):
  with self.assertRaises(AssertionError):self.run_case([31,30])
if __name__=='__main__':unittest.main()
