import osmnx as ox
import geopandas as gpd
from shapely.ops import polygonize, unary_union
from shapely.geometry import LineString, Point, Polygon, MultiPolygon
import shapely
import networkx as nx
import numpy as np
import logging

logger = logging.getLogger(__name__)

# Configure OSMnx to use a local cache
ox.settings.use_cache = True
ox.settings.log_console = True

def get_country_boundary(country_name: str, include_ocean: bool) -> gpd.GeoDataFrame:
    """Fetch the administrative boundary of a country and optionally clip it to land."""
    logger.info(f"Fetching boundary for {country_name}")
    try:
        # Get place by name
        gdf = ox.geocode_to_gdf(country_name)
        return gdf
    except Exception as e:
        logger.error(f"Failed to fetch country boundary: {str(e)}")
        raise ValueError(f"Could not find boundary for {country_name}")

def get_buildings(gdf_boundary: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Fetch all buildings within the given boundary."""
    logger.info("Fetching buildings (this may take a while for large areas)...")
    try:
        # Get polygon geometry
        geom = gdf_boundary.geometry.iloc[0]
        # Fetch buildings
        buildings = ox.features_from_polygon(geom, tags={"building": True})
        return buildings
    except Exception as e:
        logger.error(f"Failed to fetch buildings: {str(e)}")
        raise ValueError("Error fetching building data. The area might be too large.")

def filter_to_land(polygon, buildings):
    """Filter the administrative boundary to just the landmass by splitting with the coastline."""
    try:
        coastline = ox.features_from_polygon(polygon, tags={"natural": "coastline"})
        if coastline.empty:
            return polygon  # No coastline, probably landlocked
            
        lines = list(coastline.geometry) + [polygon.exterior]
        # Polygonize creates polygons from the split segments
        polys = list(polygonize(unary_union(lines)))
        
        if not polys:
            return polygon
            
        # Select the polygon that contains the highest number of buildings
        # We can just check intersection of building centroids
        centroids = buildings.geometry.centroid
        
        max_buildings = -1
        best_poly = polygon
        
        for p in polys:
            count = centroids.within(p).sum()
            if count > max_buildings:
                max_buildings = count
                best_poly = p
                
        logger.info(f"Filtered boundary to landmass. Found {len(polys)} sub-polygons. Best has {max_buildings} buildings.")
        return best_poly
    except Exception as e:
        logger.warning(f"Could not filter to land: {str(e)}. Using original polygon.")
        return polygon

def generate_candidate_lines(polygon, num_points=100) -> list[LineString]:
    """Generates a set of candidate straight lines across a polygon."""
    # This is a simplified approach:
    # 1. Get points along the exterior boundary
    # 2. Connect pairs of points to form lines
    logger.info(f"Generating candidate lines with {num_points} boundary points")
    
    if isinstance(polygon, MultiPolygon):
        # Simplification: use the largest polygon if it's a multipolygon
        polygons = list(polygon.geoms)
        polygon = max(polygons, key=lambda p: p.area)
        
    exterior = polygon.exterior
    length = exterior.length
    
    # Generate points evenly spaced along boundary
    points = []
    for i in range(num_points):
        points.append(exterior.interpolate(i / num_points, normalized=True))
        
    lines = []
    # Create lines between all pairs of points (O(N^2) so keep num_points reasonable)
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            line = LineString([points[i], points[j]])
            # A valid candidate must be completely within the country
            # Using 'within' or 'covered_by'
            # Note: Because countries are complex shapes (concave), a straight line
            # between two border points might exit and re-enter the country.
            if line.covered_by(polygon):
                 lines.append(line)
                 
    logger.info(f"Generated {len(lines)} valid candidate lines entirely inside country.")
    return lines

def check_country_line(country_name: str, min_distance_meters: float, include_ocean: bool = True) -> dict:
    """Core logic to find a valid straight line."""
    
    # 1. Fetch Boundary
    gdf_country_wgs84 = get_country_boundary(country_name, include_ocean)
    country_geom_wgs84 = gdf_country_wgs84.geometry.iloc[0]
    
    # Reproject to a local CRS for accurate meter-based measurements
    # EPSG:3857 (Web Mercator) is a decent global approximation for visualization,
    # but for accurate buffering, a local UTM zone is better. We'll use osmnx built-in projection.
    # 2. Fetch Buildings First (Needed for land filtering)
    gdf_buildings_wgs84 = get_buildings(gdf_country_wgs84)
    
    # 2.5 Optionally clip to land
    if not include_ocean:
        logger.info("Extracting landmass only...")
        land_geom_wgs84 = filter_to_land(country_geom_wgs84, gdf_buildings_wgs84)
        gdf_country_wgs84 = gpd.GeoDataFrame(geometry=[land_geom_wgs84], crs=gdf_country_wgs84.crs)
        country_geom_wgs84 = land_geom_wgs84

    # Reproject to a local CRS for accurate meter-based measurements
    gdf_country_proj = ox.projection.project_gdf(gdf_country_wgs84)
    country_geom_proj = gdf_country_proj.geometry.iloc[0]
    crs_proj = gdf_country_proj.crs
    
    # Buildings are already fetched
    if gdf_buildings_wgs84.empty:
        logger.warning("No buildings found in this area.")
        gdf_buildings_proj = gpd.GeoDataFrame(geometry=[], crs=crs_proj)
    else:
        gdf_buildings_proj = gdf_buildings_wgs84.to_crs(crs_proj)

    # 3. Buffer Buildings
    logger.info(f"Buffering buildings by {min_distance_meters} meters...")
    buffered_buildings = gdf_buildings_proj.geometry.buffer(min_distance_meters)
    
    # Combine all buffered buildings into a single geometry for fast intersection checking
    # Or use a spatial index. union_all() is good for Shapely 2.0+
    logger.info("Combining buffered building geometries...")
    if not buffered_buildings.empty:
        combined_obstacles = shapely.union_all(buffered_buildings.values)
    else:
        combined_obstacles = Polygon()

    # 4. Generate Candidate Lines
    candidate_lines = generate_candidate_lines(country_geom_proj, num_points=50)
    
    if not candidate_lines:
        return {
            "possible": False,
            "message": "No valid straight lines could be drawn entirely within the country borders (due to country shape)."
        }

    # 5. Check Intersections and Find Longest
    logger.info("Checking lines against building buffers...")
    longest_valid_line = None
    max_length = 0
    
    # Optional: spatial index could be used here if keeping buildings separate.
    # Since we unioned them, we just check intersection.
    for line in candidate_lines:
        if not combined_obstacles.intersects(line):
            length = line.length
            if length > max_length:
                max_length = length
                longest_valid_line = line
                
    if longest_valid_line:
        # Convert back to WGS84 for frontend display
        valid_line_gdf = gpd.GeoDataFrame(geometry=[longest_valid_line], crs=crs_proj)
        valid_line_wgs84 = valid_line_gdf.to_crs(epsg=4326).geometry.iloc[0]
        
        # Format GeoJSON for frontend
        import json
        
        # Serialize country
        country_geojson = json.loads(gdf_country_wgs84.to_json())
        
        # Serialize buffered buildings (approximate for visualization, might be heavy)
        # We'll just return the bounding box or simplified version if it's too big, 
        # but for small countries returning the raw buffers is okay.
        buffered_gdf = gpd.GeoDataFrame(geometry=[combined_obstacles], crs=crs_proj).to_crs(epsg=4326)
        buffers_geojson = json.loads(buffered_gdf.to_json())
        
        # Serialize Line
        line_geojson = shapely.geometry.mapping(valid_line_wgs84)

        return {
            "possible": True,
            "max_length_km": round(max_length / 1000.0, 3),
            "geojson": {
                "country": country_geojson,
                "buffered_buildings": buffers_geojson,
                "line": line_geojson
            }
        }
    else:
        return {
            "possible": False,
            "message": "All straight lines across the country intersect buildings."
        }
