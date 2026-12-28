#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -Eeuo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
python_path="$script_dir/../.venv/bin/python"
[[ -x "$python_path" ]] || python_path=$(command -v python3)
serial_device='/dev/rfcomm0'
for program in rfcomm fuser setfacl sudo; do
    command -v "$program" >/dev/null || { echo "Missing program: $program (Ubuntu packages: bluez psmisc acl)"; exit 1; }
done
printf 'Disconnect pyOBD and other OBD apps. Stationary in P, parking brake applied, ignition ON.\n'
printf 'Never idle in an enclosed garage. Read requests only; no ECU writes or code clearing.\n'
binding=$(rfcomm show rfcomm0 2>/dev/null || true)
if [[ -n "$binding" ]]; then
    pattern='^rfcomm0:[[:space:]]+(.+)[[:space:]]+channel[[:space:]]+([0-9]+)([[:space:]]|$)'
    [[ "$binding" =~ $pattern ]] || { echo "Unrecognized serial binding: $binding"; exit 1; }
    endpoint="${BASH_REMATCH[1]}"
    channel="${BASH_REMATCH[2]}"
    endpoint="${endpoint//[[:space:]]/}"
    remote="${endpoint##*->}"
    [[ "$channel" == 1 ]] || { echo 'rfcomm0 is not channel 1; no binding was changed.'; exit 1; }
    if [[ -n "${OBD_MAC:-}" && "${remote^^}" != "${OBD_MAC^^}" ]]; then
        echo 'rfcomm0 belongs to another adapter; no binding was changed.'; exit 1
    fi
else
    [[ "${OBD_MAC:-}" =~ ^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$ ]] || {
        echo 'Set OBD_MAC to your paired SPP adapter address.'; exit 1;
    }
    sudo /usr/bin/rfcomm bind rfcomm0 "$OBD_MAC" 1
fi
for ((attempt=0; attempt<30; attempt++)); do
    [[ -c "$serial_device" ]] && break
    sleep 0.1
done
[[ -c "$serial_device" ]] || { echo 'Bluetooth serial device did not appear.'; exit 1; }
if [[ ! -r "$serial_device" || ! -w "$serial_device" ]]; then
    sudo /usr/bin/setfacl -m "u:$(id -u):rw" "$serial_device"
fi
if [[ "${1:-}" == "--prepare-only" ]]; then
    exit 0
fi
exec "$python_path" "$script_dir/capture-hyundai-one-take.py" "$@"
