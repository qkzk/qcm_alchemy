import os


class AppSettings:
    SENDER = os.environ["MAIL_SENDER"]
    TO = os.environ["MAIL_TO"]
    DB_USER = os.environ["POSTGRES_USER"]
    DB_NAME = os.environ["POSTGRES_DB"]
    APP_URL = "http://app:443/"
    STATE_PATH = "/app/state/last_report.json"  # persisté via un volume
    LOAD_LIMIT = 2.0
    DISK_LIMIT = 85  # pourcentage
