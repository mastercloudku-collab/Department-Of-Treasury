#!/usr/bin/env python3
"""Run a queued or scheduled ClamAV application scan from cPanel Cron Jobs."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from security_scanner import cli_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--run-requested', action='store_true', help='run a manual scan waiting in the queue')
    mode.add_argument('--run-due', action='store_true', help='run a waiting or scheduled scan if it is due')
    parser.add_argument('--config', help='private worker configuration file path')
    args = parser.parse_args()
    return cli_run('requested' if args.run_requested else 'due', args.config)


if __name__ == '__main__':
    raise SystemExit(main())
