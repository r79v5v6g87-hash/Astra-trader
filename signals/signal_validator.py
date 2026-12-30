"""Final signal safety gate."""
from signals.entry_exit import validate_levels
def validate(signal):
 if not signal:return False
 try:return validate_levels(signal["side"],float(signal["entry"]),float(signal["stop_loss"]),[float(signal["tp1"])])
 except (KeyError,TypeError,ValueError):return False
