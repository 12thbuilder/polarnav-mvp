import logging

import structlog

logging.basicConfig(level=logging.INFO, format="%(message)s")
structlog.configure(
    processors=[structlog.processors.add_log_level, structlog.processors.TimeStamper(fmt="iso", utc=True),
                structlog.processors.JSONRenderer()],
    logger_factory=structlog.stdlib.LoggerFactory())
log = structlog.get_logger("polarnav")
