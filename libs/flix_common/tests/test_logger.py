import logging

from flix_common.logger import get_logger, setup_logger


def test_setup_logger_level_and_handler():
    logger = setup_logger(name="test_service", level="DEBUG")
    assert logger.level == logging.DEBUG
    assert len(logger.handlers) >= 1


def test_setup_logger_no_duplicate_handlers():
    logger1 = setup_logger(name="test_duplicate", level="INFO")
    count1 = len(logger1.handlers)
    logger2 = setup_logger(name="test_duplicate", level="INFO")
    assert len(logger2.handlers) == count1


def test_get_logger_returns_configured():
    logger = get_logger("test_get")
    assert logger.name == "test_get"
    assert len(logger.handlers) >= 1
