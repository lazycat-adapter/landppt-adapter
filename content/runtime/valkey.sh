#!/bin/sh
set -eu

# The queue client logs its complete URL. Share a group-only UNIX socket so
# service logs contain only a local pathname, and keep Valkey off the network.
mkdir -p /data/run
chown valkey:10001 /data/run
chmod 2750 /data/run
exec /usr/local/bin/docker-entrypoint.sh valkey-server --appendonly yes \
    --port 0 --unixsocket /data/run/valkey.sock --unixsocketperm 660
