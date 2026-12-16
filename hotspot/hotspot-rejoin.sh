# Run by launchd for the whole login session: puts the Mac back on the
# iPhone's Personal Hotspot soon after the phone regains coverage.
#
# The phone turns its hotspot off when it loses cellular (a tunnel, a dead
# zone on a train), which drops the Mac. macOS wakes the hotspot again (over
# Bluetooth) only as part of auto-join, which it retries on a backoff: about
# 20 seconds after the drop, then 2, 4 and 8 minutes later. So after a short
# gap the Mac stays offline for minutes after the phone is back. Turning
# Wi-Fi off and on starts a fresh auto-join, so for a while after leaving
# the hotspot, this does that whenever the Mac has been off Wi-Fi for long
# enough. Joining the hotspot network directly (`networksetup
# -setairportnetwork`) doesn't work: the phone doesn't broadcast it until a
# Mac asks over Bluetooth.
# Uses only tools that ship with macOS, so it also runs outside this repo.

# The router address an iPhone's Personal Hotspot hands out.
hotspot_router=172.20.10.1
# How long after leaving the hotspot to keep trying.
window=$((15 * 60))
# How long to stay off Wi-Fi before each restart. Joining the hotspot can
# take macOS 20 seconds, which a restart would cut short.
patience=45

wifi=$(networksetup -listallhardwareports | awk '/^Hardware Port: Wi-Fi$/ { getline; print $2 }')

log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S') $*"
}

left_hotspot=0
offline_since=0
while sleep 5; do
  now=$(date +%s)

  if ipconfig getsummary "$wifi" | grep -q '^ *SSID :'; then
    if [ "$offline_since" -gt 0 ] && [ "$now" -lt "$((left_hotspot + window))" ]; then
      log "back on Wi-Fi after $((now - left_hotspot))s"
    fi
    offline_since=0
    if [ "$(ipconfig getoption "$wifi" router)" = "$hotspot_router" ]; then
      left_hotspot=$now
    fi
    continue
  fi

  # Wi-Fi turned off by hand: leave it off.
  if ! networksetup -getairportpower "$wifi" | grep -q 'On$'; then
    left_hotspot=0
    offline_since=0
    continue
  fi

  if [ "$offline_since" -eq 0 ]; then
    offline_since=$now
  fi
  if [ "$now" -lt "$((left_hotspot + window))" ] && [ "$now" -ge "$((offline_since + patience))" ]; then
    log "off Wi-Fi for $((now - left_hotspot))s since leaving the hotspot, restarting Wi-Fi"
    networksetup -setairportpower "$wifi" off
    networksetup -setairportpower "$wifi" on
    offline_since=$now
  fi
done
