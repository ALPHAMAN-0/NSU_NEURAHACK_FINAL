"""Single-command application entrypoint: `python -m app`."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    host = os.getenv("NRW_HOST", "0.0.0.0")
    port = int(os.getenv("NRW_PORT", "8000"))
    uvicorn.run("app.api:app", host=host, port=port, workers=1, log_level="info")


if __name__ == "__main__":
    main()
