"""
Climate API endpoints
Serves climate projection data for Ghana districts
"""
from typing import List

from fastapi import APIRouter, HTTPException, Query

from app.models.schemas import (
    ClimateVariable,
    ClimateResponse,
    ClimateComparisonResponse,
    ClimateTimeSeriesResponse,
)
from app.data.variables import CLIMATE_VARIABLES
from app.services.real_climate import (
    build_real_climate_comparison,
    build_real_climate_response,
    build_real_climate_timeseries,
    build_headline_figures,
    get_supported_variables,
    has_real_climate_data,
    normalize_percentile,
)

router = APIRouter()

VALID_PERIODS = ["baseline", "2030", "2050", "2080"]


def _data_unavailable(detail: str) -> HTTPException:
    """404 when the data set is loaded but lacks this slice; 503 when nothing is loaded."""
    if not has_real_climate_data():
        return HTTPException(status_code=503, detail="Climate data is not loaded on this server.")
    return HTTPException(status_code=404, detail=detail)


def _percentile_or_400(percentile: str) -> str:
    """Normalize a percentile query value, answering 400 instead of 500 when it is invalid."""
    try:
        return normalize_percentile(percentile)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
RCP_SCENARIOS = ["historical", "rcp26", "rcp45", "rcp85"]
SEA_LEVEL_SCENARIOS = ["historical", "ssp126", "ssp245", "ssp585"]


def _is_sea_level_variable(variable_id: str) -> bool:
    return variable_id == "sea_level_rise"


def _get_valid_scenarios(variable_id: str) -> list[str]:
    return SEA_LEVEL_SCENARIOS if _is_sea_level_variable(variable_id) else RCP_SCENARIOS


def _get_available_variables() -> list[dict]:
    if not has_real_climate_data():
        return CLIMATE_VARIABLES

    supported = get_supported_variables()
    return [var for var in CLIMATE_VARIABLES if var["id"] in supported]


def _resolve_variable(variable_id: str) -> dict | None:
    return next((var for var in _get_available_variables() if var["id"] == variable_id), None)


@router.get("/variables", response_model=List[ClimateVariable])
async def get_climate_variables():
    """
    Get list of all available climate variables with metadata.
    """
    return _get_available_variables()


@router.get("/headlines")
async def get_headline_figures():
    """
    National headline figures for the home page (end of century):
    temperature and rainfall change under medium emissions, and the sea-level
    range from low to high emissions. Computed from the same data as the map.
    """
    figures = build_headline_figures()
    if figures is None:
        raise _data_unavailable("Headline figures are unavailable.")
    return figures


@router.get("/variables/{variable_id}", response_model=ClimateVariable)
async def get_climate_variable(variable_id: str):
    """
    Get metadata for a specific climate variable.
    """
    var = _resolve_variable(variable_id)
    if var:
        return var
    raise HTTPException(status_code=404, detail=f"Variable {variable_id} not found")


@router.get("/{variable}", response_model=ClimateResponse)
async def get_climate_data(
    variable: str,
    period: str = Query(
        "baseline",
        description="Time period: baseline, 2030 (2021-2040), 2050 (2041-2060), or 2080 (2081-2100)",
    ),
    scenario: str = Query("rcp45", description="Emission scenario: historical, rcp26, rcp45, or rcp85"),
    percentile: str = Query("p50", description="Ensemble percentile: p10, p50, or p90"),
):
    """
    Get climate values for all districts for a specific variable, period, and scenario.

    - **variable**: Climate variable ID (e.g., annual_max_temp, annual_precipitation)
    - **period**: Time period (baseline, 2030/2021-2040, 2050/2041-2060, 2080/2081-2100)
    - **scenario**: Emission scenario (historical, rcp26, rcp45, rcp85)
    """
    # Validate variable
    var_info = _resolve_variable(variable)
    if not var_info:
        raise HTTPException(
            status_code=404,
            detail=f"Variable '{variable}' not found. Available: {[v['id'] for v in _get_available_variables()]}"
        )

    # Validate period
    if period not in VALID_PERIODS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid period '{period}'. Valid periods: {VALID_PERIODS}"
        )

    # Validate scenario
    valid_scenarios = _get_valid_scenarios(variable)
    if scenario not in valid_scenarios:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scenario '{scenario}'. Valid scenarios: {valid_scenarios}"
        )

    normalized_percentile = _percentile_or_400(percentile)

    # Handle baseline period
    if period == "baseline":
        scenario = "historical"

    real_response = build_real_climate_response(variable, period, scenario, normalized_percentile)
    if real_response is not None:
        return real_response

    raise _data_unavailable(
        f"Real climate data is unavailable for variable='{variable}', "
        f"period='{period}', scenario='{scenario}', percentile='{normalized_percentile}'."
    )


@router.get("/{variable}/compare", response_model=ClimateComparisonResponse)
async def compare_climate_data(
    variable: str,
    period: str = Query("2050", description="Future time period to compare against baseline"),
    scenario: str = Query("rcp45", description="Emission scenario: rcp26, rcp45, or rcp85"),
    percentile: str = Query("p50", description="Ensemble percentile: p10, p50, or p90"),
):
    """
    Compare baseline climate values with future projections.
    Returns change amounts and percentages for each district.

    - **variable**: Climate variable ID
    - **period**: Future time period (2030/2021-2040, 2050/2041-2060, 2080/2081-2100)
    - **scenario**: Emission scenario (rcp26, rcp45, rcp85)
    """
    # Validate variable
    var_info = _resolve_variable(variable)
    if not var_info:
        raise HTTPException(
            status_code=404,
            detail=f"Variable '{variable}' not found"
        )

    # Validate inputs
    if period not in ["2030", "2050", "2080"]:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Invalid period '{period}'. Valid periods for comparison: "
                "2030 (2021-2040), 2050 (2041-2060), 2080 (2081-2100)"
            )
        )

    valid_comparison_scenarios = [item for item in _get_valid_scenarios(variable) if item != "historical"]
    if scenario not in valid_comparison_scenarios:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scenario '{scenario}'. Valid scenarios: {valid_comparison_scenarios}"
        )

    normalized_percentile = _percentile_or_400(percentile)

    real_response = build_real_climate_comparison(variable, period, scenario, normalized_percentile)
    if real_response is not None:
        return real_response

    raise _data_unavailable(
        f"Real climate comparison data is unavailable for variable='{variable}', "
        f"period='{period}', scenario='{scenario}', percentile='{normalized_percentile}'."
    )


@router.get("/{variable}/timeseries", response_model=ClimateTimeSeriesResponse)
async def get_climate_timeseries(
    variable: str,
    district_id: str = Query(..., description="District ID"),
    scenario: str = Query("rcp45", description="Scenario for future years"),
):
    """Get yearly district climate time series with p10/p50/p90 values."""
    var_info = _resolve_variable(variable)
    if not var_info:
        raise HTTPException(status_code=404, detail=f"Variable '{variable}' not found")

    valid_scenarios = [item for item in _get_valid_scenarios(variable) if item != "historical"]
    if scenario not in valid_scenarios:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scenario '{scenario}'. Valid scenarios: {valid_scenarios}"
        )


    real_response = build_real_climate_timeseries(variable, district_id, scenario)
    if real_response is not None:
        return real_response

    raise _data_unavailable(
        f"Yearly climate time series is unavailable for variable='{variable}', "
        f"district_id='{district_id}', scenario='{scenario}'."
    )


@router.get("/{variable}/range")
async def get_variable_range(
    variable: str,
    period: str = Query("baseline", description="Time period"),
    scenario: str = Query("rcp45", description="Emission scenario"),
    percentile: str = Query("p50", description="Ensemble percentile"),
):
    """
    Get min/max range for a variable across all districts.
    Useful for setting up color scale legends.
    """
    # Get the full climate data
    climate_response = await get_climate_data(variable, period, scenario, percentile)

    values = [d.value for d in climate_response.data]

    return {
        "variable": variable,
        "period": period,
        "scenario": scenario,
        "percentile": climate_response.percentile,
        "min": min(values),
        "max": max(values),
        "mean": round(sum(values) / len(values), 1),
    }
