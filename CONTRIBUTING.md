# Contributing

Thanks for helping improve pigment-black printing on the Epson L8180.

- Open an issue first for printer protocol changes, paper-feed changes or support for a new model.
- Build using the README instructions. Use `source venv/bin/activate` before installing any Python packages.
- Run `python -m unittest -q` from that environment. Keep tests free of printer traffic and private artwork. Regression tests for printer commands should inspect exact decoded raster and setup data.
- Keep actual size, channel auditing and explicit print review intact.
- Include the model, firmware, OS architecture and relevant settings when reporting hardware behavior. Share synthetic artwork or a minimal reproduction. Redact local addresses, document names, network identifiers and print-job files.
- Submit a pull request with a summary and tests. By contributing, you agree to license your contribution under the license applicable to the modified files. Only submit material you have rights to share.

Please be respectful, constructive and patient with hardware-specific reports.
