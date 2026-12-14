#!/bin/sh
# Fills /data with the full-size PNGs and the "everything" zip, in the background,
# so the site is up at once. Finished steps are remembered in the volume.
RELEASE="${ASSET_RELEASE:-v2.0}"
BASE="${ASSET_BASE:-https://github.com/Tutla-Studios/medieval-manuscript-assets/releases/download/$RELEASE}"
DIR=/data/pack/medieval-manuscript-assets
fill() {
  mkdir -p "$DIR" /data/done /data/tmp && rm -rf /data/tmp/*
  while read -r sum name; do
    [ "$(cat "/data/done/$name" 2>/dev/null)" = "$sum" ] && continue
    try=0
    until curl -fsSL --retry 5 --retry-delay 5 -o "/data/tmp/$name" "$BASE/$name" && echo "$sum  /data/tmp/$name" | sha256sum -c - >/dev/null; do
      try=$((try + 1)); echo "assets: $name failed (try $try)"; [ $try -ge 5 ] && return 1; sleep 30
    done
    rm -rf "$DIR/${name%.zip}" && unzip -q -o "/data/tmp/$name" -d "$DIR" || return 1
    rm -f "/data/tmp/$name" /data/done/everything; chmod -R a+rX "$DIR"
    echo "$sum" > "/data/done/$name"; echo "assets: $name ready"
  done < /opt/pack/SHA256SUMS
  want=$(cat /opt/pack/* | sha256sum)
  if [ ! -f /data/everything.zip ] || [ "$(cat /data/done/everything 2>/dev/null)" != "$want" ]; then
    cp /opt/pack/CREDITS.md "$DIR/"; cp /opt/pack/library.json "$DIR/index.json"
    (cd /data/pack && zip -0 -q -r /data/tmp/everything.zip medieval-manuscript-assets) || return 1
    chmod a+r /data/tmp/everything.zip; mv /data/tmp/everything.zip /data/everything.zip; echo "$want" > /data/done/everything
  fi
  echo "assets: all ready"
}
# The lock keeps the old and the new container apart while a deployment swaps them.
(exec 9>/data/lock; flock 9; fill || echo "assets: gave up, restart the container to try again") &
