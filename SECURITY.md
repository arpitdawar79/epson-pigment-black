# Security policy

The latest beta release is the supported version. The software handles private documents and sends raw network printer commands.

- Use a trusted local network and a printer you own or are authorized to use.
- Keep the local server bound to loopback. Treat its session URL as private. Never expose it via a public port, reverse proxy or remote tunnel.
- Prepared jobs and local printer configuration can contain sensitive artwork and addresses. Keep `output/` private. Verify the destination before confirming a print.
- Report security vulnerabilities privately through [GitHub Security Advisories](https://github.com/arpitdawar79/epson-pigment-black/security/advisories/new) where available. Do not post exploit details, private PDFs or session URLs in public issues.

Include a minimal reproduction, affected version and impact. The project is maintained on a best-effort basis.
