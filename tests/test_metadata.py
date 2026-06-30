"""Tests for the static metadata catalog."""

from __future__ import annotations

import pytest

from mcp_datazoom_saude.metadata import (
    MVP_SYSTEMS,
    STATES,
    SYSTEMS,
    SystemId,
    get_dataset_spec,
    get_system,
    serialise_system,
)


def test_mvp_systems_are_subset_of_all():
    mvp = set(MVP_SYSTEMS)
    allsys = set(SYSTEMS.keys())
    assert mvp.issubset(allsys)
    assert mvp == {SystemId.SIM, SystemId.SINASC, SystemId.CNES}


def test_states_count_27():
    assert len(STATES) == 27
    assert "AC" in STATES and "SP" in STATES and "TO" in STATES
    assert len(set(STATES)) == 27  # no duplicates


def test_every_system_has_at_least_one_dataset():
    for sid, spec in SYSTEMS.items():
        assert len(spec.datasets) >= 1, f"{sid} has no datasets"


def test_every_dataset_has_period():
    for spec in SYSTEMS.values():
        for d in spec.datasets:
            assert d.period_start <= d.period_end, f"{spec.id}/{d.id} bad period"


def test_cnes_has_13_datasets_with_groups():
    cnes = SYSTEMS[SystemId.CNES]
    assert len(cnes.datasets) == 13
    ids = {d.id for d in cnes.datasets}
    assert "lt" in ids
    for d in cnes.datasets:
        assert len(d.groups) == 1 and d.groups[0].isupper()


def test_sih_datasets_map_to_groups():
    sih = SYSTEMS[SystemId.SIH]
    by_id = {d.id: d.groups for d in sih.datasets}
    assert by_id["reduced_aih"] == ["RD"]
    assert by_id["professional_services"] == ["SP"]
    assert by_id["rejected_aih"] == ["RJ"]
    assert by_id["rejected_aih_error"] == ["ER"]


def test_get_system_unknown_raises():
    with pytest.raises(KeyError):
        get_system("nonexistent")


def test_get_system_case_insensitive():
    assert get_system("SIM").id == SystemId.SIM
    assert get_system("Cnes").id == SystemId.CNES


def test_get_dataset_spec_fallback_first():
    sim = get_system("sim")
    ds = get_dataset_spec(sim, None)
    assert ds.id == sim.datasets[0].id


def test_get_dataset_spec_unknown_raises():
    sim = get_system("sim")
    with pytest.raises(KeyError):
        get_dataset_spec(sim, "bogus")


def test_serialise_system_includes_groups():
    cnes = SYSTEMS[SystemId.CNES]
    out = serialise_system(cnes)
    assert "groups" in out["datasets"][0]
    assert out["datasets"][0]["groups"] == ["LT"]


def test_serialise_system_shapes():
    sim = SYSTEMS[SystemId.SIM]
    out = serialise_system(sim)
    assert out["system"] == "sim"
    assert out["period"] == [1979, 2024]
    assert len(out["datasets"]) == 5
    assert "notes" in out
