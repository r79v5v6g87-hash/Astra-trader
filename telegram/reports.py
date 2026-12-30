"""Scheduled hourly Telegram performance report."""
from signal_journal import summary
from telegram_notifier import send_text

def send_hourly_report():
    stats = summary()
    message = ("<b>ASTRA — HOURLY PERFORMANCE</b>\n"
               "Active signals: {} | Closed signals: {}\n"
               "All targets hit: {} | Stopped: {} | Ambiguous: {}\n"
               "Pending Telegram updates: {}").format(
                   stats.get("active", 0), stats.get("closed", 0),
                   stats.get("all_targets_hit", 0), stats.get("stopped", 0),
                   stats.get("ambiguous", 0), stats.get("pending_telegram_updates", 0))
    return send_text(message)
