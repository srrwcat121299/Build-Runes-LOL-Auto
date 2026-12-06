import struct
import unittest

from lolrunes.rtss_fps import read_game_sample


class RtssTests(unittest.TestCase):
    def test_reads_only_the_league_process_and_converts_microseconds(self):
        stride = 9200
        data = bytearray(40 + stride * 2)
        struct.pack_into('<5I', data, 0, 0x52545353, 0x20014, stride, 40, 2)
        for offset, name, pid in ((40, b'browser.exe', 1), (40 + stride, b'C:\\Riot\\League of Legends.exe', 42)):
            struct.pack_into('<I', data, offset, pid)
            data[offset + 4:offset + 4 + len(name)] = name
            struct.pack_into('<4I', data, offset + 268, 7000, 8000, 144, 6800)
        slot = 40 + stride
        struct.pack_into('<4I', data, slot + 300, 100, 850, 1314, 1710)
        struct.pack_into('<I', data, slot + 5024, 1462)
        struct.pack_into('<I', data, slot + 9180, 732)
        pid, sample = read_game_sample(data, 8500)
        self.assertEqual(pid, 42)
        self.assertEqual(sample, {'average': 131.4, 'realtime': 146.2, 'minimum': 85.0, 'maximum': 171.0, 'low01': 73.2, 'frametime': 6.8})
        struct.pack_into('<I', data, slot + 300, 0)
        self.assertEqual(read_game_sample(data, 8500)[1], {'realtime': 146.2, 'frametime': 6.8})
        self.assertIsNone(read_game_sample(data, 10001))
        self.assertIsNone(read_game_sample(data[:400], 8500))
