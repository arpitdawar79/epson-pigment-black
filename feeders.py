# SPDX-License-Identifier: AGPL-3.0-or-later
"""L8180 source names and PP payloads captured from its installed Epson driver.

See docs/FEEDERS.md. These are command evidence, not a
physical feed test. PPD option numbers are not the printer's PP byte values.
"""
FEEDERS = {
    'auto': ('Auto', 'Auto Select', '0001ff', '11'),
    'cassette1': ('Cassette1', 'Cassette 1 (upper, small photo sheets)', '000101', '2'),
    'cassette2': ('Cassette2', 'Cassette 2 (lower)', '000102', '3'),
    'rear': ('Rear', 'Rear Paper Feeder', '000100', '0'),
    'rear-slot': ('RearSlot', 'Rear Paper Feed Slot (straight-through, one sheet)', '000200', '11'),
}

def feeder_name(value):
    import argparse
    key = value.strip().lower().replace('_', '-').replace(' ', '-')
    aliases = {'auto-select':'auto', 'cassette-1':'cassette1', 'cassette-2':'cassette2',
               'rear-feeder':'rear', 'rear-paper-feeder':'rear',
               'rear-paper-feed-slot':'rear-slot', 'rear-feed-slot':'rear-slot'}
    key = aliases.get(key, key)
    if key not in FEEDERS:
        raise argparse.ArgumentTypeError('Choose auto, cassette1, cassette2, rear, or rear-slot. '
                                         'front is ambiguous; choose a numbered cassette.')
    return key
