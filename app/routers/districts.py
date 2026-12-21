"""
Districts API endpoints
Serves Ghana district boundaries and metadata
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional, List

from app.models.schemas import (
    District,
    DistrictGeoJSON,
    DistrictFeatureCollection,
    DistrictClimate,
    DistrictSummary,
)
from app.routers.climate import _data_unavailable, _get_valid_scenarios, _resolve_variable
from app.services.real_climate import (
    build_real_district_climate,
    build_real_district_summary,
    get_real_grid_point_count,
    get_real_district,
    get_real_district_feature_collection,
    get_real_map_district_feature_collection,
    get_real_district_list,
    get_real_regions,
    GRID_RESOLUTION_KM,
    normalize_percentile,
)

router = APIRouter()

NO_DATA = "District data is not loaded on this server."


@router.get("", response_model=DistrictFeatureCollection)
async def get_all_districts(
    region: Optional[str] = Query(None, description="Filter by region name"),
):
    """
    Get all Ghana districts as GeoJSON FeatureCollection.
    Optionally filter by region.
    """
    real_payload = get_real_district_feature_collection(region)
    if real_payload is not None:
        return real_payload
    raise HTTPException(status_code=503, detail=NO_DATA)


@router.get("/map", response_model=DistrictFeatureCollection)
async def get_map_districts(
    region: Optional[str] = Query(None, description="Filter by region name"),
):
    """
    Get Ghana districts as GeoJSON optimized for map rendering.
    Falls back to the full district payload when the simplified artifact is unavailable.
    """
    real_payload = get_real_map_district_feature_collection(region)
    if real_payload is not None:
        return real_payload

    return await get_all_districts(region)


@router.get("/list", response_model=List[District])
async def list_districts(region: Optional[str] = Query(None, description="Filter by region name")):
    """
    Get list of all districts (without geometry).
    """
    real_districts = get_real_district_list(region)
    if real_districts is not None:
        return real_districts
    raise HTTPException(status_code=503, detail=NO_DATA)


@router.get("/regions")
async def get_regions():
    """
    Get list of all Ghana regions with district counts.
    """
    real_regions = get_real_regions()
    if real_regions is not None:
        return real_regions
    raise HTTPException(status_code=503, detail=NO_DATA)


@router.get("/{district_id}", response_model=DistrictGeoJSON)
async def get_district(district_id: str):
    """
    Get a single district by ID.
    """
    real_district = get_real_district(district_id)
    if real_district is not None:
        return real_district
    raise _data_unavailable(f"District {district_id} not found")


@router.get("/{district_id}/summary", response_model=DistrictSummary)
async def get_district_summary(
    district_id: str,
    variable: str = Query(..., description="Climate variable ID"),
    scenario: str = Query("rcp45", description="Emission scenario for the future periods"),
):
    """
    One district's p10/p50/p90 values for the baseline and every future period,
    with grid-point counts: all the district panel needs in a single request.
    """
    if _resolve_variable(variable) is None:
        raise HTTPException(status_code=404, detail=f"Variable '{variable}' not found")
    valid_scenarios = [s for s in _get_valid_scenarios(variable) if s != "historical"]
    if scenario not in valid_scenarios:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scenario '{scenario}'. Valid scenarios: {valid_scenarios}",
        )

    summary = build_real_district_summary(district_id, variable, scenario)
    if summary is None:
        raise HTTPException(status_code=404, detail=f"No climate data for district {district_id}")
    return summary


@router.get("/{district_id}/climate", response_model=DistrictClimate)
async def get_district_climate(
    district_id: str,
    variable: Optional[str] = Query(None, description="Climate variable ID for resolving real grid counts"),
    period: str = Query("baseline", description="Time period for grid-count lookup"),
    scenario: str = Query("historical", description="Scenario for grid-count lookup"),
    percentile: str = Query("p50", description="Ensemble percentile for grid-count lookup"),
):
    """
    Get full climate data for a specific district.
    """
    try:
        percentile = normalize_percentile(percentile)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    real_district = get_real_district(district_id)
    real_climate = build_real_district_climate(district_id)
    grid_point_count = (
        get_real_grid_point_count(district_id, variable, period, scenario, percentile)
        if variable
        else None
    )
    if real_district is not None and real_climate is not None:
        props = real_district.get("properties", {})
        return {
            "district_id": district_id,
            "district_name": props.get("name", district_id),
            "region": props.get("region", "Ghana"),
            "climate": real_climate,
            "grid_point_count": grid_point_count,
            "grid_resolution_km": GRID_RESOLUTION_KM if grid_point_count is not None else None,
        }

    raise _data_unavailable(f"Real climate data for district {district_id} not found")
