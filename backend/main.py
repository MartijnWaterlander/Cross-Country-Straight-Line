from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import logging

from spatial_logic import check_country_line

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Straight Line Country Crossing API")

# Setup CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, replace with frontend URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class LineRequest(BaseModel):
    country_name: str
    min_distance_meters: float
    include_ocean: bool = True
    algorithm: str = "brute_force"
    
class GeometryRequest(BaseModel):
    country_name: str
    include_ocean: bool = True
    min_distance_meters: float = 0.0

@app.get("/")
def read_root():
    return {"message": "Straight Line Country Crossing API is running."}

@app.post("/check-line")
def check_line(request: LineRequest):
    """
    Check if a straight line can be drawn across the country without crossing buildings.
    """
    logger.info(f"Received request for {request.country_name} with distance {request.min_distance_meters}m")
    
    try:
        result = check_country_line(request.country_name, request.min_distance_meters, request.include_ocean, request.algorithm)
        return result
    except Exception as e:
        logger.error(f"Error processing request: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

from spatial_logic import get_country_boundary, get_buildings, filter_to_land
import osmnx as ox
import geopandas as gpd
import json

@app.post("/country-geometry")
def fetch_country_geometry(request: GeometryRequest):
    """
    Fetch just the country borders and (optionally) buffered buildings for previewing.
    """
    logger.info(f"Fetching geometry preview for {request.country_name} (ocean={request.include_ocean})")
    try:
        # 1. Fetch Boundary
        gdf_country_wgs84 = get_country_boundary(request.country_name, request.include_ocean)
        country_geom_wgs84 = gdf_country_wgs84.geometry.iloc[0]
        
        # 2. Optionally clip to land if ocean is excluded
        if not request.include_ocean:
            gdf_buildings_wgs84 = get_buildings(gdf_country_wgs84)
            land_geom_wgs84 = filter_to_land(country_geom_wgs84, gdf_buildings_wgs84)
            gdf_country_wgs84 = gpd.GeoDataFrame(geometry=[land_geom_wgs84], crs=gdf_country_wgs84.crs)
            
        country_geojson = json.loads(gdf_country_wgs84.to_json())
        
        # 3. Buffer buildings if distance > 0
        buffers_geojson = None
        if request.min_distance_meters > 0:
            gdf_buildings_wgs84 = get_buildings(gdf_country_wgs84)
            if not gdf_buildings_wgs84.empty:
                gdf_country_proj = ox.projection.project_gdf(gdf_country_wgs84)
                crs_proj = gdf_country_proj.crs
                gdf_buildings_proj = gdf_buildings_wgs84.to_crs(crs_proj)
                buffered_buildings = gdf_buildings_proj.geometry.buffer(request.min_distance_meters)
                
                # Check limit before serializing
                if len(buffered_buildings) <= 20000:
                    buffered_gdf = gpd.GeoDataFrame(geometry=buffered_buildings.values, crs=crs_proj).to_crs(epsg=4326)
                    buffers_geojson = json.loads(buffered_gdf.to_json())
                else:
                    logger.warning(f"Skipping buffered_buildings geojson ({len(buffered_buildings)} polygons) - too large.")
                    
        return {
            "country": country_geojson,
            "buffered_buildings": buffers_geojson
        }
    except Exception as e:
        logger.error(f"Error fetching geometry: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
