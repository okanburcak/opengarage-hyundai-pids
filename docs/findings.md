# Findings and applicability

The supplied vehicle description is Hyundai i30 FD, model year 2010, 1.6 CVVT,
automatic, with an LPG conversion. Model/engine details are owner-reported, not VIN
verified. Captures include petrol, LPG and fuel-unconfirmed conditions. Do not infer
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
