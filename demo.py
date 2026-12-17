#!/usr/bin/env python3
"""Run the end-to-end demo:  python3 demo.py  [outdir]   (same as: python3 -m bot_system demo)"""
import sys

from bot_system.demo import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
