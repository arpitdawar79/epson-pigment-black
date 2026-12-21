# Printing guide

Pigment targets the Epson L8180. Select a printer address using the toolbar; find it on the printer network status page. When in doubt, use the matching physical paper setting on the printer and choose a single calibration sheet first.

## Settings

| Control | Behavior |
| --- | --- |
| Quality | Standard (1×), Smooth (default, 2×), Fine (4×) Gutenprint pass scheduling |
| Media | Matte (default) or plain profile |
| Resolution | 720 DPI (default) or 360 DPI |
| Direction | Bidirectional (default) or unidirectional for alignment experiments |
| Ink drive | 50% starting value, range 0.002–1.0. Compares raw K channel drive, independent of tank level. |
| Margin selection | Auto prefers white margins when all visible ink fits at full resolution; otherwise borderless. |
| Scale | 100% at the PDF's selected box. Fit and arbitrary rescaling are rejected. |
| Calibration | X/Y correction and placement offsets for measured physical variation |
| Paper | A4, A3, A3+, Letter, 4x6, 5x7 or custom dimensions in mm |
| Box | Media, crop, trim or bleed |
| Batch | Automatic compatible-sheet grouping or a separate printer job for each sheet |
| Pages | 1-based ranges and lists, all, odd/even, reverse, copies and collate |

Automatic paper size chooses the smallest supported sheet with space for the artwork. Set an explicit size whenever paper stock is fixed.

## Feeders

| Option | Paper path |
| --- | --- |
| auto | Real printer Auto Select, chooses among local trays |
| cassette1 | Upper cassette, supported 4x6 and 5x7 |
| cassette2 | Lower cassette, up to A4/Letter |
| rear | Rear paper feeder |
| rear-slot | Rear single-sheet feed slot (20 mm bottom margin, no borderless) |

These PP command mappings were observed in offline L8180 vendor-driver output. See [feeder notes](FEEDERS.md).

## Exact-size labels and edge quality

Use `paper=A4` with A4 stock. The renderer positions the artwork at 100% and checks every printable pixel, including faint cut marks. The review preview uses the final rendered sheet geometry. The borderless command uses no software expansion. Keep in mind that the printer can still introduce registration differences.

Print the size chart separately using each feeder, stock and margin setting you use in production. Measure the square and the longer rulers between line centers after drying. For an uncorrected 100 mm X ruler measuring 99.8 mm, set X correction to 100 × 100 / 99.8 = 100.2004%. Repeat for Y and reprint to confirm. Use offsets only for measured position errors.

Light leading/trailing bands can occur around the reduced-quality edges of a borderless sheet. Try automatic margins, the edge comparison chart, and measured head alignment. Compare ink drives using the density chart. Reducing ink density, DPI or pass count may affect print quality. Combined jobs preserve page raster bytes, but feed and drying remain hardware-dependent. If a multi-sheet run changes registration, use **Advanced settings → Multiple sheets → Separate job per sheet** and compare.

## Multi-page efficiency

Each compatible group shares one printer setup and final reset, with one form feed per sheet. Switching margin configurations or using the single-sheet rear feed slot starts a new group. Requested order is preserved, and all groups share one TCP connection. Repeated copies reuse the same verified raster file.

The review screen reports how many jobs will be sent. A successful send indicates TCP transmission only. Check the printer display for physical output and cancel there if necessary. Pigment never retries a failed transmission automatically.

## Offline preflight

```bash
./print_black.sh file=examples/demo-labels.pdf pages=all paper=A4 preflight_only=yes
./print_black.sh file=examples/demo-labels.pdf page=1 paper=A4
./print_black.sh --list-feeders
```

The second command writes ESC/P2 files, PNG previews and a job manifest in `output/jobs/`. Inspect them before sending. Use `--help` for all controls. No print is sent without an explicit submission flag.

References: [Epson L8160/L8180 User's Guide](https://files.support.epson.com/docid/cpd5/cpd59881.pdf), [Gutenprint developer manual](https://gimp-print.sourceforge.io/gutenprint-developer-manual.pdf), [Experimental ET-8550 driver discussion](https://sourceforge.net/p/gimp-print/feature-requests/743/).
