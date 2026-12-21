# Epson Pigment Black · Pigment

**Pigment-black PDF printing for Epson EcoTank L8180, with actual-size labels and a Mac print studio.**

Pigment is an independent open-source project for people who need sharper black text, matte inkjet labels, and predictable cutting dimensions. It produces audited K-channel ESC/P2 raster streams through an experimental Gutenprint driver and sends them directly to an explicitly configured network printer.

[![macOS build and tests](https://github.com/arpitdawar79/epson-pigment-black/actions/workflows/test.yml/badge.svg)](https://github.com/arpitdawar79/epson-pigment-black/actions/workflows/test.yml) [![License: AGPL v3](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)](LICENSE)

[Download the macOS beta](https://github.com/arpitdawar79/epson-pigment-black/releases/tag/v0.1.0) · [Report an issue](https://github.com/arpitdawar79/epson-pigment-black/issues)

![Pigment Studio showing original demonstration label artwork](docs/studio.png)

## Features

- Native macOS window with PDF thumbnails, zoom, page ranges, copies and saved presets.
- Audit of every raster packet to require pigment K channel 0, together with print media, feeder, border mode and resolution checks.
- Actual-size printing at 360 or 720 DPI. Automatic white-margin selection per page, with borderless fallback and zero software enlargement.
- Plain and matte stock, five feeder modes, uni/bidirectional head travel, three pass schedules, raw black ink drive and tone controls.
- Trim/bleed/crop boxes, offsets, rotation, alignment crosses, axis corrections and calibration sheets.
- Multi-sheet printer jobs for compatible consecutive pages, parallel native preparation and reuse of verified page data for copies.
- Local history, prepared sheet previews, review before transmission, and a standalone command-line interface.

## Compatibility and limitations

| Item | Initial beta |
| --- | --- |
| Printer | Epson EcoTank L8180 (experimental direct network printing) |
| Related model | ET-8550 experimental Gutenprint profile is the basis of the renderer. ET-8550 hardware is unverified in this project. |
| Operating system | macOS, Apple silicon tested locally. Intel builds are experimental. |
| Connection | Trusted local network, TCP raw printing (usually port 9100) |
| Artwork | Unlocked PDFs, grayscale output, single-sided sheets |

The L8180 has been used physically by the original developer. The community release is tested against the renderer and simulated network printer; results across firmware, media and feeders are still to be established. The channel audit verifies commands, not ink tank consumption or printhead behavior. Maintenance can consume other inks. Physical cut-size accuracy, print density, feed consistency and drying depend on the printer and stock. Always calibrate before production. This project installs no printer firmware, replaces no Epson driver and has no affiliation with Epson.

## Install on macOS

The beta download is a **source-build installer ZIP**. It includes the app source and build script, and builds the actual executable and Mac app locally. This avoids requiring a downloaded, unnotarized prebuilt binary.

Prerequisites:

1. Install Apple Command Line Tools if necessary using `xcode-select --install`.
2. Install [Homebrew](https://brew.sh/) and run:

   ```bash
   brew install python@3.14 autoconf automake libtool gettext glib pkgconf
   ```

3. Unzip the release in a permanent location with no spaces in the path, such as `~/Applications/epson-pigment-black`. Open Terminal in that folder and run:

   ```bash
   ./setup.sh
   ```

   You can also double-click `Install.command` in Finder. The installer creates and activates the project virtual environment, installs pinned Python packages, verifies the pinned Gutenprint archive hash, builds its local renderer and installs `~/Applications/Pigment.app`.

4. Launch Pigment from Finder. Use **Epson L8180** in the toolbar to enter your printer hostname or IP address and raw port, then save. Open your PDF and select **Review print**. Inspect the output before pressing **Print**.

Keep the source folder in place. The Mac launcher uses its locally built runtime. If you move the folder, rerun the setup script. The app is locally ad-hoc signed; a downloadable Developer ID signed/notarized, self-contained application is planned separately.

Alternatively, clone the source:

```bash
git clone https://github.com/arpitdawar79/epson-pigment-black.git
cd epson-pigment-black
./setup.sh
```

## First print

Open [the included demonstration PDF](examples/demo-labels.pdf). Choose A4 and matte or plain depending on your actual stock. Select the correct feeder and review one page. The review shows artwork dimensions, margin mode, pigment channel audit and printer job count. Only the final Print action sends bytes.

<details>
<summary>View a prepared three-copy job with one printer setup</summary>

![Review print with verified pigment channel, dimensions, and combined printer job](docs/review.png)

</details>

For cut-to-size work, print a calibration chart from the Calibration menu, measure the 100 mm rulers between line centers, calculate per-axis corrections, and verify a second sample. Read the [printing guide](docs/PRINTING.md) for feed and quality options.

## Command line

```bash
# Prepare a job (no printer required)
./print_black.sh file=examples/demo-labels.pdf page=1,2 copies=3 paper=A4

# Send to your own printer after checking the dry run
./print_black.sh file=examples/demo-labels.pdf page=1 paper=A4 host=192.0.2.10 print=yes

# Print a calibration chart after replacing the example address
./print_black.sh calibration=yes paper=A4 host=192.0.2.10 print=yes

./print_black.sh --help
```

Replace the documentation-only IP address with your own printer address. The GUI saves the selected address locally. CLI users can also set `PIGMENT_PRINTER_HOST` and `PIGMENT_DEFAULT_PDF` in their environment.

## Privacy and safety

Documents stay on the Mac. The local web server binds to loopback, uses a fresh session URL, and requires a reviewed job before sending. There is no cloud upload, telemetry or account requirement. Prepared files, including artwork and printer addresses, are kept in the ignored `output/` directory. Treat these as private. The printer transport is raw TCP, so use your own trusted network. See [Security](SECURITY.md).

## Developers

```bash
source venv/bin/activate
python -m unittest -q test_audit test_batch test_print_controls test_studio
python studio_server.py
```

The native renderer uses an explicit Gutenprint revision and feeder profile. Tests generate their own PDFs and mock printer connections. See [architecture and build notes](docs/ARCHITECTURE.md), the [contribution guide](CONTRIBUTING.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

## License

Pigment application code is licensed under **AGPL-3.0-or-later**. The native Gutenprint-derived components retain their GPL-2.0-or-later license. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md) for the exact dependency versions and source locations.

Contributions, test results from real printers, and improvement suggestions are welcome.
