#-*- coding:utf-8 -*-
import sys, os
sys.path.append(os.path.realpath(os.path.dirname(__file__))+"/../..")

import pytest
from autoremovetorrents import logger

# Every test logs to its own temporary folder
@pytest.fixture(autouse=True)
def _logs(tmp_path):
    logger.Logger.init(str(tmp_path))
    yield
