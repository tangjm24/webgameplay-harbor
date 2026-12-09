#!/bin/sh
set -eu
mkdir -p /logs/verifier
python3 /tests/browser_check.py
echo 1 > /logs/verifier/reward.txt
