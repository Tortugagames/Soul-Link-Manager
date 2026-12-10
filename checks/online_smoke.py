"""Actual HTTPS test, with random synthetic lobby and no emulator access."""
import json
from pathlib import Path
import sys
import tempfile
import time
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import core
from online import relay_opener
from v5_runtime import Runtime, DEFAULT_RELAY

def require(condition, label):
    if not condition:
        raise AssertionError(label)
    print("PASS:", label, flush=True)

def health():
    # Match the actual desktop client (no ambient proxy and explicit product UA).
    request = Request(DEFAULT_RELAY + "/health", headers={"User-Agent":"SoulLinkManager/5.1", "Accept":"application/json", "Cache-Control":"no-store"})
    try:
        with relay_opener().open(request, timeout=10) as response:
            return json.load(response)
    except HTTPError as exc:
        print("Health HTTP status:", exc.code, "server:", exc.headers.get("Server"), "cf-ray:", exc.headers.get("CF-Ray"), "mitigated:", exc.headers.get("cf-mitigated"), flush=True)
        print("Public health response:", exc.read(800).decode("utf-8", "replace"), flush=True)
        raise

def stop_host(host):
    relay = host.online_relay
    host.close()
    if relay and relay.thread:
        relay.thread.join(20)
        if relay.thread.is_alive():
            raise RuntimeError("Host poll did not stop")

def snap(ident, name, species, badges, held_item=234):
    return dict(source="live", mons=[dict(id=ident, species=species, name=name,
                location=12, origin="wild", party=True, hp=20, maxhp=20,
                level=5, shiny=False, held_item=held_item)], badges=badges)

def host_action(host, kind, **fields):
    state = host.session.state
    return host.session.action(0, dict(kind=kind, rev=state["rev"],
                               run_token=state["run_token"], **fields))

def main():
    require(health() == {"service":"soul-link-relay","protocol":1}, "Public HTTPS health")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        host, guest = Runtime(root/"host"), Runtime(root/"guest")
        state = core.fresh(4)
        state["seeded"] = [True, True]
        row = host.store.create("Automated synthetic test", state)
        lid = row["id"]
        try:
            host.host(lid, "Test Host", online_url=DEFAULT_RELAY)
            code = host.server.token
            env = guest.join(code, "Test Guest")
            require(env["state"]["connected"] == [True, True], "Encrypted code-only online join")
            host.session.presence(0, True, True, seed_exists=True)
            guest.client.heartbeat(game=True, seed_exists=True)
            host_action(host, "snapshot", snapshot=snap("a"*24,"Pikachu",25,3))
            guest.client.heartbeat(game=True, seed_exists=True)
            env = guest.client.action("snapshot", snapshot=snap("b"*24,"Glumanda",4,2,158))
            require(env["ready"] and env["state"]["badges"] == [3,2], "Fresh two-player synchronization")
            require(len(env["state"]["pairs"]) == 1, "Soul Link pair")
            require([info["mons"][0]["held_item"] for info in env["state"]["live"]] == [234,158], "Both held items synchronized over public relay")
            host_action(host,"status",index=0,status="Tot",cause="Synthetic test")
            env = guest.client.heartbeat(game=True, seed_exists=True)
            require(env["state"]["pairs"][0]["status"] == "Tot", "Graveyard synchronization")
            token = env["state"]["run_token"]
            guest.close()
            stop_host(host)
            host = Runtime(root/"host")
            guest = Runtime(root/"guest")
            host.host(lid,"Test Host")
            env = guest.join(code,"Test Guest",lobby_id=lid)
            require(env["state"]["run_token"] == token and env["state"]["run"] == 4, "Persistent online reconnect")
            require(env["state"]["pairs"][0]["status"] == "Tot" and not env["ready"], "Persisted death and fresh-data gate")
            host.session.presence(0, True, False, seed_exists=True)
            guest.client.heartbeat(game=False, seed_exists=True)
            job=host.session.begin_seed()["seed_job"]
            for phase in ("prepared","installed"):
                host.session.report_seed(0,job["id"],phase)
                env=guest.client.report_seed(job["id"],phase)
            require(core.death_statistics(env["state"]) == ([1,0,0],[0,0,0]), "Lobby-wide death count after shared seed commit")
            guest.close()
            stop_host(host)
            require(host.delete(lid), "Host offline deletion acknowledged by real relay")
            try:
                guest.join(code, "Test Guest", lobby_id=lid)
            except FileNotFoundError:
                print("PASS: Offline guest deletion notification",flush=True)
            else:
                raise AssertionError("Guest did not receive deletion notice")
        finally:
            guest.close()
            stop_host(host)
            try:
                host.record(lid)
            except FileNotFoundError:
                pass
            else:
                host.delete(lid)

if __name__ == "__main__":
    main()
