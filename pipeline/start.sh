#!/usr/bin/env bash
# Start (or resume) the whole run in the background with a hard 12 GB RAM cap,
# so a runaway image is killed instead of freezing the computer.
# Stop: systemctl --user stop assetpack
cd "$(dirname "$0")" || exit 1
systemd-run --user --unit=assetpack --collect -p MemoryMax=12G -p MemorySwapMax=1G \
  -p OOMPolicy=continue -p Nice=10 -p WorkingDirectory="$PWD" bash ./run_parallel.sh
