from constants import AppSettings
from sendmail import EmailSender


def ok(label: str, detail: str = "") -> str:
    return f"[OK] {label} {detail}".rstrip()


def alert(label, detail) -> str:
    return f"[ALERTE] {label} {detail}".rstrip()


def send(subject, content):
    EmailSender.send_message(
        sender=AppSettings.SENDER, to=AppSettings.TO, subject=subject, content=content
    ).send_message()
