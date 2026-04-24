import logging
from datetime import datetime


class OptimizerFormatter(logging.Formatter):
    LEVEL_WIDTH = 8

    def __init__(self, datefmt: str | None = None) -> None:
        super().__init__(datefmt=datefmt)

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created).strftime(
            self.datefmt or "%Y-%m-%d %H:%M:%S"
        )
        level = record.levelname.ljust(self.LEVEL_WIDTH)
        name = record.name
        message = record.getMessage()
        return f"[{timestamp}] [{level}] [{name}]: {message}"