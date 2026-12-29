"""scripts/build_final.py: which raw files are used, and Member 2's measurement files are found."""
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("build_final", os.path.join(ROOT, "scripts", "build_final.py"))
build_final = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_final)


def _dat(folder, name, n_bytes, fill=b"\x01"):
    path = os.path.join(folder, name + ".dat")
    with open(path, "wb") as f:
        f.write(fill * n_bytes)
    return path


def test_short_excluded_and_copied_recordings_are_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(build_final, "BYTES_PER_SECOND", 8)          # 2 s = 16 bytes in this test
    raw = str(tmp_path)
    _dat(raw, "AIR_0010_00", 16, b"\x01")
    _dat(raw, "MAV_0010_00", 16, b"\x02")
    _dat(raw, "INS_0010_00", 14, b"\x03")                            # 1.75 s: too short
    _dat(raw, "AIR_0010_04", 16, b"\x04")                            # clipped: excluded by name
    _dat(raw, "MIN_0010_00", 16, b"\x01")                            # same bytes as AIR_0010_00
    _dat(raw, "AIR_0110_00", 16, b"\x05")                            # Bluetooth: another condition
    found = build_final.find_raw(raw, "clean")
    assert sorted(found) == ["AIR_0010_00", "MAV_0010_00"]


def test_new_recordings_have_committed_measurement_files():
    """The 12 extra CLEAN recordings use Member 2's committed files, not files measured again."""
    names = ["AIR_0010_02", "AIR_0010_03", "INS_0010_04", "MA1_0010_02", "MA1_0010_03", "MA1_0010_04",
             "MAV_0010_02", "MAV_0010_03", "MAV_0010_04", "MIN_0010_02", "MIN_0010_03", "MIN_0010_04"]
    for name in names:
        assert any(os.path.exists(os.path.join(d, name + ".json")) for d in build_final.MEASURED), name
        assert any(os.path.exists(os.path.join(d, name + ".json")) for d in build_final.CONVERTER), name


def test_new_recordings_are_the_extra_test_set():
    found = {n: {} for n in ["AIR_0010_00", "AIR_0010_02", "MAV_0010_01", "MIN_0010_04", "XYZ_0010_09"]}
    core, extra = build_final.split_core_extra(found)
    assert core == ["AIR_0010_00", "MAV_0010_01", "XYZ_0010_09"]
    assert extra == ["AIR_0010_02", "MIN_0010_04"]
