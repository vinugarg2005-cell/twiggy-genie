"""Generate local credentials once without printing them or overwriting .env."""

import os
import secrets
from pathlib import Path


def main():
    template = Path(".env.example").read_text()
    for key in ("POSTGRES_PASSWORD", "JWT_SECRET"):
        template = template.replace(f"{key}=\n", f"{key}={secrets.token_hex(32)}\n")
    with open(".env", "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as env:
        env.write(template)


if __name__ == "__main__":
    main()
