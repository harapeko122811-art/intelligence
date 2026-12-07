"""Screenshot reading: quality gate, OCR + dictionary matching, confirm-before-apply."""
from pathlib import Path

import pytest

ir = pytest.importorskip("pcbi.image_recognition")
pytest.importorskip("cv2")
pytesseract = pytest.importorskip("pytesseract")

from pcbi.battle_state_manager import BattleState  # noqa: E402
from pcbi.models import PokemonSet  # noqa: E402

IMG = Path(__file__).parent / "fixtures" / "images"


@pytest.fixture(scope="module")
def lex(gd):
    return ir.Lexicon(gd)


@pytest.fixture(scope="module", autouse=True)
def images():
    if not (IMG / "synthetic_battle.png").exists():
        from scripts.make_test_screens import main
        main(str(IMG))


def _tesseract_ok():
    try:
        return "jpn" in pytesseract.get_languages()
    except Exception:
        return False


needs_ocr = pytest.mark.skipif(not _tesseract_ok(), reason="Tesseract with jpn data not installed")


def test_lexicon_fuzzy(lex):
    assert lex.match("species", "ガブリアス")[0] == "garchomp"
    assert lex.match("species", "Garchomp")[0] == "garchomp"
    assert lex.match("move", "じしん")[0] == "earthquake"
    assert lex.match("move", "ジシン")[0] == "earthquake"          # katakana/hiragana unified
    assert lex.match("species", "ガブリアヌ")[0] == "garchomp"      # one OCR error
    assert lex.match("species", "zzzz") is None


def test_blurry_image_is_refused(gd, lex):
    r = ir.recognize(gd, IMG / "synthetic_blurry.png", lex=lex)
    assert not r.quality.ok and r.fields == []
    assert any("ぼやけて" in w for w in r.warnings)


@needs_ocr
def test_reads_synthetic_battle_screen(gd, lex):
    r = ir.recognize(gd, IMG / "synthetic_battle.png", lex=lex)
    got = {(f.key, f.value if not isinstance(f.value, float) else round(f.value)) for f in r.fields}
    assert ("opp.species", "garchomp") in got
    assert ("opp.hp_pct", 72) in got
    assert ("me.species", "kingambit") in got
    assert ("me.hp_abs", (150, 187)) in got
    assert ("me.status", "par") in got
    assert ("opp.move", "earthquake") in got
    assert all(f.status == ir.UNCONFIRMED for f in r.fields)


@needs_ocr
def test_reads_weather_and_english_names(gd, lex):
    r = ir.recognize(gd, IMG / "synthetic_weather.png", lex=lex)
    got = {(f.key, f.value) for f in r.fields}
    assert ("weather", "Sun") in got and ("opp.species", "garchomp") in got


def test_only_confirmed_fields_are_applied(gd):
    st = BattleState.start(gd, [PokemonSet("kingambit", "supremeoverlord", "blackglasses", "adamant",
                                           {"hp": 32, "atk": 32, "spe": 2}, ["suckerpunch", "kowtowcleave"])],
                           ["garchomp", "greninja"], 0, "garchomp")
    st.opp.active_mon().set_hp(60)
    fields = [ir.ReadField("opp.hp_pct", 30.0, 0.9, "30%"),                        # not confirmed
              ir.ReadField("opp.move", "earthquake", 0.9, "", status="確定"),
              ir.ReadField("me.status", "par", 0.8, "まひ", status="確定"),
              ir.ReadField("me.species", "dragonite", 0.9, "", status="確定")]      # not in my team -> ignored
    log = ir.apply_confirmed(st, fields)
    assert st.opp.active_mon().hp_pct == 60          # unconfirmed value not applied: previous kept
    assert st.opp.active_mon().moves == ["earthquake"]
    assert st.me.active_mon().status == "par"
    assert st.me.active_mon().species == "kingambit"
    assert any("いないため無視" in x for x in log)


def test_parse_rejects_inconsistent_hp(lex):
    lines = [ir.OcrLine("ガブリアス", 90, (0, 0, 10, 10), 0.1, 0.8), ir.OcrLine("120%", 90, (0, 0, 10, 10), 0.15, 0.8),
             ir.OcrLine("200/150", 90, (0, 0, 10, 10), 0.8, 0.2)]
    fields, warnings = ir.parse(lines, lex)
    assert not any(f.key.endswith("hp_pct") or f.key.endswith("hp_abs") for f in fields)
    assert len(warnings) == 2
