"""Generate fresh local-only Compose settings. Refuse to overwrite an existing file."""

import base64
import os
import secrets
from pathlib import Path


def main():
    output = Path(__file__).resolve().parents[2] / ".runtime" / "compose.env"
    output.parent.mkdir(mode=0o700, exist_ok=True)
    values = {
        "DB_PASSWORD": secrets.token_hex(24),
        "BROKER_PASSWORD": secrets.token_hex(24),
        "JWT_SECRET": secrets.token_hex(32),
        "API_SECRET": secrets.token_hex(32),
        "FERNET_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
    }
    try:
        fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise SystemExit("Already initialized. Keep the existing .runtime/compose.env.")
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        for key, value in values.items():
            stream.write(f"{key}={value}\n")


if __name__ == "__main__":
    main()
