#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")/.."

datafile=".coverage.ci.$$"
python -m coverage run --data-file "$datafile" --source=metacog -m unittest discover -v
python -m coverage report --data-file "$datafile" --fail-under=90
