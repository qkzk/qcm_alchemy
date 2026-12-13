"""Rapport quotidien du VPS, envoyé par mail à 4h00 (Europe/Paris).

Vérifie : app en vie, base joignable, charge/RAM/disque, nb de comptes,
connexions SSH des dernières 24h. Un problème => section ALERTE + détails.
"""

import json
import time

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from inform import send
from measure import check_app, check_logins, check_metrics, check_users

TZ = ZoneInfo("Europe/Paris")


def build_report():
    now = datetime.now(TZ)
    lines = [f"Rapport VPS — {now:%Y-%m-%d %H:%M %Z}", ""]
    check_app(lines, lines)
    check_metrics(lines)
    check_users(lines, now)
    check_logins(lines)
    alerts = [l for l in lines if l.startswith("[ALERTE]")]
    subject = "VPS: PROBLÈME détecté" if alerts else "VPS: tout va bien"
    return subject, "<pre>" + "\n".join(l for l in lines if l is not None) + "</pre>"


def next_run():
    now = datetime.now(TZ)
    target = now.replace(hour=4, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def main():
    while True:
        wait = (next_run() - datetime.now(TZ)).total_seconds()
        print(f"prochain rapport dans {wait / 3600:.1f} h", flush=True)
        time.sleep(max(wait, 1))
        try:
            subject, content = build_report()
            send(subject, content)
        except Exception as e:
            # Le moniteur lui-même a un problème : le signaler coûte que coûte
            try:
                send("VPS: monitoring en échec", f"<pre>{e!r}</pre>")
            except Exception as e2:
                print("envoi impossible:", repr(e2), flush=True)


if __name__ == "__main__":
    main()
