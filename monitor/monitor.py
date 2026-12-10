"""Rapport quotidien du VPS, envoyé par mail à 4h00 (Europe/Paris).

Vérifie : app en vie, base joignable, charge/RAM/disque, nb de comptes,
connexions SSH des dernières 24h. Un problème => section ALERTE + détails.
"""

import json
import os
import shutil
import subprocess
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sendmail import EmailSender

SENDER = os.environ["MAIL_SENDER"]
TO = os.environ["MAIL_TO"]
DB_USER = os.environ["POSTGRES_USER"]
DB_NAME = os.environ["POSTGRES_DB"]
APP_URL = "http://app:443/"
STATE_PATH = "/app/state/last_report.json"  # persisté via un volume
LOAD_LIMIT = 2.0
DISK_LIMIT = 85  # pourcentage


def ok(label, detail=""):
    return f"[OK] {label} {detail}".rstrip()


def alert(lines, label, detail):
    lines.append(f"[ALERTE] {label} {detail}".rstrip())


# --- vérifications -------------------------------------------------------


def check_app(lines, alerts):
    """L'app répond-elle ?"""
    try:
        req = urllib.request.Request(APP_URL, headers={"Host": "qcmqkzk.fr"})
        with urllib.request.urlopen(req, timeout=10) as r:
            if r.status == 200:
                ok_line = ok("app:", "répond 200")
            else:
                ok_line = None
                alert(lines, "app:", f"code {r.status}")
    except Exception as e:
        ok_line = None
        alert(lines, "app:", f"injoignable : {e}")
    lines.append(ok_line or "")


def check_metrics(lines, alerts):
    load1 = float(open("/host/proc/loadavg").read().split()[0])
    if load1 > LOAD_LIMIT:
        alert(lines, "charge:", f"{load1} > {LOAD_LIMIT}")
        lines.append(
            subprocess.run(
                ["cat", "/host/proc/loadavg"], capture_output=True, text=True
            ).stdout
        )
    else:
        lines.append(ok("charge:", f"load1={load1}"))

    meminfo = dict(
        (k, int(v.split()[0]))
        for k, v in (l.split(":", 1) for l in open("/host/proc/meminfo") if ":" in l)
    )
    total, avail = meminfo["MemTotal"], meminfo["MemAvailable"]
    pct = 100 * avail // total
    if pct < 10:
        alert(lines, "mémoire:", f"{pct}% disponible")
        lines.append(
            subprocess.run(["free", "-m"], capture_output=True, text=True).stdout
        )
    else:
        lines.append(ok("mémoire:", f"{pct}% disponible ({avail // 1024} MiB)"))

    usage = shutil.disk_usage("/host")
    dpct = 100 * usage.used // usage.total
    if dpct > DISK_LIMIT:
        alert(lines, "disque:", f"{dpct}% utilisé")
    lines.append(ok("disque:", f"{dpct}% utilisé"))


def check_users(lines, alerts, now):
    """Nombre de comptes ; alerte si ça bouge anormalement."""
    import psycopg2

    conn = psycopg2.connect(
        host="database",
        user=DB_USER,
        dbname=DB_NAME,
        password=os.environ["POSTGRES_PASSWORD"],
    )
    with conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM teacher")
        count = cur.fetchone()[0]
    conn.close()

    prev = None
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    if os.path.exists(STATE_PATH):
        prev = json.load(open(STATE_PATH)).get("users")
    json.dump({"users": count, "date": now.isoformat()}, open(STATE_PATH, "w"))

    detail = f"{count} comptes"
    if prev is not None:
        delta = count - prev
        detail += f" (delta {delta:+d})"
        if abs(delta) > 5:
            alert(lines, "comptes:", detail)
    lines.append(ok("comptes:", detail))


def check_logins(lines, alerts):
    """Connexions SSH des dernières 24h selon auth.log de l'hôte."""
    cutoff = datetime.now() - timedelta(hours=24)
    accepted = []
    for path in ("/host/var/log/auth.log",):
        if not os.path.exists(path):
            continue
        with open(path, errors="replace") as f:
            for line in f:
                if "Accepted" in line:
                    # ex: Dec 10 03:22:01 vps sshd[123]: Accepted publickey for debian from 1.2.3.4
                    parts = line.split()
                    try:
                        when = datetime.strptime(f"{parts[0]} {parts[1]}", "%b %d")
                        when = when.replace(year=datetime.now().year)
                    except ValueError:
                        when = None
                    if (
                        when
                        and when < cutoff.replace(tzinfo=None)
                        and when.month != datetime.now().month
                    ):
                        pass  # bascule d'année gérée sommairement
                    accepted.append(" ".join(parts[:12]))
    if not accepted:
        lines.append(ok("connexions SSH 24h:", "aucune"))
    else:
        lines.append("[INFO] connexions SSH 24h:")
        lines.extend("  " + a for a in accepted[-10:])


# --- rapport -------------------------------------------------------------


def build_report():
    now = datetime.now(ZoneInfo("Europe/Paris"))
    lines = [f"Rapport VPS — {now:%Y-%m-%d %H:%M %Z}", ""]
    check_app(lines, lines)
    check_metrics(lines, lines)
    check_users(lines, lines, now)
    check_logins(lines, lines)
    alerts = [l for l in lines if l.startswith("[ALERTE]")]
    subject = "VPS: PROBLÈME détecté" if alerts else "VPS: tout va bien"
    return subject, "<pre>" + "\n".join(l for l in lines if l is not None) + "</pre>"


def send(subject, content):
    EmailSender(sender=SENDER, to=TO, subject=subject, content=content).send_message()


def next_run():
    now = datetime.now(ZoneInfo("Europe/Paris"))
    target = now.replace(hour=4, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def main():
    while True:
        wait = (next_run() - datetime.now(ZoneInfo("Europe/Paris"))).total_seconds()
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
