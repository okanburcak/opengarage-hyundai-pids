# Methodology

1. **Preserve the transport evidence.** Keep commands, target ECU, original ASCII,
   raw serial bytes, acquisition times and complete-prompt status. Reassemble CAN
   ISO-TP first/consecutive frames using sequence numbers and declared lengths.
   Never fill missing bytes with zeros. Reject malformed, truncated, ambiguous,
   wrong-ECU or mismatched service/PID replies.
2. **Establish reference values.** Standard Mode 01 formulas provide an independently
   specified comparison channel, not an independent physical sensor calibration.
   New captures bracket Hyundai blocks with references. Samples are sequential.
   Bracket agreement is descriptive, not proof that an unknown signal stayed
   between the two reference endpoints throughout that time.
3. **State hypotheses explicitly.** Offsets begin at the first byte after 61 xx.
   Record width, endianness, scale, offset, units and candidate alternatives.
   `find-hyundai-fields.py` searches fixed plausible scales and compares RMSE with
   a constant predictor. It uses a three-second reference window. Multiple testing,
   shared ECU sources and narrow operating ranges can create accidental matches.
4. **Separate discovery and confirmation.** A dedicated trim recording was held out
   from the initial LTFT/STFT discovery. Do not count repeated stable idle readings
   as broad-condition validation. A changed calibration or vehicle needs new checks.
5. **Publish uncertainty and provenance.** Data definitions are candidates even when
   exact over available samples. Identify legacy ownership uncertainty, absent
   bytes, unsupported requests and missing applicability metadata. Only adoption
   into more vehicles and varied known conditions can support wider claims.

`decode-hyundai.py` outputs differences from the nearest preceding reference in the
same cycle and, if available, distance outside the surrounding reference interval.
Its decoder summary has no universal maximum timing gap; inspect the recorded
separations. The exploratory ranker's three-second filter is a separate policy.
Offsets/lengths are checked, and unrecognised layouts are not guessed.

Published evidence has original sample times and diagnostic frames but removes
local serial identity, personal paths and unrelated metadata. VIN-reading files,
firmware, screenshots and raw live-data CSV sessions are not bundled. Machine
readable provenance is in evidence/index.json and data/i30-2009-commands.json.
