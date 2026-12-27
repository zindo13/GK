"""U glavnoj skripti pozovi grkino_arhiva.load_draws(int(N), fetch_opap_day)."""
import logging
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
import streamlit as st
from bs4 import BeautifulSoup

URL = "https://grkino.com/arhiva.php"
ATHENS = ZoneInfo("Europe/Athens")
DAY = timedelta(days=1)


def _parse(html, day):
    soup = BeautifulSoup(html, "html.parser")
    rows = {}
    for block in soup.select("scp-draw-result-single-item"):
        text = " ".join(block.stripped_strings)
        match = re.search(r"Extragere\s*(\d\d:\d\d:\d\d\s+\d\d\.\d\d\.\d{4})", text)
        if not match:
            continue
        dt = datetime.strptime(match[1], "%H:%M:%S %d.%m.%Y").replace(tzinfo=ATHENS)
        # Ponoć je poslednje izvlačenje izabranog dana.
        if (dt - timedelta(seconds=1)).date() != day:
            continue
        nums = [int(x) for x in text[match.end():].split() if re.fullmatch(r"[0-9]{1,2}", x)][:20]
        if len(nums) != 20 or len(set(nums)) != 20 or not all(1 <= x <= 80 for x in nums):
            continue
        ts = int(dt.timestamp() * 1000)
        rows[ts] = dict(timestamp=ts, id=dt.isoformat(),
                        date=dt.strftime("%d.%m.%Y %H:%M"), numbers=nums)
    return sorted(rows.values(), key=lambda row: row["timestamp"], reverse=True)


def _download(day):
    response = requests.post(URL, data={"date_range": day.isoformat(),
                                         "onOK_SUBMIT": "Afiseaza rezultatele"},
                             timeout=(6, 20))
    response.raise_for_status()
    return _parse(response.content, day)


@st.cache_data(ttl=300, show_spinner=False, max_entries=5)
def _recent(day):
    return _download(day)


@st.cache_data(ttl=86400, show_spinner=False, max_entries=100)
def _past(day):
    time.sleep(0.35)
    return _download(day)


def load_draws(n, opap_day=None):
    """GrKino po datumima, zatim opcioni OPAP ako nedostaju rezultati."""
    if not 1 <= n <= 10000:
        raise ValueError("N mora biti između 1 i 10000.")
    now = datetime.now(ATHENS)
    today = now.date()
    day = today if (now.hour, now.minute) >= (8, 5) else today - DAY
    rows = {}
    notice = ""
    for _ in range(65):
        try:
            batch = (_recent if day >= today - DAY else _past)(day)
        except (requests.RequestException, ValueError) as exc:
            logging.warning("GrKino %s: %s", day, exc)
            batch = []
        if not batch:
            notice = f"GrKino nema dostupne rezultate za {day:%d.%m.%Y}. Preuzimanje je prekinuto."
            break
        for row in batch:
            rows[row["timestamp"]] = row
            if len(rows) >= n:
                break
        if len(rows) >= n:
            break
        day -= DAY

    source = "GrKino"
    if len(rows) < n and opap_day is not None:
        other = {}
        try:
            for offset in range(65):
                daily = opap_day((today - offset * DAY).isoformat())
                if not daily and offset > 0:
                    break
                for row in daily:
                    other[row["timestamp"]] = row
                if len(other) >= n:
                    break
        except (requests.RequestException, ValueError, TypeError, KeyError, OverflowError, AttributeError) as exc:
            logging.warning("OPAP: %s", exc)
        if len(other) > len(rows):
            rows, source, notice = other, "OPAP API", ""

    draws = [rows[t] for t in sorted(rows, reverse=True)[:n]]
    for a, b in zip(draws, draws[1:]):
        if a["timestamp"] - b["timestamp"] != 300000 and not (
                a["date"].endswith("08:05") and b["date"].endswith("00:00")
                and a["date"][:10] == b["date"][:10]):
            notice += f" Proveri razmak između izvlačenja {b['date']} i {a['date']}."
            break
    return draws, source, notice.strip()
