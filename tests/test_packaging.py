"""Release metadata stays consistent, and the server never reaches excluded endpoints."""

import json
import pathlib
import re

import checkleaked_spotify_mcp
from checkleaked_spotify_mcp import server as server_module

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _pyproject_version():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^version = "([^"]+)"', text, re.MULTILINE).group(1)


def test_versions_match():
    manifest = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    version = _pyproject_version()
    assert checkleaked_spotify_mcp.__version__ == version
    assert manifest["version"] == version
    # What release.yml publishes, and the npm client whose `mcp` command connects to the hosted server.
    packages = [(p["registryType"], p["identifier"], p.get("version")) for p in manifest["packages"]]
    assert packages == [
        ("pypi", "checkleaked-spotify-mcp", version),
        ("npm", "@checkleaked/spotify-api", "2.2.0"),
        ("oci", f"ghcr.io/eduair94/spotify-data-mcp:{version}", None),
    ]


def test_install_commands_name_the_pypi_package():
    project = re.search(r'^name = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.MULTILINE).group(1)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    extension = json.loads((ROOT / "gemini-extension.json").read_text(encoding="utf-8"))
    installed = re.findall(r"(?:uvx|pip install) ([a-z][a-z0-9-]+)", readme)
    assert installed and set(installed) == {project}
    assert extension["version"] == _pyproject_version()
    assert [s["args"] for s in extension["mcpServers"].values() if s.get("command") == "uvx"] == [[project]]


def test_image_label_names_the_server():
    manifest = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    name = manifest["name"]
    assert f'io.modelcontextprotocol.server.name="{name}"' in dockerfile


def test_registry_name_is_in_the_readme():
    manifest = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert re.search(r"mcp-name: " + re.escape(manifest["name"]) + r"(\s|-->)", readme)
    assert len(manifest["description"]) <= 100


def test_excluded_endpoints_are_never_called():
    source = pathlib.Path(server_module.__file__).read_text(encoding="utf-8")
    for namespace in ("lyrics", "downloads", "webhooks", "tracking", "ai", "snapshots", "analysis"):
        assert not re.search(r"\bc\." + namespace + r"\b", source), namespace
    assert "c.request(" not in source and ".lyrics(" not in source
