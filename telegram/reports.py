"""Scheduled hourly Telegram performance report."""
from signal_journal import summary
from telegram_notifier import send_text
def send_hourly_report():
 s=summary()
 msg=("<b>ASTRA — HOURLY PERFORMANCE</b>\nActive: {} | Closed: {}\nTP complete: {} | SL: {} | Expired: {} | Ambiguous: {}").format(s.get("active",0),s.get("closed",0),s.get("targets_complete",0),s.get("stop_first",0)+s.get("stop_after_tp",0),s.get("expired",0),s.get("ambiguous",0))
 return send_text(msg)
