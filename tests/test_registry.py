"""Tests for ProductRegistry — the v2 dynamic product configuration layer."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from cortex_docs_sync.models import ProductEntry, ProductRegistry


# ── Built-in registry ───────────────────────────────────────────────────────

def test_default_registry_includes_v1_products():
    reg = ProductRegistry.default()
    assert "XDR" in reg.short_names
    assert "XSIAM" in reg.short_names
    assert "XSOAR" in reg.short_names
    assert "XPANSE" in reg.short_names


def test_default_registry_includes_v2_products():
    reg = ProductRegistry.default()
    assert "AGENTIX" in reg.short_names
    assert "CLOUD" in reg.short_names
    assert "CDL" in reg.short_names


def test_expand_xdr_returns_both_labels():
    reg = ProductRegistry.default()
    labels = reg.expand(["XDR"])
    assert "Cortex XDR" in labels
    assert "Cortex XDR Agent" in labels


def test_expand_unknown_short_name_returns_empty():
    reg = ProductRegistry.default()
    assert reg.expand(["DOESNOTEXIST"]) == []


def test_expand_multiple_products():
    reg = ProductRegistry.default()
    labels = reg.expand(["XDR", "XSIAM"])
    assert "Cortex XDR" in labels
    assert "Cortex XSIAM" in labels


# ── to_product_dir_map ──────────────────────────────────────────────────────

def test_product_dir_map_contains_all_labels():
    reg = ProductRegistry.default()
    mapping = reg.to_product_dir_map()
    assert mapping["Cortex XDR"] == "xdr"
    assert mapping["Cortex XDR Agent"] == "xdr"
    assert mapping["Cortex XSIAM"] == "xsiam"
    assert mapping["Cortex AgentiX"] == "agentix"


def test_product_dir_map_cortex_cloud_labels():
    reg = ProductRegistry.default()
    mapping = reg.to_product_dir_map()
    # Both Cloud labels should map to the same dir
    assert mapping["Cortex Cloud"] == "cortex_cloud"
    assert mapping["Cortex Cloud Runtime Security"] == "cortex_cloud"


# ── enabled_short_names ─────────────────────────────────────────────────────

def test_all_default_entries_are_enabled():
    reg = ProductRegistry.default()
    assert set(reg.enabled_short_names) == set(reg.short_names)


def test_disabled_entry_not_in_enabled_list():
    entries = [
        ProductEntry("XSIAM", ["Cortex XSIAM"], "xsiam", enabled=True),
        ProductEntry("LEGACY", ["Old Product"], "legacy", enabled=False),
    ]
    reg = ProductRegistry(entries)
    assert "XSIAM" in reg.enabled_short_names
    assert "LEGACY" not in reg.enabled_short_names


# ── from_dict / from_file ────────────────────────────────────────────────────

def test_from_dict_parses_correctly():
    data = {
        "products": [
            {"short_name": "CUSTOM", "full_labels": ["My Product"], "output_dir": "myp"},
        ]
    }
    reg = ProductRegistry.from_dict(data)
    assert "CUSTOM" in reg.short_names
    assert reg.expand(["CUSTOM"]) == ["My Product"]
    assert reg.to_product_dir_map()["My Product"] == "myp"


def test_from_file_json(tmp_path):
    profile = {
        "products": [
            {"short_name": "T1", "full_labels": ["Product T1"], "output_dir": "t1"},
            {"short_name": "T2", "full_labels": ["Product T2a", "Product T2b"],
             "output_dir": "t2", "enabled": False},
        ]
    }
    f = tmp_path / "profile.json"
    f.write_text(json.dumps(profile))
    reg = ProductRegistry.from_file(f)
    assert "T1" in reg.short_names
    assert "T2" in reg.short_names
    assert "T2" not in reg.enabled_short_names
    assert reg.to_product_dir_map()["Product T2a"] == "t2"


def test_from_file_yaml(tmp_path):
    pytest.importorskip("yaml")  # skip if pyyaml not installed
    yaml_text = textwrap.dedent("""\
        products:
          - short_name: YML
            full_labels: ["Yaml Product"]
            output_dir: yml
    """)
    f = tmp_path / "profile.yaml"
    f.write_text(yaml_text)
    reg = ProductRegistry.from_file(f)
    assert "YML" in reg.short_names


# ── describe ────────────────────────────────────────────────────────────────

def test_describe_contains_all_short_names():
    reg = ProductRegistry.default()
    table = reg.describe()
    for name in reg.short_names:
        assert name in table
