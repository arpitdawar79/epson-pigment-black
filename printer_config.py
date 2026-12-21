# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validate a user-selected raw TCP printer endpoint."""
import ipaddress
import re


def validate_endpoint(host, port, *, required=False):
    if not isinstance(host, str):
        raise ValueError("Enter a printer hostname or IP address.")
    host = host.strip()
    if not host and required:
        raise ValueError("Configure a printer address before sending a job.")
    if host:
        try:
            ipaddress.ip_address(host)
        except ValueError:
            labels = host.rstrip('.').split('.')
            if len(host) > 253 or any(
                not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label)
                for label in labels
            ):
                raise ValueError("Use a hostname or IP address without a URL or port.")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("The printer port must be an integer between 1 and 65535.")
    return host, port
