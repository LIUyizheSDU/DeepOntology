"""Validation and warnings of the graph document model."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from deepontology_v2.model import Graph, normalize


def test_example_is_valid_without_warnings(graph: Graph) -> None:
    assert graph.warnings() == []
    assert len(graph.notes()) == 13
    assert graph.matches_source("数据/*.csv") == ["数据/采购申请_2024.csv"]


def _invalid(data: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError) as info:
        Graph.model_validate(data)
    assert message in str(info.value)


def test_duplicate_ids_are_rejected(graph_data: dict[str, Any]) -> None:
    data = copy.deepcopy(graph_data)
    data["edges"][0]["id"] = "n_approval"
    _invalid(data, "duplicate id n_approval")


def test_edge_endpoints_must_exist(graph_data: dict[str, Any]) -> None:
    data = copy.deepcopy(graph_data)
    data["edges"][0]["target"] = "n_missing"
    _invalid(data, "unknown node n_missing")


def test_verified_note_needs_quote(graph_data: dict[str, Any]) -> None:
    data = copy.deepcopy(graph_data)
    data["nodes"][1]["notes"][0]["evidence"][0]["quote"] = ""
    _invalid(data, "verified notes need a quoted evidence")


def test_evidence_must_point_to_segment(graph_data: dict[str, Any]) -> None:
    data = copy.deepcopy(graph_data)
    data["nodes"][0]["evidence"].append({"segment": "s_missing"})
    _invalid(data, "unknown segment s_missing")


def test_file_refs_must_match_sources(graph_data: dict[str, Any]) -> None:
    data = copy.deepcopy(graph_data)
    data["nodes"][0]["files"] = [{"path": "数据/*.xlsx"}]
    _invalid(data, "matches no source")
    data["nodes"][0]["files"] = [{"path": "数据/*", "role": "data"}]
    Graph.model_validate(data)


def test_sources_stay_inside_workspace(graph_data: dict[str, Any]) -> None:
    data = copy.deepcopy(graph_data)
    data["sources"].append({"path": "../secret.txt"})
    _invalid(data, "use a path inside the workspace")


def test_warnings_cover_names_versions_and_evidence(graph_data: dict[str, Any]) -> None:
    data = copy.deepcopy(graph_data)
    data["nodes"][2]["aliases"].append("请购单")
    data["sources"][1]["authoritative"] = True
    data["nodes"][6]["notes"][0]["evidence"] = []
    warnings = Graph.model_validate(data).warnings()
    assert any("请购单" in w and "n_acceptance" in w for w in warnings)
    assert any("2 authoritative of 2" in w for w in warnings)
    assert any("metric without evidence" in w for w in warnings)


def test_normalize_folds_width_case_and_space() -> None:
    assert normalize(" Purchase Request ") == "purchaserequest"
    assert normalize("ＤＡＵ") == "dau"
