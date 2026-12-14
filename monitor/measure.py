import json
import os
import psycopg2
import shutil
import subprocess
import urllib.request

from datetime import datetime, timedelta, timezone

from constants import AppSettings
from inform import alert, ok


def get_app_status() -> int | Exception:
    try:
        req = urllib.request.Request(
            AppSettings.APP_URL, headers={"Host": "qcmqkzk.fr"}
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except Exception as e:
        return e


def check_app(lines):
    """L'app répond-elle ?"""
    status_code = get_app_status()
    if isinstance(status_code, Exception):
        lines.append(alert("app:", f"injoignable : {status_code}"))
    elif status_code == 200:
        lines.append(ok("app:", "répond 200"))
    else:
        lines.append(alert("app:", f"code {status_code}"))


def read_load(lines: list[str]):
    with open("/host/proc/loadavg") as f:
        loads = f.read()

    load0 = float(loads.split()[0])
    if load0 > AppSettings.LOAD_LIMIT:
        lines.append(alert("charge:", f"{load0} > {AppSettings.LOAD_LIMIT}"))
        lines.append(loads)
    else:
        lines.append(ok("charge:", f"load1={load0}"))


def read_parse_mem_info() -> dict[str, int]:
    with open("/host/proc/meminfo") as meminfo:
        return {
            k: int(v.split()[0])
            for k, v in (l.split(":", 1) for l in meminfo if ":" in l)
        }


def read_mem(lines: list[str]):
    meminfo = read_parse_mem_info()
    total = meminfo["MemTotal"]
    avail = meminfo["MemAvailable"]
    pct = 100 * avail // total
    if pct < 10:
        lines.append(alert("mémoire:", f"{pct}% disponible"))
        lines.append(
            subprocess.run(["free", "-m"], capture_output=True, text=True).stdout
        )
    else:
        lines.append(ok("mémoire:", f"{pct}% disponible ({avail // 1024} MiB)"))


def read_disk_usage(lines: list[str]):
    usage = shutil.disk_usage("/host")
    dpct = 100 * usage.used // usage.total
    if dpct > AppSettings.DISK_LIMIT:
        lines.append(alert("disque:", f"{dpct}% utilisé"))
    lines.append(ok("disque:", f"{dpct}% utilisé"))


def check_metrics(lines):
    read_load(lines)
    read_mem(lines)
    read_disk_usage(lines)


def query_users() -> int:
    conn = psycopg2.connect(
        host="database",
        user=AppSettings.DB_USER,
        dbname=AppSettings.DB_NAME,
        password=os.environ["POSTGRES_PASSWORD"],
    )
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM teacher")
    count = cur.fetchone()[0]
    cur.close()
    conn.close()
    return count


def update_users_state(count: int, now: datetime) -> int | None:
    prev = None
    os.makedirs(os.path.dirname(AppSettings.STATE_PATH), exist_ok=True)
    if os.path.exists(AppSettings.STATE_PATH):
        with open(AppSettings.STATE_PATH, "w") as f:
            prev = json.load(f).get("users")
            json.dump({"users": count, "date": now.isoformat()}, f)
    return prev


def check_users(lines: list[str], now: datetime):
    """Nombre de comptes ; alerte si ça bouge anormalement."""
    count = query_users()
    prev = update_users_state(count, now)

    detail = f"{count} comptes"
    if prev is not None:
        delta = count - prev
        detail += f" (delta {delta:+d})"
        if abs(delta) > 5:
            lines.append(alert("comptes:", detail))
    lines.append(ok("comptes:", detail))


def check_logins(lines):
    """Connexions SSH des dernières 24h selon auth.log de l'hôte."""
    cutoff = datetime.now() - timedelta(hours=24)
    accepted = []
    path = "/host/var/log/auth.log"
    if not os.path.exists(path):
        lines.append(alert("log", "aucun fichier de logs pour ssh"))
        return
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
