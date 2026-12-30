"""Smoke tests for modular architecture."""
import unittest
from signals.signal_validator import validate
from signals.entry_exit import validate_levels
class ArchitectureTests(unittest.TestCase):
 def test_valid_long(self):self.assertTrue(validate_levels("BUY",100,95,[105]))
 def test_bad_long_stop(self):self.assertFalse(validate_levels("BUY",100,105,[110]))
 def test_signal_validator(self):self.assertTrue(validate({"side":"BUY","entry":100,"stop_loss":95,"tp1":110}))
 def test_wait_rejected(self):self.assertFalse(validate({"side":"WAIT","entry":100,"stop_loss":95,"tp1":110}))
if __name__=="__main__":unittest.main()
