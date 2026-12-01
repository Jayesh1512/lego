#!/usr/bin/env python3
"""Crashes on purpose, the way an uncaught exception really behaves."""
import sys

sys.stdin.read()
raise RuntimeError("uncaught boom")
