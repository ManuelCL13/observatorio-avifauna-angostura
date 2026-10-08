import json
from pathlib import Path

import pytest

from observatorio.services.i18n import LOCALES_DIR, I18n, load_locale


def test_all_locales_have_the_same_keys() -> None:
    assert load_locale("es").keys() == load_locale("en").keys()


def test_translates_in_selected_language() -> None:
    i18n = I18n("en")

    assert i18n.t("app.title") == load_locale("en")["app.title"]


def test_set_language_switches_strings() -> None:
    i18n = I18n("es")
    i18n.set_language("en")

    assert i18n.language == "en"
    assert i18n.t("app.title") == load_locale("en")["app.title"]


def test_missing_key_falls_back_to_spanish_then_key(tmp_path: Path) -> None:
    (tmp_path / "es.json").write_text(json.dumps({"only.es": "solo"}), encoding="utf-8")
    (tmp_path / "en.json").write_text(json.dumps({}), encoding="utf-8")
    i18n = I18n("en", locales_dir=tmp_path)

    assert i18n.t("only.es") == "solo"
    assert i18n.t("does.not.exist") == "does.not.exist"


def test_formats_parameters(tmp_path: Path) -> None:
    (tmp_path / "es.json").write_text(json.dumps({"score": "{n} puntos"}), encoding="utf-8")
    i18n = I18n("es", locales_dir=tmp_path)

    assert i18n.t("score", n=3) == "3 puntos"


def test_unknown_language_raises() -> None:
    with pytest.raises(FileNotFoundError):
        I18n("fr", locales_dir=LOCALES_DIR)
