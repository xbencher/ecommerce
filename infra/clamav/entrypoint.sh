#!/bin/sh
# Malware scanner for customer uploads (CP-6). Runs as the image's unprivileged `clamav` user
# on a read-only root filesystem: config is rendered to tmpfs, signatures live on a volume that
# freshclam keeps current in the background, and clamd answers INSTREAM on 3310 to the API only.
set -eu
umask 077

cat > /tmp/clamd.conf <<CONF
Foreground yes
TCPSocket 3310
TCPAddr 0.0.0.0
DatabaseDirectory /var/lib/clamav
TemporaryDirectory /tmp
PidFile /tmp/clamd.pid
# The API caps uploads at 25 MB; a stream past the limit is refused, never half-scanned.
StreamMaxLength 30M
MaxFileSize 30M
MaxScanSize 120M
# Anything too large or too deep to scan fully is reported as a detection (fail closed).
AlertExceedsMax yes
# Reload signatures in place: halves peak memory at the cost of a short pause.
ConcurrentDatabaseReload no
CONF

cat > /tmp/freshclam.conf <<CONF
DatabaseDirectory /var/lib/clamav
DatabaseMirror database.clamav.net
PidFile /tmp/freshclam.pid
Checks 12
NotifyClamd /tmp/clamd.conf
CONF

# Logs to the container's stdout. clamd keeps no log file: detections are logged by the API.
freshclam --daemon --foreground --stdout --config-file=/tmp/freshclam.conf &
exec clamd --config-file=/tmp/clamd.conf
