import logging
import sys

from app.config import settings


def configure_logging() -> None:
    """One consistent line format on stdout (what Docker/systemd/log shippers collect)."""
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s")
    )
    handler.addFilter(_RequestIdFilter())
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        from app.middleware import request_id_ctx

        record.request_id = request_id_ctx.get()
        return True
