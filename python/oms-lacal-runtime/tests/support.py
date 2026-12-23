"""Qualification always generates actual models/API/codecs with the production CLI."""
import importlib
from contextlib import asynccontextmanager
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
OAM = 'https://www.vdl.afrl.af.mil/programs/oam'
sys.path.insert(0, str(ROOT / 'scripts'))
import qualification_broker


def sleet_identity(pinned):
    """The [revision, tree] a Sleet test requires: its own production pin.

    CPP-OMS-014 (test-only): another broker is accepted only when explicitly and
    exactly identified through scripts/qualification_broker.py. The caller's
    revision, tree and clean-checkout assertions are unchanged.
    """
    request = qualification_broker.requested()
    if request is None:
        return pinned
    qualification_broker.verify_installed(request[0], Path(os.environ['AMS_GRA_SLEET_BIN']))
    return list(request[2:])


def corrected_sleet():
    request = qualification_broker.requested()
    if request is None:
        return False
    qualification_broker.verify_installed(request[0], Path(os.environ['AMS_GRA_SLEET_BIN']))
    return request[0] == qualification_broker.CORRECTED


@asynccontextmanager
async def raw_observer(port, service, element, topic):
    import asyncio
    import json
    from websockets.asyncio.client import connect

    async with connect(f'ws://127.0.0.1:{port}', subprotocols=['owp']) as peer:
        async with asyncio.timeout(5):
            if peer.subprotocol != 'owp':
                raise ValueError('independent peer did not negotiate OWP')
            await peer.send('INIT ' + json.dumps(dict(versions=['1.0'], schema='002.5.0',
                                                      service_id=service, verbose=True)))
            if await peer.recv() != '+OK' or not (await peer.recv()).startswith('INFO '):
                raise ValueError('independent OWP peer failed INIT')
            await peer.send(f'SUB witness {element} {topic}')
            if await peer.recv() != '+OK':
                raise ValueError('independent OWP peer failed SUB')
        yield peer
        async with asyncio.timeout(5):
            await peer.send('UNSUB witness')
            if await peer.recv() != '+OK':
                raise ValueError('late observer MSG or missing UNSUB acknowledgement')


async def decoder_peer_control(test, registry, subscribe, element, topic, invalid, encode, valid):
    """Send real inbound MSG frames on the production subscription, not via PUB."""
    import asyncio
    from oms_lacal import CodecFailure, LacalRuntime, RuntimeConfig
    from test_mock import Peer

    received = asyncio.Queue()
    async with Peer() as peer:
        async with LacalRuntime(RuntimeConfig(peer.url, 'decoder-control', '002.5.0'), registry) as runtime:
            handle = await subscribe(runtime, received.put_nowait)
            test.assertTrue((await asyncio.wait_for(peer.frames.get(), 5)).startswith('INIT '))
            test.assertEqual(await asyncio.wait_for(peer.frames.get(), 5), f'SUB {handle.id} {element} {topic}')
            for body in invalid:
                prefix = f'MSG {handle.id} {{"{element}":'
                await peer.send(prefix + body + '}')
                event = await asyncio.wait_for(runtime.next_event(), 5)
                test.assertIs(type(event.error), CodecFailure)
                test.assertTrue(received.empty())
                await peer.send(prefix + encode(valid) + '}')
                test.assertEqual(await asyncio.wait_for(received.get(), 5), valid)
                test.assertTrue(handle.active)
            await handle.unsubscribe()
            test.assertEqual(await asyncio.wait_for(peer.frames.get(), 5), f'UNSUB {handle.id}')
            test.assertFalse(handle.active)
        test.assertFalse(runtime.is_connected)
    print('CLIENT_DECODER_REJECTED independent MSG and same-subscription recovery: PASSED', flush=True)


class Generated:
    def __init__(self, namespace=OAM):
        self.temp = TemporaryDirectory(prefix='py005-generated-')
        output = Path(self.temp.name) / 'generated'
        schema = ROOT / 'tests/fixtures/python-codec' / ('oam.xsd' if namespace == OAM else 'non-oam.xsd')
        binary = Path(os.environ.get('AMS_GRA_GENERATOR', ROOT / 'target/debug/ams-gra-codegen-oms'))
        subprocess.run([str(binary), 'service-generate', '--schema', str(schema),
                        '--contract', str(ROOT / 'tests/fixtures/python-codec/service.yaml'),
                        '--language', 'python', '--world', 'closed-schema', '--with-codec',
                        '--output', str(output)], check=True, capture_output=True)
        # Each Generated instance is isolated under a distinct package name.
        name = Path(self.temp.name).name.replace('-', '_')
        renamed = Path(self.temp.name).parent / name
        Path(self.temp.name).rename(renamed)
        self.path = renamed
        sys.path.insert(0, str(renamed.parent))
        self.model = importlib.import_module(name + '.generated.model')
        self.codec = importlib.import_module(name + '.generated.service_codec')
        self.api = importlib.import_module(name + '.generated.service_api')
        self.namespace = namespace

    def close(self):
        import shutil
        shutil.rmtree(self.path)
        self.temp.cleanup()

    def registry(self):
        from oms_lacal import CodecBinding, CodecRegistry
        return CodecRegistry(CodecBinding(self.namespace, name, self.model.Payload,
                             self.codec.encode_Payload, self.codec.decode_Payload,
                             self.codec.CodecError) for name in ['SelectedReport', 'OtherReport'])

    def sample(self):
        m = self.model
        return m.Payload(schema_class=m.Flag(True), signed=m.Signed(-1), unsigned=m.Unsigned(1),
                         big=m.Big(9007199254740993), state=m.State.schema_class,
                         child=m.Child(label=m.Text('λ'), count=1), values=(m.Signed(-1),m.Signed(2)))

    def envelope(self, name='SelectedReport', value=None):
        import json
        from oms_lacal.wire import global_name
        return '{' + json.dumps(global_name(self.namespace, name)) + ':' + self.codec.encode_Payload(value or self.sample()) + '}'