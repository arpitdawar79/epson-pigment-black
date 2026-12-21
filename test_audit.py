# SPDX-License-Identifier: AGPL-3.0-or-later
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from audit_escp2 import PREAMBLE, audit

def stream(channel=0, compression=0, payload=b'\x01', width=1):
    header = b'\x1bi' + struct.pack('<BBBHH', channel, compression, 1, width, 1)
    return PREAMBLE + b'\x1b@' + header + payload + b'\x0c'

class AuditTests(unittest.TestCase):
    def test_direction_is_verified_without_searching_raster_payload(self):
        for name,value in [('bi',0),('uni',1)]:
            data=stream().replace(PREAMBLE,PREAMBLE+b'\x1bU'+bytes([value]),1)
            self.assertEqual(audit(data,expected_direction=name)['printing_direction_commands'],[name])
            with self.assertRaises(ValueError): audit(data,expected_direction='uni' if name=='bi' else 'bi')
        with self.assertRaises(ValueError): audit(stream(),expected_direction='bi')
        fake=stream(payload=b'\x1bU\0',width=3)
        with self.assertRaises(ValueError): audit(fake,expected_direction='bi')
        with self.assertRaises(ValueError): audit(stream().replace(PREAMBLE,PREAMBLE+b'\x1bU\x02',1))

    def test_pigment_channel(self):
        self.assertEqual(audit(stream())['raster_packets_by_channel'], {0: 1})

    def test_feeder_commands_must_match_exactly(self):
        from feeders import FEEDERS
        for name,(_,_,hex_payload,_) in FEEDERS.items():
            remote=b'\x1b(R\x08\x00\x00REMOTE1PP\x03\x00'+bytes.fromhex(hex_payload)+b'\x1b\0\0\0'
            data=stream().replace(PREAMBLE,PREAMBLE+remote,1)
            self.assertEqual(audit(data,expected_feeder=name)['paper_path_payloads_hex'],[hex_payload])
            other='rear' if name != 'rear' else 'auto'
            with self.assertRaises(ValueError): audit(data,expected_feeder=other)
            duplicate=stream().replace(PREAMBLE,PREAMBLE+remote*2,1)
            with self.assertRaises(ValueError): audit(duplicate,expected_feeder=name)
        with self.assertRaises(ValueError): audit(stream(),expected_feeder='auto')

    def test_pp_marker_inside_raster_cannot_select_feeder(self):
        payload=b'PP\x03\x00\x00\x01\xff'
        with self.assertRaises(ValueError): audit(stream(payload=payload,width=len(payload)),expected_feeder='auto')

    def test_other_channels_rejected_even_when_blank(self):
        for channel in (1, 2, 4, 16, 64):
            with self.subTest(channel=channel), self.assertRaises(ValueError):
                audit(stream(channel=channel, payload=b'\x00'))

    def test_markers_inside_raster_are_data(self):
        self.assertEqual(audit(stream(payload=b'\x1bi\x40', width=3))['raster_packets_by_channel'], {0: 1})

    def test_packbits(self):
        report = audit(stream(compression=1, payload=b'\xfe\x01', width=3))
        self.assertEqual(report['nonzero_raster_bytes_by_channel'], {0: 3})

    def test_truncation_and_overflow_rejected(self):
        with self.assertRaises(ValueError):
            audit(stream()[:-1])
        with self.assertRaises(ValueError):
            audit(stream(compression=1, payload=b'\xfe\x01', width=2))

    def test_unknown_and_maintenance_commands_rejected(self):
        with self.assertRaises(ValueError):
            audit(stream() + b'\x1b?')
        remote_clean = b'\x1b(R\x08\x00\x00REMOTE1CH\x00\x00\x1b\x00\x00\x00'
        with self.assertRaises(ValueError):
            audit(stream() + remote_clean)

    def test_prepared_label_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            pgm = Path(tmp)/'test.pgm'
            pgm.write_bytes(b'P5\n16 16\n255\n' + bytes([128])*256)
            renderer = Path(__file__).parent/'pigment_raster'
            data = subprocess.check_output([str(renderer), '--dpi', '360', str(pgm)])
            report = audit(data, expected_dpi=360)
            self.assertEqual(set(report['raster_packets_by_channel']), {0})
            self.assertEqual(report['page_ejects'], 1)

if __name__ == '__main__':
    unittest.main()
