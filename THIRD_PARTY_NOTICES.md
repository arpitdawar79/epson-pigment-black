# Third-party software and licensing

Pigment application sources, documentation and original examples are made available under AGPL-3.0-or-later by the project copyright holders. The Gutenprint-linked C renderer and the replacement input slot XML use GPL-2.0-or-later as indicated in their source headers. Upstream components retain their own copyright, licensing terms and notices.

The release installer contains Pigment source code only. It downloads the following third-party dependencies from their upstream source/package distributors and builds the native components locally. No Epson proprietary driver or captured print files are redistributed.

| Component | Version or source | License information |
| --- | --- | --- |
| Gutenprint experimental fork | [sliedes/gutenprint](https://github.com/sliedes/gutenprint/commit/ef2690a47e495c48bf6b61843d262f7e10f348e3), model 139 | [Upstream COPYING](https://github.com/sliedes/gutenprint/blob/ef2690a47e495c48bf6b61843d262f7e10f348e3/COPYING), GPL-2.0-or-later as stated in relevant files |
| PyMuPDF / MuPDF | [PyMuPDF 1.28.2](https://pypi.org/project/PyMuPDF/1.28.2/) | [AGPL-3.0 or commercial](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright), used under AGPL |
| Pillow | [12.3.0](https://pypi.org/project/Pillow/12.3.0/) | [Pillow license](https://github.com/python-pillow/Pillow/blob/main/LICENSE) |
| NumPy | [2.5.3](https://pypi.org/project/numpy/2.5.3/) | [BSD-3-Clause and bundled notices](https://github.com/numpy/numpy/blob/main/LICENSE.txt) |

Gutenprint source and the feeder mapping patch are obtained/built by the published scripts. The experimental raw-channel workflow derives from [sliedes/gutenprint's ET-8550 work](https://sourceforge.net/p/gimp-print/feature-requests/743/); credit to its contributor and the Gutenprint community. The original GPL v2 text is included in [licenses/GPL-2.0.txt](licenses/GPL-2.0.txt). The complete AGPL v3 text is included as [LICENSE](LICENSE).

Before distributing any prebuilt binary, ensure the complete corresponding source of the distributed copyleft components, build scripts and relevant notices are available under their applicable terms. The current source installer avoids bundling Python wheels or compiled third-party libraries.

Epson and EcoTank are trademarks of their respective owners. Product names identify compatibility. Pigment is an independent community project.
