"""
Districts API endpoints
Serves Ghana district boundaries and metadata
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional, List
import json
from pathlib import Path

from app.models.schemas import (
    District,
    DistrictGeoJSON,
    DistrictFeatureCollection,
    DistrictClimate,
    DistrictSummary,
)
from app.data.mock_data import (
    REGIONS,
    generate_district_id,
    generate_all_districts,
    get_district_climate_data,
)
from app.routers.climate import _get_valid_scenarios, _resolve_variable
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
    has_real_climate_data,
    normalize_percentile,
)

router = APIRouter()

# Ghana bounding box coordinates (approximate)
GHANA_BOUNDS = {
    "min_lat": 3.3,
    "max_lat": 11.2,
    "min_lng": -3.3,
    "max_lng": 1.2,
}

# Generate simple polygon for each district (placeholder - replace with real GeoJSON)
def calculate_centroid(coordinates: list) -> list:
    """Calculate the centroid of a polygon from its coordinates."""
    # For simple polygons, use the average of all vertices
    # coordinates[0] is the outer ring
    ring = coordinates[0]
    # Exclude the closing point (which duplicates the first)
    points = ring[:-1] if ring[0] == ring[-1] else ring

    if not points:
        return [0, 0]

    centroid_lon = sum(p[0] for p in points) / len(points)
    centroid_lat = sum(p[1] for p in points) / len(points)

    return [centroid_lon, centroid_lat]


def generate_district_geometry(region: str, district_index: int, total_in_region: int):
    """Generate a simple rectangular geometry for a district (placeholder)"""
    # This creates mock geometries - replace with real GeoJSON boundaries
    region_centers = {
        "Greater Accra": (5.6, -0.2),
        "Ashanti": (6.7, -1.6),
        "Western": (5.0, -2.0),
        "Central": (5.5, -1.2),
        "Eastern": (6.3, -0.5),
        "Volta": (6.5, 0.5),
        "Northern": (9.5, -1.0),
        "Upper East": (10.8, -0.8),
        "Upper West": (10.3, -2.3),
        "Bono": (7.5, -2.3),
        "Bono East": (7.8, -1.5),
        "Ahafo": (7.0, -2.5),
        "Western North": (6.2, -2.5),
        "Oti": (7.8, 0.3),
        "North East": (10.2, -0.2),
        "Savannah": (9.0, -1.8),
    }

    center = region_centers.get(region, (7.5, -1.0))
    lat, lng = center

    # Create small offset based on district index
    row = district_index // 4
    col = district_index % 4
    offset_lat = row * 0.3 - 0.3
    offset_lng = col * 0.3 - 0.3

    # Create a small polygon
    size = 0.12
    base_lat = lat + offset_lat
    base_lng = lng + offset_lng

    return {
        "type": "Polygon",
        "coordinates": [[
            [base_lng - size, base_lat - size],
            [base_lng + size, base_lat - size],
            [base_lng + size, base_lat + size],
            [base_lng - size, base_lat + size],
            [base_lng - size, base_lat - size],
        ]]
    }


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

    features = []

    for region_name, district_list in REGIONS.items():
        if region and region.lower() != region_name.lower():
            continue

        for idx, district_name in enumerate(district_list):
            district_id = generate_district_id(region_name, district_name)
            geometry = generate_district_geometry(region_name, idx, len(district_list))
            centroid = calculate_centroid(geometry["coordinates"])

            feature = {
                "type": "Feature",
                "properties": {
                    "id": district_id,
                    "name": district_name,
                    "region": region_name,
                    "centroid": centroid,
                },
                "geometry": geometry,
            }
            features.append(feature)

    return {"type": "FeatureCollection", "features": features}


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

    districts = generate_all_districts()

    if region:
        districts = [d for d in districts if d["region"].lower() == region.lower()]

    return districts


@router.get("/regions")
async def get_regions():
    """
    Get list of all Ghana regions with district counts.
    """
    real_regions = get_real_regions()
    if real_regions is not None:
        return real_regions

    return [
        {"name": region, "district_count": len(districts)}
        for region, districts in REGIONS.items()
    ]


@router.get("/{district_id}", response_model=DistrictGeoJSON)
async def get_district(district_id: str):
    """
    Get a single district by ID.
    """
    real_district = get_real_district(district_id)
    if real_district is not None:
        return real_district

    if has_real_climate_data():
        # With real data loaded, an unknown id is a 404, not a made-up rectangle.
        raise HTTPException(status_code=404, detail=f"District {district_id} not found")

    for region_name, district_list in REGIONS.items():
        for idx, district_name in enumerate(district_list):
            d_id = generate_district_id(region_name, district_name)
            if d_id == district_id:
                geometry = generate_district_geometry(region_name, idx, len(district_list))
                centroid = calculate_centroid(geometry["coordinates"])
                return {
                    "type": "Feature",
                    "properties": {
                        "id": d_id,
                        "name": district_name,
                        "region": region_name,
                        "centroid": centroid,
                    },
                    "geometry": geometry,
                }

    raise HTTPException(status_code=404, detail=f"District {district_id} not found")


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

    if has_real_climate_data():
        raise HTTPException(status_code=404, detail=f"Real climate data for district {district_id} not found")

    for region_name, district_list in REGIONS.items():
        for district_name in district_list:
            d_id = generate_district_id(region_name, district_name)
            if d_id == district_id:
                climate_data = get_district_climate_data(district_name, region_name)
                if real_climate:
                    for variable_id, values in real_climate.items():
                        climate_data.setdefault(variable_id, {}).update(values)
                return {
                    "district_id": d_id,
                    "district_name": district_name,
                    "region": region_name,
                    "climate": climate_data,
                    "grid_point_count": grid_point_count,
                    "grid_resolution_km": GRID_RESOLUTION_KM if grid_point_count is not None else None,
                }

    raise HTTPException(status_code=404, detail=f"District {district_id} not found")
