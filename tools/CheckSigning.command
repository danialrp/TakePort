#!/bin/sh
cd "$(dirname "$0")/.." || exit 1
exec .venv/bin/python tools/renew_receiver.py --test-signing
