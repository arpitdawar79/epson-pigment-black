#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Parse the known Gutenprint stream, including raster payloads; fail closed."""
import argparse
import ctypes
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

try:
    _count = ctypes.CDLL(str(Path(__file__).with_name('libpigment_packbits.dylib'))).count_packbits
    _count.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t,
                       ctypes.POINTER(ctypes.c_size_t)]
    _count.restype = ctypes.c_ssize_t
except OSError:
    _count = None

PREAMBLE = b'\x00\x00\x00\x1b\x01@EJL 1284.4\n@EJL     \n'
PAREN_COMMANDS = {b'R', b'G', b'U', b'K', b'i', b'e', b'D', b'C', b'c', b'S', b'm', b'v', b'V', b'$'}
REMOTE_COMMANDS = {b'SN', b'PP', b'MI', b'JE', b'LD', b'JS', b'DR', b'LB', b'PH', b'ST', b'US', b'FP'}

def audit(data, expected_feeder=None, expected_direction=None, *, expected_media=None,
          expected_borderless=None, expected_dpi=None, observe=None):
    def need(offset, count):
        if count < 0 or offset + count > len(data):
            raise ValueError(f'Truncated stream at {offset}')
    if not data.startswith(PREAMBLE):
        raise ValueError('Unknown stream preamble')
    i = len(PREAMBLE)
    remote = False
    channels = Counter()
    nonzero = Counter()
    controls = Counter()
    paper_paths = []
    media_codes = []
    print_methods = []
    directions = []
    units, spacing = [], []
    ejects = 0
    body_start = body_end = None
    while i < len(data):
        if remote:
            if data[i:i+4] == b'\x1b\x00\x00\x00':
                remote = False
                i += 4
                continue
            need(i, 4)
            command = data[i:i+2]
            if command not in REMOTE_COMMANDS:
                raise ValueError(f'Unknown remote command {command!r} at {i}')
            size = struct.unpack_from('<H', data, i+2)[0]
            need(i+4, size)
            if command == b'PP':
                if size != 3: raise ValueError('Unknown PP paper-path format')
                paper_paths.append(data[i+4:i+4+size].hex())
            if command == b'MI':
                if size != 4 or data[i+4:i+6] != b'\x00\x01':
                    raise ValueError('Unknown media command format')
                media_codes.append(data[i+6])
            controls['remote:' + command.decode()] += 1
            i += 4 + size
            continue
        if data[i] in (13, 10, 12):
            ejects += data[i] == 12
            if data[i] == 12: body_end = i + 1
            i += 1
            continue
        need(i, 2)
        if data[i] != 27:
            raise ValueError(f'Unexpected byte at {i}')
        command = data[i+1:i+2]
        if command == b'@':
            controls['reset'] += 1
            i += 2
        elif command == b'U':
            need(i, 3)
            if data[i+2] not in (0,1): raise ValueError('Unknown print-direction setting')
            directions.append('bi' if data[i+2] == 0 else 'uni')
            controls['direction'] += 1
            i += 3
        elif command == b'(':
            need(i, 5)
            code = data[i+2:i+3]
            if code not in PAREN_COMMANDS:
                raise ValueError(f'Unknown extended command {code!r} at {i}')
            size = struct.unpack_from('<H', data, i+3)[0]
            need(i+5, size)
            payload = data[i+5:i+5+size]
            if code == b'm':
                print_methods.append(payload.hex())
                # Last setup command in this ESC/P2 driver. Parse only at
                # command boundaries so embedded marker bytes are harmless.
                body_start = i + 5 + size
            if code == b'U': units.append(payload.hex())
            if code == b'D': spacing.append(payload.hex())
            if observe is not None:
                observe(code, payload)
            if code == b'R':
                if payload != b'\x00REMOTE1':
                    raise ValueError('Unknown remote-mode entry')
                remote = True
            controls['ESC(' + code.decode()] += 1
            i += 5 + size
        elif command == b'i':
            need(i, 9)
            channel, compression, bits, width, lines = struct.unpack_from('<BBBHH', data, i+2)
            if bits not in (1, 2) or width < 1 or lines < 1:
                raise ValueError('Invalid raster header')
            expected = width * lines
            if expected > 50_000_000:
                raise ValueError('Raster block too large')
            i += 9
            nonzero_bytes = 0
            produced = 0
            decoded = bytearray() if observe is not None else None
            if compression == 0:
                need(i, expected)
                if decoded is not None:
                    decoded.extend(data[i:i+expected])
                nonzero_bytes = expected - data.count(b'\0', i, i+expected)
                i += expected
            elif compression == 1 and _count is not None and decoded is None and isinstance(data,bytes):
                count = ctypes.c_size_t()
                used = _count(data,len(data),i,expected,ctypes.byref(count))
                if used == -1: raise ValueError(f'Truncated stream at {i}')
                if used < 0: raise ValueError('PackBits raster overflow')
                nonzero_bytes = count.value
                i += used
            elif compression == 1:
                # PackBits: do not search raw bytes for command markers.
                while produced < expected:
                    need(i, 1)
                    code = data[i]
                    i += 1
                    if code == 128:
                        continue
                    amount = code + 1 if code < 128 else 257 - code
                    if produced + amount > expected:
                        raise ValueError('PackBits raster overflow')
                    if code < 128:
                        need(i, amount)
                        if decoded is not None:
                            decoded.extend(data[i:i+amount])
                        nonzero_bytes += amount - data.count(b'\0', i, i+amount)
                        i += amount
                    else:
                        need(i, 1)
                        if decoded is not None:
                            decoded.extend(data[i:i+1] * amount)
                        nonzero_bytes += amount * (data[i] != 0)
                        i += 1
                    produced += amount
            else:
                raise ValueError(f'Unsupported raster compression {compression}')
            channels[channel] += 1
            nonzero[channel] += nonzero_bytes
            if channel != 0:
                raise ValueError(f'Non-pigment raster channel {channel} encountered')
            if observe is not None:
                observe(b'raster', (bits, width, lines, decoded))
        else:
            raise ValueError(f'Unknown ESC command {command!r} at {i}')
    if remote or not channels or not nonzero[0] or ejects != 1:
        raise ValueError('Expected a complete, nonblank, one-page pigment-channel stream')
    if expected_feeder is not None:
        from feeders import FEEDERS
        expected = FEEDERS[expected_feeder][2]
        if paper_paths != [expected]:
            raise ValueError(f'Feeder command mismatch: expected {expected_feeder} PP={expected}; got {paper_paths}')
    if expected_direction is not None and directions != [expected_direction]:
        raise ValueError(f'Print direction mismatch: expected {expected_direction}; got {directions}')
    if expected_media is not None and media_codes != [{'plain':0,'matte':5}[expected_media]]:
        raise ValueError(f'Media mismatch: expected {expected_media}, got {media_codes}')
    if expected_borderless is not None:
        if any(controls[cmd] != int(expected_borderless) for cmd in ('remote:FP','remote:US')):
            raise ValueError('Border commands differ from the planned page mode')
    if expected_dpi is not None:
        # ESC ( U sets movement units, ESC ( D the nozzle and dot spacing.
        expected = {360: (['1010108016'],['40385028']), 720: (['0808088016'],['40385014'])}
        if (units,spacing) != expected.get(expected_dpi):
            raise ValueError(f'Raster units or spacing differ from {expected_dpi} DPI')
    framing = None
    # Only the known simplex driver format is eligible for shared setup.
    # An unfamiliar but otherwise valid page remains a standalone job.
    trailer = b'\x1b@\x1b(R\x08\x00\x00REMOTE1LD\x00\x00JE\x01\x00\x00\x1b\x00\x00\x00'
    if (body_start and body_start < body_end and len(print_methods)==1
            and data[body_start:body_start+3]==b'\x1b(v'
            and data[body_end:]==trailer and controls['remote:JE']==1
            and controls['reset']==3 and controls['ESC(R']==2):
        framing = dict(start=body_start,end=body_end,setup=data[:body_start].hex(),
                       trailer=trailer.hex())
    return {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data),
            'framing':framing,
            'raster_packets_by_channel': dict(channels),
            'nonzero_raster_bytes_by_channel': dict(nonzero),
            'page_ejects': ejects, 'controls': dict(controls), 'paper_path_payloads_hex':paper_paths,
            'printing_direction_commands':directions,
            'units_hex':units, 'spacing_hex':spacing,
            'media_codes':media_codes, 'print_method_hex':print_methods,
            'result': 'All decoded raster packets target channel 0 only',
            'scope': 'Command-stream audit; physical ink use and firmware maintenance are unverified'}

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stream')
    args = p.parse_args()
    print(json.dumps(audit(Path(args.stream).read_bytes()), indent=2))
