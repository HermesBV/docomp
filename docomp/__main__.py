"""Permite correr docomp como «python -m docomp»."""

import sys

from docomp.cli import principal

sys.exit(principal())
