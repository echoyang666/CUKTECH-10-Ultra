"""Unit tests for read-only Xiaomi Cloud firmware metadata queries."""

from __future__ import annotations

from typing import Any

from typer.testing import CliRunner

from cuktech_ultra import cli
from cuktech_ultra.config import DeviceConfig
from cuktech_ultra.xiaomi_cloud import (
    CloudDeviceInfo,
    CloudFirmwareInfo,
    XiaomiCloudQRClient,
    _parse_firmware_info,
)


def test_parse_firmware_info_standard_and_empty() -> None:
    parsed = _parse_firmware_info(
        "/home/latest_version",
        {
            "code": 0,
            "message": "success",
            "result": {
                "version": "2.1.2_0079",
                "md5": "0123456789abcdef0123456789abcdef",
                "url": "http://cdn.example.com/fw.bin",
                "safe_url": "https://cdn.example.com/fw.bin",
                "changeLog": "Fix handshake bug",
                "upload_time": 1763000000,
            },
        },
    )
    assert parsed.code == 0
    assert parsed.version == "2.1.2_0079"
    assert parsed.md5 == "0123456789abcdef0123456789abcdef"
    assert parsed.package_url == "https://cdn.example.com/fw.bin"
    assert parsed.has_package_url is True
    assert parsed.change_log == "Fix handshake bug"
    assert parsed.upload_time == 1763000000

    empty = _parse_firmware_info("/v2/device/latest_ver", {"code": 0, "message": "ok", "result": None})
    assert empty.version == ""
    assert empty.has_package_url is False
    assert empty.upload_time is None


def test_xiaomi_cloud_firmware_queries_use_expected_endpoints(monkeypatch) -> None:
    client = XiaomiCloudQRClient(server="cn")
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
        calls.append((path, payload))
        if path == "/home/latest_version":
            return {"code": 0, "result": {"version": "2.1.2_0073"}}
        return {"code": 0, "result": {"latest_ver": "2.1.2_0079", "change_log": "Safety fix"}}

    monkeypatch.setattr(client, "_miot_post", fake_post)
    try:
        info_model = client.get_latest_firmware_by_model("njcuk.fitting.ad1204")
        info_did = client.get_latest_firmware_by_did("blt.3.example")
    finally:
        client.close()

    assert calls == [
        ("/home/latest_version", {"model": "njcuk.fitting.ad1204"}),
        ("/v2/device/latest_ver", {"did": "blt.3.example"}),
    ]
    assert info_model.version == "2.1.2_0073"
    assert info_did.version == "2.1.2_0079"
    assert info_did.change_log == "Safety fix"


def test_cli_check_firmware_readonly_output(monkeypatch) -> None:
    class FakeCloud:
        def __init__(self, server: str = "cn") -> None:
            self.server = server

        def request_qr_session(self) -> dict[str, Any]:
            return {"loginUrl": "https://example.com/login", "qr": "https://example.com/qr.png", "lp": "https://example.com/lp"}

        def wait_for_qr_confirmation(self, lp_url: str, timeout: float = 180.0) -> None:
            assert lp_url == "https://example.com/lp"

        def list_devices(self, only_cuktech: bool = True) -> list[CloudDeviceInfo]:
            return [
                CloudDeviceInfo(
                    did="blt.3.test",
                    name="CUKTECH 10 Ultra",
                    model="njcuk.fitting.ad1204",
                    mac="AA:BB:CC:DD:EE:FF",
                    token="should_not_appear_in_output",
                )
            ]

        def get_latest_firmware_by_model(self, model: str) -> CloudFirmwareInfo:
            return CloudFirmwareInfo(
                source="/home/latest_version",
                code=0,
                version="2.1.2_0073",
                change_log="Old release",
                raw={"code": 0, "result": {"version": "2.1.2_0073"}},
            )

        def get_latest_firmware_by_did(self, did: str) -> CloudFirmwareInfo:
            return CloudFirmwareInfo(
                source="/v2/device/latest_ver",
                code=0,
                version="2.1.2_0079",
                safe_url="https://cdn.example.com/fw.bin",
                change_log="Safety update",
                raw={"code": 0, "result": {"version": "2.1.2_0079", "safe_url": "https://cdn.example.com/fw.bin"}},
            )

        def close(self) -> None:
            pass

    monkeypatch.setattr("cuktech_ultra.xiaomi_cloud.XiaomiCloudQRClient", FakeCloud)
    monkeypatch.setattr(
        cli,
        "load_config",
        lambda: DeviceConfig(mac="AA:BB:CC:DD:EE:FF", did="blt.3.test", model="njcuk.fitting.ad1204"),
    )

    runner = CliRunner()
    result = runner.invoke(cli.app, ["check-firmware", "--current", "2.1.2_0073", "--raw"])
    assert result.exit_code == 0, result.output
    assert "2.1.2_0079" in result.output
    assert "https://cdn.example.com/fw.bin" in result.output
    assert "Safety update" in result.output
    assert "should_not_appear_in_output" not in result.output
