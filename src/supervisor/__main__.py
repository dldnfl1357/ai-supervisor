from dotenv import load_dotenv

load_dotenv()

import uvicorn  # noqa: E402

from .config import load_settings  # noqa: E402


def main() -> None:
    s = load_settings()
    uvicorn.run(
        "supervisor.main:app",
        host=s.supervisor_host,
        port=s.supervisor_port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
