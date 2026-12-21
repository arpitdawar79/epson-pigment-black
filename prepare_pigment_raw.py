#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compatibility entry point: exact-size controls now live in print_black_cli."""
import sys
from print_black_cli import main

if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, RuntimeError) as exc:
        print('Error: ' + str(exc), file=sys.stderr)
        sys.exit(2)
