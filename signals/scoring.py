"""Transparent score normalization."""
def score_signal(signal): return int(max(0,min(100,signal.get("score",0)))) if signal else 0
