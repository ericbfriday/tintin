#!/bin/sh
# Invoked only by the driver under unshare -Urn. Both clients bind INADDR_ANY.
set -eu
ip link set lo up
run_chat_client() (
    cd "$1"
    export HOME="$PWD" TMPDIR="$PWD" XDG_CONFIG_HOME="$PWD/.config"
    exec "$2" -H -G -T case.tin </dev/null >stdout 2>stderr
)
run_chat_client receiver "$1" &
receiver=$!
sender_status=0
run_chat_client sender "$1" || sender_status=$?
receiver_status=0
wait "$receiver" || receiver_status=$?
printf 'receiver=%s sender=%s\n' "$receiver_status" "$sender_status"
cat receiver/stdout sender/stdout
cat receiver/stderr sender/stderr >&2
exit "$((sender_status || receiver_status))"
