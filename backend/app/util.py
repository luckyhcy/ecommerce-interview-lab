import secrets
from datetime import datetime, timedelta


def utcnow() -> datetime:
    return datetime.utcnow()


def new_no(prefix: str) -> str:
    return prefix + utcnow().strftime("%Y%m%d%H%M%S") + secrets.token_hex(3)


def after(seconds: int) -> datetime:
    return utcnow() + timedelta(seconds=seconds)
