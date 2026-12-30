"""Entry, stop-loss and target validation."""
def validate_levels(side,entry,stop_loss,targets):
 if side not in ("BUY","SELL") or entry<=0:return False
 if side=="BUY" and not stop_loss<entry:return False
 if side=="SELL" and not stop_loss>entry:return False
 return bool(targets) and all((x>entry if side=="BUY" else x<entry) for x in targets)
