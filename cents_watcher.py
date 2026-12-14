#!/usr/bin/env python3
"""CEnT-S takvim izleyicisi: başvurusu açık bir oturum görünce Telegram'a mesaj atar.

Ortam değişkenleri: TELEGRAM_BOT_TOKEN, CENTS_CHAT_ID (yoksa TELEGRAM_CHAT_ID; virgülle birden fazla id)
İsteğe bağlı: STATE_FILE (varsayılan state/cents.json), HTML_FILE (test için yerel dosya)
"""
import json, os, sys, urllib.parse, urllib.request
from html.parser import HTMLParser

URL = "https://testcisia.it/calendario.php?tolc=cents&l=gb&lingua=inglese"
# Sayfada "kapalı" anlamına gelen durumlar. Bunların dışındaki her durum = açık olabilir.
CLOSED = {"BOOKINGS CLOSED", "NOT LONGER AVAILABLE", "NO LONGER AVAILABLE", "NOT BOOKABLE",
          "FULL", "SOLD OUT"}
COLS = ["format", "university", "region", "city", "deadline", "seats", "state", "date"]


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_table = self.in_td = False
        self.rows, self.row, self.cell = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "table" and dict(attrs).get("id") == "calendario":
            self.in_table = True
        elif self.in_table and tag == "tr":
            self.row = []
        elif self.in_table and tag == "td" and self.row is not None:
            self.in_td, self.cell = True, []

    def handle_endtag(self, tag):
        if tag == "table" and self.in_table:
            self.in_table = False
        elif self.in_table and tag == "td" and self.in_td:
            self.row.append(" ".join("".join(self.cell).split()))
            self.in_td = False
        elif self.in_table and tag == "tr" and self.row:
            if len(self.row) >= len(COLS):
                self.rows.append(dict(zip(COLS, self.row)))
            self.row = None

    def handle_data(self, data):
        if self.in_td:
            self.cell.append(data)


def parse(html):
    p = TableParser()
    p.feed(html)
    return p.rows


def is_open(r):
    state = r["state"].upper().strip()
    if state in CLOSED:
        return False
    return True  # bilinmeyen bir durum (örn. "AVAILABLE") → haber ver


def key(r):
    return "|".join(r[c] for c in ("format", "university", "city", "date"))


def fetch():
    if os.environ.get("HTML_FILE"):
        return open(os.environ["HTML_FILE"], encoding="utf-8").read()
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (cents-watcher)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def send(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chats = os.environ.get("CENTS_CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID") or ""
    ids = [c.strip() for c in chats.split(",") if c.strip()]
    if not token or not ids:
        print("[DRY RUN] " + text)
        return
    for chat in ids:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text,
                                       "disable_web_page_preview": "true"}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30)


def main():
    state_file = os.environ.get("STATE_FILE", "state/cents.json")
    try:
        notified = set(json.load(open(state_file)))
    except (FileNotFoundError, ValueError):
        notified = set()

    rows = parse(fetch())
    if not rows:
        # Sayfa yapısı değişmiş olabilir; sessizce kaçırmamak için uyar.
        send("⚠️ CEnT-S izleyici: takvim tablosu okunamadı, sayfa değişmiş olabilir.\n" + URL)
        return 1

    open_rows = [r for r in rows if is_open(r)]
    new = [r for r in open_rows if key(r) not in notified]
    if new:
        lines = ["🟢 CEnT-S başvurusu AÇIK!"]
        for r in new:
            lines.append(f"• {r['date']} — {r['format']} — {r['university']} ({r['city']})\n"
                         f"  Durum: {r['state']} | Koltuk: {r['seats']} | Son başvuru: {r['deadline']}")
        lines.append(URL)
        send("\n".join(lines))
    # Sadece hâlâ açık olanları hatırla: kapanıp tekrar açılırsa yine haber verir.
    json.dump(sorted(key(r) for r in open_rows), open(state_file, "w"), indent=1)
    print(f"{len(rows)} satır, {len(open_rows)} açık, {len(new)} yeni bildirim")
    return 0


if __name__ == "__main__":
    sys.exit(main())
