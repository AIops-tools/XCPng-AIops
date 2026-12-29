"""Exercise the public read path with real HTTPX response decoding."""

import httpx
import pytest

from xcpng_aiops.config import TargetConfig
from xcpng_aiops.connection import XoApiError, XoConnection

PATH = "/vms"


def _connection(monkeypatch, response):
    def handler(request):
        assert request.method == "GET" and request.url.path.endswith(PATH)
        return response

    target = TargetConfig(name="lab", url="https://api.test")
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.test")
    return XoConnection(target, client=client)


@pytest.mark.parametrize(
    "status, body",
    [
        (200, b""),
        (204, b""),
        (200, b"   "),
        (200, b"null"),
        (200, b"<html>private-marker</html>"),
        (200, b'{"items":['),
        (200, b"\xff"),
    ],
)
def test_invalid_read_is_not_an_empty_inventory(monkeypatch, status, body):
    conn = _connection(monkeypatch, httpx.Response(status, content=body))
    with pytest.raises(XoApiError) as raised:
        conn.get(PATH)
    assert raised.value.status_code == status
    assert raised.value.path == PATH
    assert "private-marker" not in str(raised.value)


def test_valid_json_still_passes_through(monkeypatch):
    payload = []
    conn = _connection(monkeypatch, httpx.Response(200, json=payload))
    assert conn.get(PATH) == payload


def _xo(responses):
    def handler(req):
        assert req.method == "GET"
        reply = responses[req.url.path]
        if isinstance(reply, httpx.Response):
            return reply
        return httpx.Response(200, json=reply)

    return XoConnection(
        TargetConfig(name="lab", url="https://api.test"),
        client=httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.test"),
    )


def _vm(key):
    return {"uuid": key, "managementAgentDetected": True, "power_state": "Running"}


def _stats(cpu=4):
    return {"stats": {"cpus": {"0": [cpu]}, "memory": [100], "memoryFree": [50]}}


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(503),
        httpx.Response(200, text="<html>login</html>"),
        {},
        {"stats": {"cpus": {"0": [True]}}},
        _stats(False),
    ],
)
def test_missing_stats_cannot_certify_vm_health(reply):
    from xcpng_aiops.ops.vm_rca import vm_health_rca

    result = vm_health_rca(_xo({"/vms/x": _vm("x"), "/vms/x/stats": reply}), "x")
    assert result["healthy"] is None
    assert result["complete"] is False and result["findings"] == []
    assert result["incompleteProbes"][0]["id"] == "x"


def test_known_fault_wins_over_unavailable_and_omitted_probes():
    from xcpng_aiops.ops.vm_rca import vm_health_rca

    vms = [_vm(str(i)) for i in range(6)]
    routes = {"/vms": vms, **{f"/vms/{i}/stats": _stats() for i in range(5)}}
    routes["/vms/1/stats"] = httpx.Response(503)
    result = vm_health_rca(_xo(routes))
    assert result["healthy"] is None and result["complete"] is False
    assert [i["id"] for i in result["incompleteProbes"]] == ["1", "5"]
    routes["/vms/0/stats"] = {"stats": {"cpus": {"0": [98]}}}
    result = vm_health_rca(_xo(routes))
    assert result["healthy"] is False and result["complete"] is False
    assert result["findings"][0]["cause"] == "cpu-pressure"


@pytest.mark.parametrize(
    "reply", [{}, {"data": [None]}, httpx.Response(404), httpx.Response(200, text="login")]
)
def test_missing_patch_probe_cannot_certify_pool_health(reply):
    from xcpng_aiops.ops.pools import pool_patch_ha_posture

    host = {"uuid": "h", "$pool": "p", "version": "8", "rebootRequired": False}
    routes = {
        "/hosts": [host],
        "/pools": [{"uuid": "p", "HA_enabled": True}],
        "/hosts/h/missing_patches": reply,
    }
    out = pool_patch_ha_posture(_xo(routes))
    assert out["healthy"] is None and not out["complete"]
    assert out["pools"][0]["hosts"][0]["missingPatches"] is None
    host["rebootRequired"] = True
    assert pool_patch_ha_posture(_xo(routes))["healthy"] is False


def test_truncated_rca_is_not_global_health(monkeypatch):
    from xcpng_aiops.ops import backups, srs, vm_rca

    monkeypatch.setattr(vm_rca, "ANALYSIS_LIST_LIMIT", 1)
    routes = {"/vms": [_vm("x"), _vm("y")], "/vms/x/stats": _stats()}
    assert vm_rca.vm_health_rca(_xo(routes))["healthy"] is None
    monkeypatch.setattr(srs, "ANALYSIS_LIST_LIMIT", 1)
    assert (
        srs.sr_usage_rca(_xo({"/srs": [{"uuid": "a"}, {"uuid": "b"}], "/vdis": []}))["healthy"]
        is None
    )
    logs = [{"status": "success", "jobId": "job"}] * 2
    assert (
        backups.backup_failure_rca(_xo({"/backup/jobs/vm": [], "/backup/logs": logs}), limit=1)[
            "healthy"
        ]
        is None
    )
