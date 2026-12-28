# OpenGarage Hyundai PID research

Read-only capture tools and reproducible, **provisional** decoding research for an
owner-reported **Hyundai i30 FD 1.6 CVVT automatic** built in **2009** (reported
model year 2010), with petrol/LPG operation in historical captures.
Tested with Ubuntu and an ELM327-compatible Bluetooth SPP
adapter. This is research for OpenGarage, not a complete diagnostic application.

**Seven candidate readings; not a fully decoded ECU.** The best-supported finding
is long-term fuel trim in `2104`, which matches the standard reading in all 35
available paired comparisons. Definitions apply only to the observed vehicle;
engine code, ECU part number/calibration and applicability to other cars are not established.

## Findings

All offsets are zero-based **after** removing the `61 xx` response prefix.

| Request / response ECU | Offset / width | Candidate formula | Evidence and limitation |
|---|---|---|---|
| `2102` / `7E8` | 31 / 1 | Coolant °C = byte × 0.75 − 48 | 20 paired comparisons; max difference 1.5 °C |
| `2102` / `7E8` | 33 / 1 | Intake °C = byte × 0.75 − 48 | 20 comparisons; max difference 0.75 °C |
| `2102` / `7E8` | 23 / 1 | Throttle % = byte × 100 / 255 | 20 comparisons; max difference 0.39216 percentage points; narrow range |
| `2102` / `7E8` | 14 / 2 LE | MAP kPa = word / 256 | 20 comparisons; max difference 1.203125 kPa; width/resolution ambiguous |
| `2104` / `7E8` | 13 / 1 | LTFT % = (byte − 128) × 100 / 128 | 35 comparisons, exact agreement |
| `2104` / `7E8` | 5 / 1 | STFT % = (byte − 128) × 100 / 128 | 35 comparisons; up to 6.25 points from preceding reference; all 20 fresh held-out results inside surrounding references |
| `21A0` / `7E9` | 4 / 2 LE | RPM = word / 4 | 19 comparisons; max difference 88.25 rpm; another RPM-like channel at offset 8 remains unresolved |

These counts are paired reference comparisons, not all decoded block instances.
A match to sequential readings is evidence, not factory validation. Read
[findings](docs/findings.md) and [methodology](docs/methodology.md) before adopting mappings.
`2101`, `2103`, gears, ATF temperature and most other fields remain unknown.

## Offline use

Python 3.10+ is intended; CI exercises 3.11 and 3.12. No Bluetooth access is needed:

```bash
python3 tools/decode-hyundai.py --output /tmp/hyundai-decoded.json
python3 -m unittest discover -s tests -v
```

The decoder's default inputs are the sanitised historical evidence plus locally
created one-take captures. It never opens a serial port. Optional exploratory search:

```bash
python3 tools/find-hyundai-fields.py
```

That search ranks hypotheses. To reproduce the [additional field relationships](docs/findings.md#exploratory-field-relationships)
without changing the seven decoder mappings, run the offline checker.

```bash
python3 tools/check-i30-candidates.py
python3 tools/check-i30-candidates.py --details evidence/captures/capture-06.json
```

By default the checker reads only the published evidence. Pass one or more
capture JSON files to check new observations separately. The JSON report includes
per-capture and pooled summaries. `--details` adds zero-based exchange indices and
sample values. In all 19 published `21A0` replies, a third field exactly matches
the difference of the two RPM-like channels. Their physical identities remain open.

## Guided session on Ubuntu

With the dependencies below installed and a paired Bluetooth SPP reader, run
`./capture.py` once. It uses the project's virtual environment if present.
Park outdoors in P, apply the parking brake and close all other diagnostic apps.
Stay with the car and keep it stationary. The launcher uses `/dev/rfcomm0` by
default. If unbound, choose the paired reader by number. Binding or granting
access may prompt for sudo. For a different serial port use `--port`.

1. Switch the ignition on with the engine off. Press Enter and wait for the next prompt.
2. Start the cold engine and press Enter. Leave the engine idling.
3. At normal operating temperature press Enter. The 30-cycle extended check follows automatically.

The tool checks speed and RPM and displays the initial coolant temperature.
Cold and warm are operator labels. It does not monitor temperature between runs.
Use Q at a stage prompt to pause, or Ctrl+C to stop. Rerun the launcher to resume
the latest unfinished session. Select N for a fresh session if conditions changed.

The private ZIP under `~/OpenGarage/` updates after every completed recording.
It contains only this session's raw JSON reports, including identifiers and
timestamps. Detailed logs and interrupted attempts stay in the session folder.
Nothing is uploaded. Inspect the archive before sharing.

## Capture from a vehicle

Close/disconnect all other OBD software. Keep the vehicle stationary in P with
parking brake applied. Ignition must be on. A running engine supplies more useful
variation; never idle in an enclosed garage. Do not operate the laptop while driving.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python tools/capture-hyundai-one-take.py --port /dev/rfcomm0
```

For an already paired Ubuntu Bluetooth SPP reader, the optional launcher can bind
channel 1 and grant access. Supply **your own** adapter address; none is embedded:

```bash
OBD_MAC=AA:BB:CC:DD:EE:FF bash tools/run-one-take.sh
```

The launcher may request sudo for `rfcomm bind` or a device ACL. It requires Ubuntu
packages `bluez`, `psmisc` and `acl`. The Python tools require `fuser` (`psmisc`).
Direct serial use also works if device permissions are configured. BLE GATT is not
implemented; the iOS/BLE endpoint is not interchangeable with RFCOMM SPP.

One take reads Mode 09 identification where advertised, the OBDb 2009 standard
request list, stored/pending/permanent codes, supported Mode 06 cylinder monitors,
and known `2101`–`2104` engine / `21A0` transmission blocks. It repeats up to 15
rounds, with a 90-second repeat-loop budget checked between rounds. Setup, initial
reads and finishing an in-progress round add time. Individual reply timeouts stop
on a missing prompt. No arbitrary PID sweep, ECU writes, code clears, security
access, ECU reset or actuator requests are sent. `ATZ` resets the adapter, not the ECU.
See the [2009 reference comparison](docs/findings.md#2009-reference-comparison) for differences from this car.

Outputs go into ignored `captures/<timestamp>/`: raw TXT/JSON plus automatic
`decoded.json` and `decoded-summary.txt`. Serial ownership is checked before and
after opening, with `TIOCEXCL`; privileged software can bypass that protection.
No other application is killed. The serial port closes on success or failure.

**The complete one-take workflow has passed PTY adapter simulation, not a physical
one-take run.** Earlier focused captures were run on the vehicle. Identification
was not available in those evidence files. A separate VIN read returned 17 spaces.

New captures may contain VINs/identifiers, calibration data, timestamps and personal
paths. Inspect and sanitise them before publishing. Original logs are intentionally
gitignored; the committed evidence is a reviewed subset.

## Licences and contributing

Code is MIT. Data, research docs and evidence are CC BY-SA 4.0; OBDb command-list
attribution is in [NOTICE.md](NOTICE.md). There is no bundled pyOBD application code.
A pyOBD fork has its own GPL obligations; this repository does not change those.

Contributions should include ECU applicability, raw request/response, offset origin,
formula, units, surrounding references, timing, varied conditions and a held-out
check. Keep uncertain fields labelled. Remove VINs/addresses and do not contribute
firmware dumps or proprietary documentation. OBDb requests contact before shipping
a product with its data; see NOTICE. No claim of Hyundai endorsement is made.
