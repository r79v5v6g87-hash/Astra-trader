"""Telegram notifications with bounded retries for transient network/API failures."""
import html
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


def send_text(text):
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not chat:
        print("Telegram not configured: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID secrets.")
        return False
    data=urllib.parse.urlencode({"chat_id":chat,"text":text,"parse_mode":"HTML","disable_web_page_preview":"true"}).encode()
    url="https://api.telegram.org/bot{}/sendMessage".format(token)
    # GitHub-hosted runners occasionally see transient connection resets. Retry
    # network errors, rate limits and Telegram 5xx responses without duplicating
    # a message after a confirmed successful response.
    for attempt in range(3):
        req=urllib.request.Request(url,data=data,method="POST",
            headers={"User-Agent":"AstraTraderTelegram/1.1"})
        try:
            with urllib.request.urlopen(req,timeout=25) as response:
                result=json.loads(response.read().decode())
            if result.get("ok"):
                print("Telegram alert delivered.")
                return True
            description=result.get("description","unknown")
            error_code=int(result.get("error_code") or 0)
            print("Telegram rejected message ({}): {}".format(error_code,description))
            if error_code != 429 and error_code < 500:
                return False
            retry_after=(result.get("parameters") or {}).get("retry_after", 2)
        except urllib.error.HTTPError as error:
            body=""
            try: body=error.read().decode("utf-8","replace")
            except Exception: pass
            print("Telegram HTTP error {}: {}".format(error.code,body[:300]))
            if error.code != 429 and error.code < 500:
                return False
            retry_after=2
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as error:
            print("Telegram delivery attempt {}/3 failed: {}: {}".format(
                attempt+1,type(error).__name__,error))
            retry_after=2
        if attempt < 2:
            try: time.sleep(min(8,max(1,int(retry_after))))
            except (TypeError,ValueError): time.sleep(2)
    print("Telegram delivery failed after 3 attempts; event remains eligible for retry.")
    return False


