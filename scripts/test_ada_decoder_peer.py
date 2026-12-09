"""CPP-OMS-014R2: Ada Task101-106 broker attribution and independent decoder peer."""
import base64
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'scripts/cpp_oms_014'))
import ada_decoder_peer as peer_module  # noqa: E402
import ada_broker_identity  # noqa: E402
import qualification_broker  # noqa: E402

CORRECTED = qualification_broker.PINS[qualification_broker.CORRECTED]


def environment(selection=qualification_broker.CORRECTED):
    repo, revision, tree, lock = qualification_broker.PINS[selection]
    return {'AMS_GRA_QUALIFICATION_BROKER': selection, 'AMS_GRA_QUALIFICATION_BROKER_REPOSITORY': repo,
            'AMS_GRA_QUALIFICATION_BROKER_REVISION': revision, 'AMS_GRA_QUALIFICATION_BROKER_TREE': tree,
            'AMS_GRA_QUALIFICATION_BROKER_LOCK_SHA256': lock}


def masked(opcode, payload):
    key = b'\x01\x02\x03\x04'
    body = bytes(b ^ key[i % 4] for i, b in enumerate(payload))
    assert len(payload) < 126
    return bytes([0x80 | opcode, 0x80 | len(payload)]) + key + body


def read_frame(sock):
    header = sock.recv(2, socket.MSG_WAITALL)
    size = header[1] & 0x7F
    if size == 126:
        size = int.from_bytes(sock.recv(2, socket.MSG_WAITALL), 'big')
    return header[0] & 0x0F, sock.recv(size, socket.MSG_WAITALL) if size else b''


class FakeBroker:
    """Records upstream bytes; sends scripted unmasked frames downstream."""

    def __init__(self):
        self.listener = socket.create_server(('127.0.0.1', 0))
        self.port = self.listener.getsockname()[1]
        self.received = b''
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        self.sock, _ = self.listener.accept()
        request = b''
        while b'\r\n\r\n' not in request:
            request += self.sock.recv(4096)
        key = [line.split(b': ')[1] for line in request.split(b'\r\n') if line.startswith(b'Sec-WebSocket-Key')][0]
        accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
        self.sock.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                          b'Sec-WebSocket-Accept: ' + accept + b'\r\nSec-WebSocket-Protocol: owp\r\n\r\n')
        self.ready.set()
        while chunk := self.sock.recv(65536):
            self.received += chunk
        self.listener.close()


def client(url):
    port = int(url.rsplit(':', 1)[1].strip('/'))
    sock = socket.create_connection(('127.0.0.1', port), timeout=5)
    sock.sendall(b'GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                 b'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Protocol: owp\r\n'
                 b'Sec-WebSocket-Version: 13\r\n\r\n')
    response = b''
    while b'\r\n\r\n' not in response:
        response += sock.recv(1)
    assert b' 101 ' in response
    return sock


class Attribution(unittest.TestCase):
    def test_only_the_exact_selected_corrected_identity_is_accepted(self):
        with patch.dict(os.environ, environment(), clear=True):
            self.assertEqual(peer_module.require_corrected(*CORRECTED[1:3]), qualification_broker.CORRECTED)
            with self.assertRaises(ValueError):
                peer_module.require_corrected(*qualification_broker.PINS['candidate'][1:3])
        with patch.dict(os.environ, environment('candidate'), clear=True):
            with self.assertRaises(ValueError):
                peer_module.require_corrected(*qualification_broker.PINS['candidate'][1:3])
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                peer_module.require_corrected(*CORRECTED[1:3])

    def test_rejection_requires_category_member_path_and_lexical_facet(self):
        prefix = peer_module.rejection('Log', 'Log.MessageData.Data')
        good = prefix + ', detail: "value \'000\' is not a valid xs:hexBinary" }'
        self.assertTrue(good.startswith(prefix))
        for wrong in (good.replace('Invalid-Message', 'Illegal-State'), good.replace('Data"', 'Label"'),
                      good.replace('lexicalRepresentation', 'length'), '+OK'):
            self.assertFalse(wrong.startswith(prefix), wrong)
        with self.assertRaises(ValueError):
            peer_module.rejection('Log', 'LogMT.MessageData.Data')

    def test_every_negative_needs_a_path(self):
        with self.assertRaisesRegex(ValueError, 'exact rejected member path'):
            peer_module.broker_rejected_controls(None, None, None, None, 't', 'Log', [('odd-hex', {})], {}, [])

    def test_observer_must_stay_quiet(self):
        class Observer:
            def __init__(self, frame):
                self.frame = frame

            def recv(self, timeout):
                if self.frame is None:
                    raise TimeoutError
                return self.frame
        transcript = []
        peer_module.require_quiet(Observer(None), 'odd-hex', transcript)
        self.assertEqual(transcript[0]['label'], 'odd-hex-observer-quiet')
        with self.assertRaisesRegex(ValueError, 'observer received'):
            peer_module.require_quiet(Observer('MSG 77 {}'), 'odd-hex', [])

    def test_original_pin_drivers_do_not_load_the_peer(self):
        for task in (*range(101, 107), 110):
            text = (ROOT / f'scripts/task{task}/sleet.py').read_text()
            self.assertIn('if (REV, TREE) != ORIGINAL:' if task < 106 else
                          'if (admission.REV, admission.TREE) != ORIGINAL:', text)
            self.assertIn('attribution.require_corrected(', text)
            self.assertEqual(text.count('import ada_decoder_peer'), 1)


class HarnessIdentity(unittest.TestCase):
    ORIGINAL = ('e38f61d8ce0d75c8508434a52f2ed77c69cf6a3b', '7e705f4eb5f658957bd414b4abc8207311f3c1e4')

    def test_no_selector_keeps_the_original_pin(self):
        self.assertEqual(ada_broker_identity.sleet(*self.ORIGINAL, environ={}), self.ORIGINAL)
        pins = dict(aht='a', sleet=self.ORIGINAL[0])
        self.assertEqual(ada_broker_identity.pins(pins, environ={}), pins)

    def test_exact_corrected_request_selects_it(self):
        self.assertEqual(ada_broker_identity.sleet(*self.ORIGINAL, environ=environment()), CORRECTED[1:3])
        self.assertEqual(ada_broker_identity.pins(dict(aht='a', sleet=self.ORIGINAL[0]), environ=environment()),
                         dict(aht='a', sleet=CORRECTED[1]))

    def test_partial_mixed_or_other_profiles_fail_closed(self):
        partial = {'AMS_GRA_QUALIFICATION_BROKER': qualification_broker.CORRECTED}
        mixed = dict(environment(), AMS_GRA_QUALIFICATION_BROKER_TREE=self.ORIGINAL[1])
        for env in (partial, mixed, environment('candidate'), environment('baseline'),
                    {'AMS_GRA_QUALIFICATION_BROKER_REVISION': CORRECTED[1]}):
            with self.subTest(env=sorted(env)), self.assertRaises(ValueError):
                ada_broker_identity.sleet(*self.ORIGINAL, environ=env)

    def test_every_ada_harness_uses_the_single_selector(self):
        for path in ('scripts/task106/admission.py', 'scripts/task110/admission.py', 'scripts/task110/verify.py',
                     'scripts/task106_evidence.py'):
            self.assertIn('REV, TREE = ada_broker_identity.sleet(REV, TREE)', (ROOT / path).read_text(), path)
        self.assertIn('revision = ada_broker_identity.sleet(REV, None, checkout)[0]',
                      (ROOT / 'scripts/task100/real_sleet.py').read_text())
        for path in ('scripts/task111/qualify.py', 'scripts/task112/qualify.py', 'scripts/task115/build.py'):
            self.assertIn('PINS = ada_broker_identity.pins(PINS)', (ROOT / path).read_text(), path)


class Peer(unittest.TestCase):
    def test_relays_unchanged_and_injects_only_to_the_consumer_sid(self):
        broker = FakeBroker()
        peer = peer_module.DecoderPeer(broker.port)
        sock = client(peer.url)
        broker.ready.wait(5)
        upstream = masked(1, b'SUB 7 Log topic') + masked(1, b'PUB topic {"Log":{}}')
        sock.sendall(upstream)
        broker.sock.sendall(bytes([0x81, 3]) + b'+OK')
        self.assertEqual(read_frame(sock), (1, b'+OK'))
        text = peer.inject('Log', {'Data': '000'})
        self.assertEqual(text, 'MSG 7 ' + json.dumps({'Log': {'Data': '000'}}))
        self.assertEqual(read_frame(sock), (1, text.encode()))
        broker.sock.sendall(bytes([0x81, 9]) + b'MSG 7 {}x')
        self.assertEqual(read_frame(sock), (1, b'MSG 7 {}x'))
        sock.close()
        broker.thread.join(5)
        broker.sock.close()
        self.assertEqual(broker.received, upstream)  # byte-for-byte, nothing injected upstream
        with tempfile.TemporaryDirectory() as directory:
            report = peer.close(Path(directory))
            peer.require_clean(injected=1)
            self.assertEqual(json.loads((Path(directory) / 'decoder-peer.json').read_text()), report)
        self.assertEqual(report['sessions'][0]['consumer_commands'], ['SUB 7 Log topic', 'PUB topic <document>'])
        with self.assertRaisesRegex(ValueError, 'expected 2'):
            peer.require_clean(injected=2)

    def test_no_subscription_means_no_injection(self):
        broker = FakeBroker()
        peer = peer_module.DecoderPeer(broker.port)
        sock = client(peer.url)
        broker.ready.wait(5)
        with self.assertRaises(TimeoutError):
            peer.inject('Log', {}, timeout=0.3)
        sock.close()
        broker.thread.join(5)
        broker.sock.close()
        with tempfile.TemporaryDirectory() as directory:
            peer.close(Path(directory))
        peer.require_clean(injected=0)

    def test_forwarded_rejected_document_fails(self):
        peer = peer_module.DecoderPeer.__new__(peer_module.DecoderPeer)
        peer.condition = threading.Condition()
        session = peer_module._Session(1, None)
        session.forwarded = ['MSG 7 ' + json.dumps({'Log': {'Data': '000'}})]
        peer.sessions = [session]
        with self.assertRaisesRegex(ValueError, 'forwarded a document it rejected'):
            peer.require_not_forwarded('Log', [{'Data': '000'}])
        peer.require_not_forwarded('Log', [{'Data': '0G'}])


if __name__ == '__main__':
    unittest.main()