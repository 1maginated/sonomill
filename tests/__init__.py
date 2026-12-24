"""python -m unittest tests.test_x imports this first. See _own_copy.py: on a server the tests run in a copy of the app."""
import os
import sys

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))    # the helpers beside the tests (_fixtures, repofiles)

import _own_copy  # noqa: E402,F401
import _no_network  # noqa: E402,F401  (and none of them reaches the internet)
