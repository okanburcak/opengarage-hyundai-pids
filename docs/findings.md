# Findings and applicability

The owner reports a Hyundai i30 FD 1.6 CVVT automatic with an LPG conversion,
produced in 2009 and described as model year 2010. These details have not been
verified against the VIN. Captures include petrol, LPG and fuel-unconfirmed conditions. Do not infer
that a formula applies to all Hyundai/Kia ECUs, or even every i30 FD calibration.

Engine requests use `7E0` -> `7E8`; the known transmission request uses
`7E1` -> `7E9`. Adapter discovery reported CAN protocol A6 (11-bit/500 kbit/s).
Observed positive response payload sizes, including service/PID prefix:

| Request | Payload bytes | Interpretation |
|---|---:|---|
| 2101 | 15 | Raw only; longer layouts from other ECUs cannot be applied |
| 2102 | 60 | Four provisional readings identified |
| 2103 | 49 | Raw only; no reliable field mapping adopted |
| 2104 | 47 | Two fuel-trim candidates |
| 21A0 | 46 | RPM-like channels; channel identity unresolved |

The current evidence set has seven captures. Legacy recordings did not verify
single-client serial ownership. Three later focused recordings use before/after
`fuser` checks and Linux `TIOCEXCL` and contain 190 successfully framed Hyundai
blocks: 80 × 2102, 30 × 2103, 70 × 2104, 10 × 21A0. There was no fresh 2101 capture in
those three runs. Earlier replies remain in the evidence with their limitations.

LTFT mapping was discovered using earlier and extended captures, then checked
against an independent dedicated trim recording. All 35 paired values match;
available LTFT levels include approximately -10.15625%, -0.78125% and 0%.
In the held-out recording, 20 STFT values fall between the standard reference
values immediately before/after. This does not prove precise simultaneity, nor
exclude an intermediate excursion outside that interval.

Pressure candidates include little-endian data[14:16]/256 and the integer data[15].
Other nearby fractional layouts also fit the narrow pressure range. Do not claim
sub-kPa resolution is established. Transmission data[4:6]/4 and data[8:10]/4 both
track RPM. Do not label the second as turbine/input-shaft speed without independent
evidence. No reliable engine-RPM mapping was established in 2102.

Temperature formulas fit approximately 24–61 °C intake and 51–97 °C coolant in
paired comparisons; this is not an accuracy specification. Throttle comparisons
cover approximately 7.45–11.76%, not wide-open throttle. STFT is dynamic and
sequential timing matters. Diagnostic misfire monitor values are retained raw;
they do not establish when a misfire occurred or prove a mechanical diagnosis.

No complete ECU image was acquired. Readable diagnostic responses are not a
firmware backup. No calibration ID is established in the published evidence. The
prepared full one-take capture has only been exercised against a simulator so far.

## 2009 reference comparison

Use the [2009 request list](../data/i30-2009-commands.json) as a starting point.
[Capture 04](../evidence/captures/capture-04.json) returned positive replies
for 27 of 32 Mode 01 requests and all four engine blocks. The adapter returned
`NO DATA` for `0133`, `013E`, `0142`, `014D` and `014E` in that run. A single
miss leaves support unresolved.

The [OBDb Hyundai-i30 2009 fixtures](https://github.com/OBDb/Hyundai-i30/tree/02186a103411e5d4edfa976cff70468c1eceafaf/tests/test_cases/2009/commands)
show the following lengths (including `61 xx`) and first four bytes after that
prefix. Each row covers every example for that request at the linked revision.

| Request | OBDb examples | OBDb bytes / start | Capture 04 bytes / start |
|---|---:|---|---|
| `2101` | 7 | 38 / `FF 01 00 00` | 15 / `FF 80 00 00` |
| `2102` | 19 | 60 / `7C 7E E7 0F` | 60 / `0F FF E7 F0` |
| `2103` | 15 | 49 / `57 40 FB 87` | 49 / `EA 2A FF E1` |
| `2104` | 5 | 47 / `04 00 80 53` | 47 / `AB E1 E1 EF` |

Three lengths agree, yet all four starts differ. Check individual fields against
paired readings before reusing offsets. The [2009 support list](https://github.com/OBDb/Hyundai-i30/blob/02186a103411e5d4edfa976cff70468c1eceafaf/tests/test_cases/2009/command_support.yaml)
also marks `7E1 → 7E9` request `21A0` unsupported. This vehicle returned 19 positive
replies across four other captures. Keep that request in the vehicle profile.

## Exploratory field relationships

Run `python3 tools/check-i30-candidates.py --details` to reproduce these observations.
The checker uses the stored parser results. It requires a complete prompt, one
positive payload, no framing errors, matching target and responder, the observed
full length above and the following bytes after `61 xx` for each block.

| Request | Response ECU | First four data bytes |
|---|---|---|
| `21A0` | `7E9` | `7F 70 44 DE` |
| `2103` | `7E8` | `EA 2A FF E1` |
| `2102` | `7E8` | `0F FF E7 F0` |

These conservative checks may exclude other valid layouts. A match alone cannot
identify the ECU calibration. The checker reports rejected blocks separately.
Below, `W(i)` is the unsigned little-endian word starting at offset i and
`B(i)` is one byte. Offsets start at zero after `61 xx`. See
[NOTICE](../NOTICE.md) for the OBDb formulas adapted to these layouts.

### Transmission speed difference

In 19 of 19 replies across captures 01, 02, 03 and 05, the residual in rpm is zero.

```text
A = W(4) / 4
B = W(8) / 4
slip_candidate = W(13) / 4 - 512
residual = A - B - slip_candidate
```

The first `21A0` in capture 03 gives 624 − 652 = −28 rpm. This tests the sign
as well as the scale. The identity supports a possible engine speed, turbine
speed and converter slip interpretation. An ECU could derive one field from
the others. Confirm the labels against time-aligned transmission scan data
where the two speeds diverge before adopting them.

The proposed ATF reading `B(33) - 40` gives 30, 28–29, 57 and 82 °C in those
four captures, respectively. There is no paired ATF reference. Compare with a
labelled scan reading from cold soak through warm-up, especially when intake
and transmission temperatures differ.

### Oxygen voltage and complementary words

Capture 06 supplies all ten oxygen comparisons. For each `2103` the checker
requires matching Mode 01 requests immediately before and after, in the same
cycle and within 0.5 seconds on each side. It compares the proposed voltage
with the interval between the two references. The last column gives the
largest distance beyond the nearer endpoint for readings outside that interval.

| Candidate | Formula in volts | Reference | Inside | Max outside |
|---|---|---|---|---|
| Upstream | `B(12) × 0.00521 − 0.2` | `0114` | 4/5 | 0.71 mV |
| Downstream | `B(22) × 0.00521 − 0.2` | `0115` | 2/5 | 3.81 mV |

Both gaps are below one 5 mV reference step. Fast voltage changes can occur
between requests. Test the fixed formulas on a new dedicated recording before
drawing conclusions. Broad one-take cycles can yield zero immediate brackets.

Separately, `W(27) + W(29) = 65535` in 31 of 31 `2103` replies. The two words
encode complementary values. Their meaning is unknown.

### Pressure correlation

In 90 `2102` replies, `W(12)` and the MAP candidate `W(14) / 256` have pooled
Pearson r = 0.99789. Capture 06 alone gives r = 0.998821 across 30 replies.
Small, narrow-range captures vary widely. Constant series give a null result.
The correlation leaves the units of `W(12)` and the MAP resolution unresolved.
