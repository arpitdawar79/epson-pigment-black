# Feeder command evidence

The mapping below was captured offline from the Epson L8180 vendor driver 13.50. The probe was a synthetic black rectangle converted by the installed driver with bidirectional communication disabled. There was no printer transmission. Only the observed PP payloads are retained here for public reproducibility.

| Feeder | PP payload (hex) |
| --- | --- |
| Auto Select | 00 01 ff |
| Cassette 1 | 00 01 01 |
| Cassette 2 | 00 01 02 |
| Rear Paper Feeder | 00 01 00 |
| Rear Paper Feed Slot | 00 02 00 |

The first cassette was captured using 5x7 stock. An invalid Cassette 1 / A4 selection fell back to Auto. Borderless A4 Cassette 2 retained its PP value. The rear feed slot uses a manual-feed paper size with a 20 mm bottom margin. The checked-in XML replaces the borrowed RX680 input slot profile for model 139 in the pinned upstream library.

This evidence establishes a command mapping. Community hardware reports should include printer model, firmware, selected feeder, physical tray used, and stock size. The unit suite verifies the independent observed constants against the actual generated native commands.
