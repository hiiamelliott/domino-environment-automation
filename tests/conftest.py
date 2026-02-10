import sys
from unittest.mock import MagicMock

# Mock the domino module before any imports
mock_domino = MagicMock()
mock_domino.Domino = MagicMock()
sys.modules["domino"] = mock_domino
