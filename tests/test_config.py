import pathlib
import re

import pytest
import yaml
from main import clean_host

ROOT = pathlib.Path(__file__).parents[1]
APP = ROOT / "connera_beyond_bridge"
CONFIG = yaml.safe_load((APP / "config.yaml").read_text())


@pytest.mark.parametrize("raw,ok", [
    ("inversor.lan", "inversor.lan"), (" 198.51.100.7 ", "198.51.100.7"),
    ("http://198.51.100.7/", "198.51.100.7"), ("198.51.100.7:8899", "198.51.100.7")])
def test_host(raw, ok):
    assert clean_host(raw) == ok


@pytest.mark.parametrize("raw", [None, "", "  "])
def test_missing_host(raw):
    with pytest.raises(SystemExit):
        clean_host(raw)


def test_host_is_required_without_default():
    assert CONFIG["schema"]["inverter_host"] == "str" and "inverter_host" not in CONFIG["options"]


def test_every_option_is_translated():
    for lang in ("es", "en"):
        texts = yaml.safe_load((APP / f"translations/{lang}.yaml").read_text())["configuration"]
        assert set(texts) == set(CONFIG["schema"])


def test_nothing_from_a_specific_home():
    private = re.compile(r"\b(192\.168|10\.\d+|172\.(1[6-9]|2\d|3[01]))\.\d+\.\d+\b|\b\d{4}-(?!0{8})\d{8}[A-Z]\b")
    for f in ROOT.rglob("*"):
        if f.is_file() and ".git" not in f.relative_to(ROOT).parts and f.suffix in {".py", ".md", ".yaml", ".yml", ""}:
            assert not private.search(f.read_text(errors="ignore")), f
