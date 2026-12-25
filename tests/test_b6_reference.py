import hashlib
import numpy as np
import pytest
from scripts.verify_b6_reference import check_record


@pytest.fixture
def fixture(tmp_path):
    name = "AIR_1010_00"
    source = tmp_path / "B6_raw" / "WIFI" / "AIR_FY" / (name + ".dat")
    target = tmp_path / "conditioned_b6" / (name + "_conditioned.npz")
    source.parent.mkdir(parents=True)
    target.parent.mkdir()
    iq = np.tile(np.array([1,-1,1j,-1j], dtype=np.complex64), 16)
    iq.tofile(source)
    mask = np.zeros(len(iq), dtype=bool)
    meta = dict(fs_hz=60000000,fc_hz=2437500000,drone="AIR",condition="wifi",source_file=str(source))
    row = dict(drone_model="AIR",condition="wifi",source_file=str(source),conditioned_npz_path=str(target),fs_hz=60000000,fc_hz=2437500000,duration_s=len(iq)/60000000,activity_fraction=0)
    ref = dict(recording_id=name,drone_model="AIR",condition="wifi",source_path=source.relative_to(tmp_path).as_posix(),bytes=source.stat().st_size,sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    np.savez(target,iq=iq,mask=mask,meta=np.array([meta],dtype=object))
    return tmp_path,row,ref,source,target,iq,mask,meta


@pytest.mark.parametrize("control,expected", [("valid",None),("truncated","read_error:"),("unnormalized","normalized_variance"),("swapped","identity"),("clean_substitution","raw_reference"),("dimensions","dimensions")])
def test_reference_controls(fixture,control,expected):
    root,row,ref,source,target,iq,mask,meta=fixture
    if control=="truncated":
        target.write_bytes(target.read_bytes()[:100])
    elif control=="unnormalized":
        np.savez(target,iq=iq*2,mask=mask,meta=np.array([meta],dtype=object))
    elif control=="swapped":
        row["condition"]=meta["condition"]="blue"
        np.savez(target,iq=iq,mask=mask,meta=np.array([meta],dtype=object))
    elif control=="clean_substitution":
        clean=root/"AIR_0010_00.dat"
        (iq*1j).tofile(clean)
        source.write_bytes(clean.read_bytes())
    elif control=="dimensions":
        np.savez(target,iq=iq.reshape(-1,1),mask=mask,meta=np.array([meta],dtype=object))
    failed=check_record(root,row,ref)
    if expected is None:
        assert failed==[]
    else:
        assert any(x.startswith(expected) for x in failed),failed
