#!/bin/sh
set -eu
umask 077
mkdir -p /run/webgame /logs/verifier
chmod 755 /logs
chmod 700 /run/webgame /logs/verifier
runuser -u player -- sh -ec '
    test ! -r /opt/webgame/index.html
    test ! -r /opt/referee/native.js
    test ! -x /run/webgame
    test ! -w /logs/verifier
    test ! -w /logs
'
if [ ! -e /run/webgame/started ]; then
    touch /run/webgame/started
    nohup /opt/browser/bin/python /opt/referee/session.py > /logs/verifier/runtime.log 2>&1 < /dev/null &
    echo $! > /run/webgame/pid
fi
for i in $(seq 1 100); do
    kill -0 "$(cat /run/webgame/pid)" || { cat /logs/verifier/runtime.log; exit 1; }
    [ ! -S /run/webgame/state.sock ] || exit 0
    sleep 1
done
cat /logs/verifier/runtime.log
exit 1
