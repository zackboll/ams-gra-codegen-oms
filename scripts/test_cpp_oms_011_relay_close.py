"""Controls for the CPP-OMS-011 passive relay's exact Close expectations."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests/cpp-lacal'))
from verified_wss import verify_relay_close


class RelayClose(unittest.TestCase):
    def test_original_and_corrected_broker(self):
        close = dict(opcode=8, bytes=2, text='03e8')
        wrong = dict(close, text='03e9')
        for reciprocal, client, broker, valid in (
                (False, [close], [], True),
                (False, [close], [close], False),
                (True, [close], [close], True),
                (True, [close], [], False),
                (True, [close], [wrong], False),
                (True, [close], [close, close], False),
                (True, [close, close], [close], False),
                (False, [], [], False)):
            with self.subTest(reciprocal=reciprocal, client=client, broker=broker):
                wire = dict(client=dict(frames=client), broker=dict(frames=broker))
                if valid:
                    verify_relay_close(wire, reciprocal)
                else:
                    with self.assertRaises(AssertionError):
                        verify_relay_close(wire, reciprocal)