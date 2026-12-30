"""Manual signal generator facade."""
from signal_bot import build_signal
def generate(exchange,symbol): return build_signal(exchange,symbol)[0]
