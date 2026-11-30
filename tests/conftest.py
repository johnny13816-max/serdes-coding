"""Keep test-created figures non-interactive without changing application defaults."""

import os

os.environ.setdefault('MPLBACKEND', 'Agg')
