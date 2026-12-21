# Architecture

```text
Mac AppKit / WebKit window (Swift)
        ↓ local authenticated HTTP session
Studio server (Python)
        ↓ PDF snapshots, validation and settings
PDF layout / rasterizer (PyMuPDF and Pillow)
        ↓ grayscale canvas, raw K lookup
Native renderer (C and pinned Gutenprint)
        ↓ individual ESC/P2 streams
Pigment channel + geometry/command audit
        ↓ reviewed compatible groups
Raw TCP printer connection
```

The native renderer is a CPU-only process and has no network access code. Every page starts from a fixed PDF points-to-dots mapping, including 72 points per inch. The white-margin check tests full-resolution ink bounds before and after tone mapping. Native output uses K channel 0 with the other raw channels zero. The audit parser independently interprets command boundaries and PackBits raster data. An optional C helper accelerates counting without modifying the stream.

The batch composer uses only parsed setup, raster, form-feed and trailer boundaries. Compatible sheets have identical setup and end commands. Tests compare the composed stream with the native multi-page Gutenprint output. The sender verifies hashes and re-audits each distinct file before connecting, and retains up to 128 MiB of verified page data for copies.

## Source build

`setup.sh` creates the source-local Python environment and installs exact package versions. `build_pigment_renderer.sh` downloads and verifies the Gutenprint source at commit `ef2690a47e495c48bf6b61843d262f7e10f348e3`, applies the input slot XML mapping, builds the library locally and links the renderer. The source revision and checksum are part of the build script. `build_studio.sh` compiles and locally signs the Mac launcher.

The local runtime, native dependencies, printer configurations, prepared jobs and captures are excluded from Git. A fresh checkout should pass the tests after setup without having any printer or user PDFs.

The original developer measured an older four-page, two-copy A4 label job before and after batch and local audit optimizations. Local preparation decreased from 34.57 to 14.78 seconds, and simulated transport preparation from 9.94 to 0.08 seconds. Complete page files were byte-identical and the combined stream matched Gutenprint's Job mode output. Hardware speed gains were not measured. Runtime depends on artwork and machine.
