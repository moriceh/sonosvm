#!/bin/sh
set -e; cd "$(dirname "$0")/.."
python3 tests/test_wire.py
python3 tests/test_tunein.py
python3 tests/test_profiles.py
python3 tests/test_hwptp.py
timeout 60 python3 tests/test_app_loopback.py
timeout 60 python3 tests/test_group_two_instances.py
echo ALL GREEN
