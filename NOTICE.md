# Licensing and provenance

- `tools/`, `tests/`, setup and CI files: MIT, copyright 2026 Okan Burcak.
- `data/`, `evidence/`, `docs/` and README: CC BY-SA 4.0. Independently measured research contributions by Okan Burcak; OBDb-derived material is identified below. Retain attribution and indicate modifications when sharing adaptations.
- Full CC BY-SA text: `LICENSES/CC-BY-SA-4.0.txt`.

`data/i30-2009-commands.json` adapts OBDb Hyundai-i30's 2009 supported command list, merging duplicates and preserving signal identifiers. Source commit:
`f7dcde298093d641390a8294ac5c5b9aaa82b4fa`.

Vehicle signal definitions/command-list material adapted from the
[OBDb](https://github.com/OBDb/Hyundai-i30), by OBDb contributors, licensed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Source: [2009 supported commands](https://github.com/OBDb/Hyundai-i30/blob/f7dcde298093d641390a8294ac5c5b9aaa82b4fa/tests/test_cases/2009/command_support.yaml).

The empirical byte mappings in `data/pid-definitions.json` were investigated using vehicle captures and comparisons against standard OBD readings. They are not presented as official Hyundai definitions or as independently rediscovered OBDb content. The project used OBDb to select known read requests and retains that provenance. No Hyundai firmware, dealer database, service-manual text or pyOBD application code is bundled.

pyserial is a runtime dependency, distributed separately under its BSD licence:
https://github.com/pyserial/pyserial/blob/master/LICENSE.txt

OBDb asks builders using its data to contact obdb@clutch.engineering and join
https://discord.gg/AdJNJqF5vC before launching a product. This is a project request,
separate from the CC licence conditions. No message has been sent on the owner's behalf.

Hyundai is a trademark of its respective owner. This independent project has no
manufacturer affiliation or endorsement. Licence labels are not a legal warranty.

## Exploratory field checks

Signal formula data in `tools/check-i30-candidates.py` and `docs/findings.md`
adapt [Hyundai-i30 definitions by OBDb contributors](https://github.com/OBDb/Hyundai-i30/blob/02186a103411e5d4edfa976cff70468c1eceafaf/signalsets/v3/default.json)
under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
The signal data and adaptations retain that license. The Python implementation
is MIT. See also the [Pelican i30 parameter catalog](https://pelican.clutch.engineering/cars/hyundai/i30/parameters).

- The `I30_TURBINE_SPD`, `I30_TQ_CONV_SLIP` and `I30_ATF_T_7E0` leads come
  from the `7E0` version of `21A0`. The checker tests them on the observed
  `7E1` layout using little-endian speed and slip words.
- The `I30_OXYGEN_SENSOR_11` and `I30_OXYGEN_SENSOR_21` scales come from
  `2102`. Here they are tested on `2103` data offsets 12 and 22.

The published captures provide the observations. These adaptations do not
establish OBDb support for this vehicle.

The 2009 comparison in `docs/findings.md` summarizes [OBDb contributors' Hyundai-i30 test cases](https://github.com/OBDb/Hyundai-i30/tree/02186a103411e5d4edfa976cff70468c1eceafaf/tests/test_cases/2009)
under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
It groups responses by request and compares their lengths and initial data
bytes with capture 04.
