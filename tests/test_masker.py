import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from plugin import _load_all_mappings, _parse_mask_json, _build_privacy_note, _rehydrate_text, on_transform_llm_output, PiiMaskerError  # noqa: E402


def test_parse_mask_json_valid():
    raw = '{"original": "Hello John", "masked": "Hello name1", "mapping": {"name1": "John"}}'
    result = _parse_mask_json(raw)
    assert result["original"] == "Hello John"
    assert result["masked"] == "Hello name1"
    assert result["mapping"] == {"name1": "John"}


def test_parse_mask_json_with_code_block():
    raw = '```json\n{"original": "Hello", "masked": "Hello", "mapping": {}}\n```'
    result = _parse_mask_json(raw)
    assert result["original"] == "Hello"
    assert result["masked"] == "Hello"
    assert result["mapping"] == {}


def test_parse_mask_json_empty():
    assert _parse_mask_json("") == {}
    assert _parse_mask_json(None) == {}


def test_parse_mask_json_keys_without_quotes():
    raw = '{original: "Hello", masked: "Hello", mapping: {}}'
    result = _parse_mask_json(raw)
    assert result["original"] == "Hello"
    assert result["masked"] == "Hello"


def test_build_privacy_note():
    path = "/tmp/mapping/pii_mapping_123.json"
    note = _build_privacy_note(path)
    assert path in note
    assert "Privacy note" in note
    assert "aliases" in note


def test_load_all_mappings_empty_without_directory():
    assert _load_all_mappings("/tmp/no-existe-xyz-12345") == {}


def test_load_all_mappings_merge_multiple_files(tmp_mapping_dir):
    import json

    # Create two mapping files
    with open(os.path.join(tmp_mapping_dir, "a.json"), "w", encoding="utf-8") as f:
        json.dump({"name1": "John", "email1": "john@test.com"}, f)
    with open(os.path.join(tmp_mapping_dir, "b.json"), "w", encoding="utf-8") as f:
        json.dump({"phonenumber1": "612345678"}, f)

    result = _load_all_mappings(tmp_mapping_dir)
    assert result == {
        "name1": "John",
        "email1": "john@test.com",
        "phonenumber1": "612345678",
    }


def test_rehydrate_text_replaces_aliases(tmp_mapping_dir):
    import json

    with open(os.path.join(tmp_mapping_dir, "map.json"), "w", encoding="utf-8") as f:
        json.dump({"name1": "John Smith", "email1": "john@test.com"}, f)

    text = "Hello name1, write to email1"
    result = _rehydrate_text(text, tmp_mapping_dir)
    assert result == "Hello John Smith, write to john@test.com"


def test_rehydrate_text_without_mapping_returns_same(tmp_mapping_dir):
    text = "Hello name1, write to email1"
    result = _rehydrate_text(text, tmp_mapping_dir)
    assert result == text


def test_rehydrate_text_avoids_substrings(tmp_mapping_dir):
    import json

    with open(os.path.join(tmp_mapping_dir, "map.json"), "w", encoding="utf-8") as f:
        json.dump({"name1": "John", "name10": "JohnTen"}, f)

    text = "name1 and name10 are different"
    result = _rehydrate_text(text, tmp_mapping_dir)
    assert result == "John and JohnTen are different"


def test_on_transform_llm_output_rehydrates(tmp_mapping_dir):
    import json

    with open(os.path.join(tmp_mapping_dir, "map.json"), "w", encoding="utf-8") as f:
        json.dump({"name1": "Mary Garcia"}, f)

    os.environ["PII_MASKER_MAPPING_DIR"] = tmp_mapping_dir
    result = on_transform_llm_output(response="Hello name1, how are you?", session_id="s1")
    assert result == "Hello Mary Garcia, how are you?"
    del os.environ["PII_MASKER_MAPPING_DIR"]


if __name__ == "__main__":
    import tempfile

    def tmp_mapping_dir():
        d = tempfile.mkdtemp(prefix="pii-masker-test-")
        return d

    test_parse_mask_json_valid()
    test_parse_mask_json_with_code_block()
    test_parse_mask_json_empty()
    test_parse_mask_json_keys_without_quotes()
    test_build_privacy_note()
    test_load_all_mappings_empty_without_directory()
    test_load_all_mappings_merge_multiple_files(tmp_mapping_dir())
    test_rehydrate_text_replaces_aliases(tmp_mapping_dir())
    test_rehydrate_text_without_mapping_returns_same(tmp_mapping_dir())
    test_rehydrate_text_avoids_substrings(tmp_mapping_dir())
    test_on_transform_llm_output_rehydrates(tmp_mapping_dir())
    print("All tests passed.")
