import base64
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import core
import online
import online_crypto
from v5_runtime import Runtime


class CodeTests(unittest.TestCase):
    def test_roundtrip_and_reject_non_https_or_wrong_domain(self):
        url = "https://soul-link-relay.example.workers.dev"
        room, secret = "a"*32, "b"*32
        code = online.invitation(url, room, secret)
        self.assertEqual(online.parse_code(code), (url, room, secret))
        for bad in ["http://a.workers.dev", "https://a.workers.dev.evil.org", "https://a.workers.dev/path"]:
            with self.assertRaises(ValueError):
                online.invitation(bad, room, secret)
        for bad in [code+"=", "SLM51-!", "SLM51-", "abc"]:
            with self.assertRaises(ValueError):
                online.parse_code(bad)

    def test_keys_are_domain_separated(self):
        room, invite = "a"*32, "b"*32
        self.assertNotEqual(online.guest_key(room, invite), online.payload_key(room, invite).hex())
        self.assertNotEqual(online.guest_key(room, invite), online.guest_key("c"*32, invite))


@unittest.skipUnless(os.name == "nt", "Windows CNG")
class CryptoTests(unittest.TestCase):
    def test_nist_aes_256_gcm_known_vector(self):
        cipher, tag = online_crypto._crypt(bytes(32), bytes(16), bytes(12), b"")
        self.assertEqual(cipher.hex(), "cea7403d4d606b6e074ec5d3baf39d18")
        self.assertEqual(tag.hex(), "d0d1c8a799996bf0265b98b5d48ab919")
        self.assertEqual(online_crypto._crypt(bytes(32), cipher, bytes(12), b"", tag)[0], bytes(16))

    def test_tampering_and_wrong_aad_rejected(self):
        key = bytes(32)
        sealed = online_crypto.seal(key, b"secret game state", b"request")
        self.assertEqual(online_crypto.unseal(key, sealed, b"request"), b"secret game state")
        self.assertNotEqual(sealed, online_crypto.seal(key, b"secret game state", b"request"))
        raw = bytearray(base64.urlsafe_b64decode(sealed))
        raw[-1] ^= 1
        for box, aad, k in [(base64.urlsafe_b64encode(raw).decode(), b"request", key),
                             (sealed, b"response", key), (sealed, b"request", b"x"*32)]:
            with self.assertRaises(ValueError):
                online_crypto.unseal(k, box, aad)


class Broker:
    """In-memory emulation of the relay exchange, not the deployed service."""
    def __init__(self):
        self.cv = threading.Condition()
        self.host = self.guest = None
        self.pending = None
        self.messages = []
        self.up = True
        self.deleted = None

    def post(self, route, key, payload, timeout=16):
        with self.cv:
            if not self.up:
                raise OSError("relay offline")
            if route == "delete":
                if key != self.host: raise ValueError("wrong host")
                self.deleted = payload["box"]
                return {"ok": True}
            if route in ("register", "host"):
                if self.host and self.host != key:
                    raise ValueError("wrong host")
                self.host, self.guest = key, payload["guest_key"]
                if route == "register":
                    return {"ok": True}
                answer = payload.get("answer")
                if answer and self.pending and answer["id"] == self.pending["id"]:
                    self.pending["answer"] = answer
                    self.cv.notify_all()
                self.cv.wait_for(lambda: self.pending and not self.pending["sent"], timeout=.15)
                if self.pending and not self.pending["sent"]:
                    self.pending["sent"] = True
                    return {"request": {"id": self.pending["id"], "payload": self.pending["payload"]}}
                return {"request": None}
            if key != self.guest:
                raise ValueError("wrong guest")
            if self.deleted: return {"deleted_box": self.deleted}
            if self.pending:
                raise OSError("busy")
            self.messages.append(payload)
            item = {"id": online.checked_id("f"*32), "payload": payload, "sent":False, "answer":None}
            self.pending = item
            self.cv.notify_all()
            try:
                self.cv.wait_for(lambda: item["answer"] is not None, timeout=3)
                if item["answer"] is None:
                    raise OSError("host timeout")
                return {k:v for k,v in item["answer"].items() if k != "id"}
            finally:
                self.pending = None
                self.cv.notify_all()


@unittest.skipUnless(os.name == "nt", "Windows CNG")
class OnlineRuntimeTests(unittest.TestCase):
    URL = "https://soul-link-relay.example.workers.dev"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.host = Runtime(root / "host")
        self.guest = Runtime(root / "guest")
        self.addCleanup(lambda: self.host.close())
        self.addCleanup(lambda: self.guest.close())
        self.broker = Broker()
        patcher = patch.object(online, "RelayTransport", return_value=self.broker)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.record = self.host.create("Existing V5 lobby", "Host")

    def test_code_only_join_persists_identity_and_seed_across_restart(self):
        row = self.record
        self.host.host(row["id"], "Host", online_url=self.URL)
        self.assertEqual(self.host.server.server_address[0], "127.0.0.1")
        code = self.host.server.token
        env = self.guest.join(code, "Guest")
        self.assertEqual(env["id"], row["id"])
        self.assertEqual(env["state"]["connected"], [True, True])
        token = env["state"]["run_token"]
        member = self.host.record(row["id"])["member"]
        self.assertTrue(all(set(m)=={"box"} for m in self.broker.messages))
        self.assertTrue(all("Guest" not in m["box"] for m in self.broker.messages))
        self.guest.close()
        self.host.close()
        self.host.host(row["id"], "Host")
        self.assertEqual(self.host.server.token, code)
        env = self.guest.join(self.guest.record(row["id"])["endpoint"], "Renamed", lobby_id=row["id"])
        self.assertEqual(env["state"]["run_token"], token)
        self.assertEqual(self.host.record(row["id"])["member"], member)
        self.assertEqual(env["state"]["players"][1], "Renamed")
        self.assertEqual(env["state"]["live"], [None, None])

    def test_failed_registration_does_not_expose_lan_or_delete_record(self):
        self.broker.up = False
        with self.assertRaises(OSError):
            self.host.host(self.record["id"], "Host", online_url=self.URL)
        self.assertIsNone(self.host.server)
        self.assertIsNone(self.host.online_relay)
        self.assertEqual(self.host.record(self.record["id"])["state"]["run"], 1)

    def test_mutated_or_replayed_box_does_not_apply_action(self):
        self.host.host(self.record["id"], "Host", online_url=self.URL)
        code = self.host.server.token
        self.guest.join(code, "Guest")
        relay = self.host.online_relay
        box = self.broker.messages[-1]["box"]
        old = self.host.session.state["rev"]
        reply = relay.handle({"id":"a"*32, "payload":{"box":box}})
        plain = online_crypto.unseal(relay.payload_key, reply["box"], online.response_aad(relay.room_id, box))
        self.assertIn(b"Wiederholte", plain)
        raw = bytearray(base64.urlsafe_b64decode(box)); raw[-1] ^= 1
        tampered = base64.urlsafe_b64encode(raw).decode()
        relay.handle({"id":"a"*32, "payload":{"box":tampered}})
        self.assertEqual(self.host.session.state["rev"], old)

    def test_offline_guest_deletion_and_retry_after_relay_outage(self):
        self.host.host(self.record["id"], "Host", online_url=self.URL)
        code = self.host.server.token
        self.guest.join(code, "Guest")
        self.guest.close()
        self.host.close()
        self.broker.up = False
        self.assertFalse(self.host.delete(self.record["id"]))
        with self.assertRaises(FileNotFoundError): self.host.record(self.record["id"])
        self.broker.up = True
        self.assertTrue(self.host.flush_online_deletions())
        with self.assertRaises(FileNotFoundError): self.guest.join(code,"Guest",lobby_id=self.record["id"])
        with self.assertRaises(FileNotFoundError): self.guest.record(self.record["id"])


class DefaultRelayTests(unittest.TestCase):
    def test_default_and_local_override(self):
        with tempfile.TemporaryDirectory() as folder:
            rt = Runtime(folder)
            self.assertEqual(rt.relay_setting(), "https://soul-link-relay.emulatoruser1337.workers.dev")
            rt.set_relay_setting("https://alternate.example.workers.dev")
            self.assertEqual(Runtime(folder).relay_setting(), "https://alternate.example.workers.dev")


@unittest.skipUnless(os.name == "nt", "Windows native certificate engine")
class RelayTLSTests(unittest.TestCase):
    def test_native_context_is_scoped_and_verifies(self):
        import ssl
        import urllib.request
        import online_tls
        original = ssl.SSLContext
        opener = online.relay_opener()
        handler = next(h for h in opener.handlers if isinstance(h, urllib.request.HTTPSHandler))
        self.assertIsInstance(handler._context, online_tls.SSLContext)
        self.assertEqual(handler._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(handler._context.check_hostname)
        self.assertIs(ssl.SSLContext, original)
        self.assertIsInstance(online.RelayTransport("https://example.workers.dev", "a"*32).opener, urllib.request.OpenerDirector)

    def test_native_engine_rejects_untrusted_self_signed_certificate(self):
        import ssl
        import online_tls
        # Public certificate of a disposable self-signed localhost test fixture.
        cert = base64.b64decode("""MIIDHzCCAgegAwIBAgIUW/0RGbMTDUsECqMjsLolPqmuDn0wDQYJKoZIhvcNAQEL
BQAwFDESMBAGA1UEAwwJbG9jYWxob3N0MB4XDTI2MTIxMDAwNDkwNVoXDTM2MTIw
NzAwNDkwNVowFDESMBAGA1UEAwwJbG9jYWxob3N0MIIBIjANBgkqhkiG9w0BAQEF
AAOCAQ8AMIIBCgKCAQEAqSZm5TtS+DLX+jY4cf+4fOJvVZ7yHCrybnziwI3Agwb+
MlbZqdwYR5GpXl1cfWo249nHbJBpqty3JqO95dyOgmUtGpVTJwi1lbBS1ktVAnbk
ESNwnRrj+EScz33UWfq0umSrmbvncG7oyk4E+iUqAE9RE3humnyNtMlhhoTHwswg
/VlhAQgGn9K8QlgqQZ/jor55Apmhe58TB0okhAGOXslihMZam4KNmsueAS1+/iew
RCeykMVE5sukqxZkH6ic5vOAoU7yJJK1nRhtBOx4DUHFMqUWJ5gA6MHIE85upHMN
mQig8JtgSQA6kzEYpm1lVaMYgDrKrjP6tsdXltXG0wIDAQABo2kwZzAdBgNVHQ4E
FgQUEZRrUcJV+4CVqewMvqE96S6ri+kwHwYDVR0jBBgwFoAUEZRrUcJV+4CVqewM
vqE96S6ri+kwDwYDVR0TAQH/BAUwAwEB/zAUBgNVHREEDTALgglsb2NhbGhvc3Qw
DQYJKoZIhvcNAQELBQADggEBAGL1dGmwO+zJ8Lk4slrvVcgoAOR6codOB5N186a3
0M3kPTVWnt9fkRYYdCXYfHYpoxa8USdcfo7DPx9Ne9zrk8igPQ69YopEbsenfDwN
Xy/TOAx/24lo9V+TuJXZ9UiI4YHVSWAtu1P85RntZIuKl1EPrW6mAweXpQ1XvOND
Hztf/AP/swHb5wPix7LxGHz2vWRKeBvIWGBy/pxzwzXXAUANaLaOPgNs+GywzGyf
mpwrzvJOQA1k88NJyiOlHrHUA2gHuFRAuJgSgBOIeePN8GRGp3vtR2Pqgixr/dBo
uYm9HiPPksLxMC6nK9l0hZTafo1FDZm/G7b8pIbkJuKzATA=""")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with self.assertRaises(ssl.SSLCertVerificationError):
            online_tls._verify_peercerts_impl(ctx, [cert], "localhost")

    def test_certificate_failure_is_not_retried_insecurely(self):
        import ssl
        from urllib.error import URLError
        transport = online.RelayTransport("https://example.workers.dev", "a"*32)
        with patch.object(transport.opener, "open", side_effect=URLError(ssl.SSLCertVerificationError("expired"))) as attempt:
            with self.assertRaisesRegex(OSError, "Zertifikatsprüfung"):
                transport.post("register", "b"*64, {})
            self.assertEqual(attempt.call_count, 1)
