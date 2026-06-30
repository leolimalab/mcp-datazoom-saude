"""Static catalog of DATASUS systems exposed via PySUS.

This module is the single source of truth for the ``list_datasets`` /
``describe_dataset`` tools and for parameter validation in ``fetch_health_data``.

Mapping is derived from PySUS 2.3.0 public API (``pysus.list_files`` introspection,
2026-06-18). Year ranges are the *observed* catalog coverage at introspection
time and may shift as DATASUS publishes new data; they are guidance, not hard
limits.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class SystemId(str, Enum):
    """Identifier of a DATASUS system as exposed by this MCP."""

    SIM = "sim"            # Sistema de Informações sobre Mortalidade
    SINASC = "sinasc"      # Sistema de Informações sobre Nascidos Vivos
    SIH = "sih"            # Sistema de Informações Hospitalares
    CNES = "cnes"          # Cadastro Nacional de Estabelecimentos de Saúde
    SIA = "sia"            # Sistema de Informações Ambulatoriais
    PNI = "pni"            # Programa Nacional de Imunizações
    SINAN = "sinan"        # Sistema de Informação de Agravos de Notificação
    CIHA = "ciha"          # Comunicação de Internação Hospitalar Amostral
    IBGE = "ibge"          # IBGE census / geographic


class DatasetSpec(BaseModel):
    """Specification of one (sub)dataset within a system."""

    id: str
    label_pt: str
    label_en: str
    description_en: str
    period_start: int
    period_end: int
    supports_state: bool = True
    requires_month: bool = False
    groups: list[str] = Field(
        default_factory=list,
        description="Subdataset group codes accepted by PySUS ``group=`` parameter.",
    )


class SystemSpec(BaseModel):
    """Specification of one DATASUS system."""

    id: SystemId
    pysus_fn: str
    label_pt: str
    label_en: str
    description_en: str
    period_start: int
    period_end: int
    requires_month: bool
    supports_state: bool
    datasets: list[DatasetSpec]
    notes: list[str] = Field(default_factory=list)


# --- SIM --------------------------------------------------------------------
_SIM = SystemSpec(
    id=SystemId.SIM,
    pysus_fn="sim",
    label_pt="Mortalidade (SIM)",
    label_en="Mortality (SIM)",
    description_en=(
        "System of Mortality Information. Death certificates (DO) with "
        "socio-demographic data, location and cause of death (ICD-10)."
    ),
    period_start=1979,
    period_end=2024,
    requires_month=False,
    supports_state=True,
    datasets=[
        DatasetSpec(
            id="general",
            label_pt="Óbitos gerais",
            label_en="General deaths",
            description_en="All non-fetal Death Certificates (DO).",
            period_start=1979,
            period_end=2024,
        ),
        DatasetSpec(
            id="fetal",
            label_pt="Óbitos fetais",
            label_en="Fetal deaths",
            description_en="Fetal death records (mother, pregnancy, cause).",
            period_start=1979,
            period_end=2024,
        ),
        DatasetSpec(
            id="external_causes",
            label_pt="Causas externas",
            label_en="External causes",
            description_en="Subset of general: accidents, violence, unnatural causes.",
            period_start=1979,
            period_end=2024,
        ),
        DatasetSpec(
            id="infant",
            label_pt="Óbitos infantis",
            label_en="Infant deaths",
            description_en="Deaths of children under 1 year old.",
            period_start=1979,
            period_end=2024,
        ),
        DatasetSpec(
            id="maternal",
            label_pt="Óbitos maternos",
            label_en="Maternal deaths",
            description_en="Deaths during or shortly after pregnancy/childbirth.",
            period_start=1996,
            period_end=2024,
        ),
    ],
    notes=[
        "PySUS exposes SIM via ``group`` parameter; "
        "mapping to datazoom.saude datasets is approximate."
    ],
)

# --- SINASC -----------------------------------------------------------------
_SINASC = SystemSpec(
    id=SystemId.SINASC,
    pysus_fn="sinasc",
    label_pt="Nascidos vivos (SINASC)",
    label_en="Live births (SINASC)",
    description_en=(
        "Live Birth Information System. Live Birth Certificates (DNV) with "
        "newborn sex, weight, gestational age and mother data."
    ),
    period_start=1994,
    period_end=2022,
    requires_month=False,
    supports_state=True,
    datasets=[
        DatasetSpec(
            id="default",
            label_pt="Nascidos vivos",
            label_en="Live births",
            description_en="Live birth certificates.",
            period_start=1994,
            period_end=2022,
        ),
    ],
)

# --- SIH --------------------------------------------------------------------
_SIH = SystemSpec(
    id=SystemId.SIH,
    pysus_fn="sih",
    label_pt="Internações hospitalares (SIH)",
    label_en="Hospital admissions (SIH)",
    description_en=(
        "Hospital Information System. Hospital Admission Authorizations (AIH) "
        "funded by SUS, organised by type of information."
    ),
    period_start=1992,
    period_end=2026,
    requires_month=True,
    supports_state=True,
    datasets=[
        DatasetSpec(
            id="reduced_aih",
            label_pt="AIH reduzidas",
            label_en="Reduced AIHs",
            description_en="Consolidated approved AIHs: procedure, diagnoses, costs.",
            period_start=2008,
            period_end=2026,
            requires_month=True,
            groups=["RD"],
        ),
        DatasetSpec(
            id="professional_services",
            label_pt="Serviços profissionais",
            label_en="Professional services",
            description_en="Professional services performed during hospitalization.",
            period_start=2008,
            period_end=2026,
            requires_month=True,
            groups=["SP"],
        ),
        DatasetSpec(
            id="rejected_aih",
            label_pt="AIH rejeitadas (motivo geral)",
            label_en="Rejected AIHs (general)",
            description_en="Rejected AIHs with general reason (no error codes).",
            period_start=2008,
            period_end=2026,
            requires_month=True,
            groups=["RJ"],
        ),
        DatasetSpec(
            id="rejected_aih_error",
            label_pt="AIH rejeitadas (códigos de erro)",
            label_en="Rejected AIHs (error codes)",
            description_en="Rejected AIHs with specific error codes.",
            period_start=2008,
            period_end=2026,
            requires_month=True,
            groups=["ER"],
        ),
    ],
)

# --- CNES (hospital beds / facilities) -------------------------------------
# CNES subdatasets discovered from PySUS catalog file-name prefixes (2026-06-18):
# DC, EE, EF, EP, EQ, GM, HB, IN, LT, PF, RC, SR, ST.
_CNES = SystemSpec(
    id=SystemId.CNES,
    pysus_fn="cnes",
    label_pt="Estabelecimentos de saúde (CNES)",
    label_en="Health establishments (CNES)",
    description_en=(
        "National Register of Health Establishments. Includes the LT (beds) "
        "dataset used by datazoom.saude's load_hospital_beds."
    ),
    period_start=2005,
    period_end=2026,
    requires_month=True,
    supports_state=True,
    datasets=[
        DatasetSpec(
            id="lt",
            label_pt="Leitos hospitalares (CNES-LT)",
            label_en="Hospital beds (CNES-LT)",
            description_en="Available hospital beds per establishment.",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["LT"],
        ),
        DatasetSpec(
            id="dc",
            label_pt="Dados complementares (DC)",
            label_en="Complementary data (DC)",
            description_en="Complementary establishment data.",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["DC"],
        ),
        DatasetSpec(
            id="ee",
            label_pt="Equipes (EE)",
            label_en="Teams (EE)",
            description_en="Health teams registered in the establishment.",
            period_start=2007,
            period_end=2024,
            requires_month=True,
            groups=["EE"],
        ),
        DatasetSpec(
            id="ef",
            label_pt="Estabelecimentos filtrados (EF)",
            label_en="Filtered establishments (EF)",
            description_en="Filtered establishment records.",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["EF"],
        ),
        DatasetSpec(
            id="ep",
            label_pt="Estabelecimentos e profissionais (EP)",
            label_en="Establishments and professionals (EP)",
            description_en="Establishment-professional relationship.",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["EP"],
        ),
        DatasetSpec(
            id="eq",
            label_pt="Equipamentos (EQ)",
            label_en="Equipment (EQ)",
            description_en="Medical equipment per establishment.",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["EQ"],
        ),
        DatasetSpec(
            id="gm",
            label_pt="Gestão e metas (GM)",
            label_en="Management and goals (GM)",
            description_en="Management indicators.",
            period_start=2013,
            period_end=2026,
            requires_month=True,
            groups=["GM"],
        ),
        DatasetSpec(
            id="hb",
            label_pt="Habilitações (HB)",
            label_en="Enablements (HB)",
            description_en="Service enablements of the establishment.",
            period_start=2007,
            period_end=2026,
            requires_month=True,
            groups=["HB"],
        ),
        DatasetSpec(
            id="in",
            label_pt="Incentivos (IN)",
            label_en="Incentives (IN)",
            description_en="Financial incentives.",
            period_start=2012,
            period_end=2026,
            requires_month=True,
            groups=["IN"],
        ),
        DatasetSpec(
            id="pf",
            label_pt="Profissionais (PF)",
            label_en="Professionals (PF)",
            description_en="Health professionals individually linked.",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["PF"],
        ),
        DatasetSpec(
            id="rc",
            label_pt="Regras contratualizadas (RC)",
            label_en="Contracted rules (RC)",
            description_en="Contractualised care rules.",
            period_start=2007,
            period_end=2026,
            requires_month=True,
            groups=["RC"],
        ),
        DatasetSpec(
            id="sr",
            label_pt="Serviço especializado (SR)",
            label_en="Specialised service (SR)",
            description_en="Specialised services of the establishment.",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["SR"],
        ),
        DatasetSpec(
            id="st",
            label_pt="Estabelecimentos (ST)",
            label_en="Establishments (ST)",
            description_en="Main establishment records (header).",
            period_start=2005,
            period_end=2026,
            requires_month=True,
            groups=["ST"],
        ),
    ],
    notes=["CNES has 13 groups (DC, EE, EF, EP, EQ, GM, HB, IN, LT, PF, RC, SR, ST); all mapped."],
)

# --- SIA (outpatient) ------------------------------------------------------
_SIA = SystemSpec(
    id=SystemId.SIA,
    pysus_fn="sia",
    label_pt="Procedimentos ambulatoriais (SIA/SIASUS)",
    label_en="Outpatient procedures (SIA/SIASUS)",
    description_en=(
        "Ambulatory Information System. Outpatient procedures funded by SUS, "
        "organised by type of service."
    ),
    period_start=1994,
    period_end=2026,
    requires_month=True,
    supports_state=True,
    datasets=[
        DatasetSpec(
            id="ambulatory_production",
            label_pt="Produção ambulatorial (PA)",
            label_en="Consolidated outpatient procedures (PA)",
            description_en="Approved outpatient procedures across all specialties.",
            period_start=1994,
            period_end=2026,
            requires_month=True,
            groups=["PA"],
        ),
        DatasetSpec(
            id="medicines",
            label_pt="Medicamentos de alto custo (AM)",
            label_en="High-cost medications (AM)",
            description_en="Distribution and usage of high-cost outpatient medications.",
            period_start=2008,
            period_end=2026,
            requires_month=True,
            groups=["AM"],
        ),
        DatasetSpec(
            id="psychosocial",
            label_pt="RAAS Psicossocial (PS)",
            label_en="RAAS Psychosocial care (PS)",
            description_en="Psychosocial Care Centers (CAPS) records.",
            period_start=2013,
            period_end=2026,
            requires_month=True,
            groups=["PS"],
        ),
        DatasetSpec(
            id="bi",
            label_pt="Boletim de produção ambulatorial (BI)",
            label_en="Ambulatory production bulletin (BI)",
            description_en="Ambulatory production bulletins.",
            period_start=1994,
            period_end=2026,
            requires_month=True,
            groups=["BI"],
        ),
        DatasetSpec(
            id="sa",
            label_pt="SADT ambulatorial (SA)",
            label_en="Ambulatory SADT (SA)",
            description_en="Ambulatory clinical support procedures (SADT).",
            period_start=2008,
            period_end=2026,
            requires_month=True,
            groups=["SA"],
        ),
    ],
    notes=[
        "SIA groups discovered from PySUS catalog: PA, BI, SA, PS. "
        "Additional DATASUS groups (AM, AN, AR, AB, AC, AD, AE) not in current catalog."
    ],
)

# --- PNI (vaccines) --------------------------------------------------------
_PNI = SystemSpec(
    id=SystemId.PNI,
    pysus_fn="pni",
    label_pt="Imunização (SI-PNI)",
    label_en="Immunization (SI-PNI)",
    description_en=(
        "National Immunization Program. Vaccine doses applied across Brazil. "
        "FTP coverage via PySUS is 1994-2019; 2023+ requires manual download."
    ),
    period_start=1994,
    period_end=2019,
    requires_month=False,
    supports_state=True,
    datasets=[
        DatasetSpec(
            id="default",
            label_pt="Doses aplicadas",
            label_en="Applied doses",
            description_en="Vaccine dose records (1994-2019 via FTP).",
            period_start=1994,
            period_end=2019,
        ),
    ],
    notes=[
        "PySUS PNI covers 1994-2019 via FTP.",
        "2023+ requires manual download from DATASUS dashboard (not in PySUS 2.3.0).",
        "MCP will support manual ingest via fetch_vaccines(data_path=...) in Fase 2.",
    ],
)

# --- SINAN (disease notifications) ----------------------------------------
# PySUS-only system (not in datazoom.saude) — bonus coverage.
_SINAN = SystemSpec(
    id=SystemId.SINAN,
    pysus_fn="sinan",
    label_pt="Agravos de notificação (SINAN)",
    label_en="Disease notifications (SINAN)",
    description_en=(
        "Disease Notification Information System. Mandatory notifications such "
        "as dengue, zika, chagas, leprosy, tuberculosis, violence, etc. "
        "Bonus system available via PySUS (not in datazoom.saude)."
    ),
    period_start=2000,
    period_end=2024,
    requires_month=False,
    supports_state=False,
    datasets=[
        DatasetSpec(
            id="deng",
            label_pt="Dengue",
            label_en="Dengue",
            description_en="Dengue notifications.",
            period_start=2000,
            period_end=2024,
            supports_state=False,
        ),
    ],
    notes=[
        "SINAN is keyed by disease code (e.g. DENG, ZIKA, CHAG, HANS, TUBE) rather than state.",
        "Full disease list exposed via describe_dataset(system='sinan').",
    ],
)

# --- CIHA ------------------------------------------------------------------
_CIHA = SystemSpec(
    id=SystemId.CIHA,
    pysus_fn="ciha",
    label_pt="Internação amostral (CIHA)",
    label_en="Sampled hospital admissions (CIHA)",
    description_en="Sampled hospital admissions from private/non-SUS providers.",
    period_start=2010,
    period_end=2026,
    requires_month=True,
    supports_state=True,
    datasets=[
        DatasetSpec(
            id="ciha",
            label_pt="CIHA",
            label_en="CIHA",
            description_en="Sampled hospital admissions.",
            period_start=2010,
            period_end=2026,
            requires_month=True,
        ),
    ],
)

# --- IBGE ------------------------------------------------------------------
_IBGE = SystemSpec(
    id=SystemId.IBGE,
    pysus_fn="ibge",
    label_pt="IBGE",
    label_en="IBGE",
    description_en="IBGE census / geographic reference data.",
    period_start=1991,
    period_end=2022,
    requires_month=False,
    supports_state=False,
    datasets=[
        DatasetSpec(
            id="default",
            label_pt="IBGE",
            label_en="IBGE",
            description_en="Census / geographic data.",
            period_start=1991,
            period_end=2022,
            supports_state=False,
        ),
    ],
)


SYSTEMS: dict[SystemId, SystemSpec] = {
    SystemId.SIM: _SIM,
    SystemId.SINASC: _SINASC,
    SystemId.SIH: _SIH,
    SystemId.CNES: _CNES,
    SystemId.SIA: _SIA,
    SystemId.PNI: _PNI,
    SystemId.SINAN: _SINAN,
    SystemId.CIHA: _CIHA,
    SystemId.IBGE: _IBGE,
}

# Systems in scope for MVP (Fase 1) per user decision.
MVP_SYSTEMS: tuple[SystemId, ...] = (SystemId.SIM, SystemId.SINASC, SystemId.CNES)

# 27 Brazilian federative units + "all".
STATES: tuple[str, ...] = (
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO",
    "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI",
    "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
)
STATE_ALL = "all"


def get_system(sid: str) -> SystemSpec:
    """Return the ``SystemSpec`` for ``sid`` or raise ``KeyError``."""
    try:
        key = SystemId(sid.lower())
    except ValueError as e:
        raise KeyError(
            f"Unknown system '{sid}'. Valid: {[s.value for s in SYSTEMS]}"
        ) from e
    if key not in SYSTEMS:
        raise KeyError(
            f"Unknown system '{sid}'. Valid: {[s.value for s in SYSTEMS]}"
        )
    return SYSTEMS[key]


def get_dataset_spec(system: SystemSpec, dataset: str | None) -> DatasetSpec:
    """Resolve a dataset spec within a system; falls back to the first dataset."""
    if dataset is None:
        return system.datasets[0]
    for d in system.datasets:
        if d.id == dataset:
            return d
    raise KeyError(
        f"Unknown dataset '{dataset}' for system '{system.id.value}'. "
        f"Valid: {[d.id for d in system.datasets]}"
    )


def serialise_system(system: SystemSpec, include_datasets: bool = True) -> dict[str, Any]:
    """JSON-friendly representation of a system for tool output."""
    out: dict[str, Any] = {
        "system": system.id.value,
        "label_en": system.label_en,
        "label_pt": system.label_pt,
        "description_en": system.description_en,
        "period": [system.period_start, system.period_end],
        "requires_month": system.requires_month,
        "supports_state": system.supports_state,
        "notes": system.notes,
    }
    if include_datasets:
        out["datasets"] = [
            {
                "id": d.id,
                "label_en": d.label_en,
                "label_pt": d.label_pt,
                "description_en": d.description_en,
                "period": [d.period_start, d.period_end],
                "requires_month": d.requires_month,
                "groups": d.groups,
            }
            for d in system.datasets
        ]
    return out
