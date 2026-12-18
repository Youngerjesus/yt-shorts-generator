"""Add missing local Compose settings without replacing existing secrets."""

import base64
import os
import secrets
from pathlib import Path


def main():
    output = Path(__file__).resolve().parents[2] / ".runtime" / "compose.env"
    output.parent.mkdir(mode=0o700, exist_ok=True)
    values = {
        "MONGO_ROOT_PASSWORD": secrets.token_hex(24),
        "MONGO_PASSWORD": secrets.token_hex(24),
        "DB_PASSWORD": secrets.token_hex(24),
        "BROKER_PASSWORD": secrets.token_hex(24),
        "JWT_SECRET": secrets.token_hex(32),
        "API_SECRET": secrets.token_hex(32),
        "FERNET_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    }
    fd = os.open(output, os.O_CREAT | os.O_APPEND | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a+", encoding="utf-8") as stream:
        os.fchmod(fd, 0o600)
        stream.seek(0)
        previous = stream.read()
        names = {line.partition("=")[0] for line in previous.splitlines()}
        if previous and not previous.endswith("\n"):
            stream.write("\n")
        for key, value in values.items():
            if key not in names:
                stream.write(f"{key}={value}\n")


if __name__ == "__main__":
    main()
