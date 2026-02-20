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
    """Generates a set of candidate straight lines across a polygon (Brute Force)."""
    logger.info(f"Generating brute-force candidate lines with {num_points} boundary points")
    
    if isinstance(polygon, MultiPolygon):
        polygons = list(polygon.geoms)
        polygon = max(polygons, key=lambda p: p.area)
        
    exterior = polygon.exterior
    
    points = []
    for i in range(num_points):
        points.append(exterior.interpolate(i / num_points, normalized=True))
        
    lines = []
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            line = LineString([points[i], points[j]])
            if line.covered_by(polygon):
                 lines.append(line)
                 
    logger.info(f"Generated {len(lines)} valid candidate lines entirely inside country.")
    return lines

def generate_monte_carlo_lines(polygon, num_lines=1500) -> list[LineString]:
    """Generates completely random candidate lines (Monte Carlo)."""
    logger.info(f"Generating {num_lines} randomized candidate lines...")
    import random
    if isinstance(polygon, MultiPolygon):
        polygons = list(polygon.geoms)
        polygon = max(polygons, key=lambda p: p.area)
        
    exterior = polygon.exterior
    lines = []
    # Try multiple times to get the requested number of valid interior lines
    for _ in range(num_lines * 5):
        p1 = exterior.interpolate(random.random(), normalized=True)
        p2 = exterior.interpolate(random.random(), normalized=True)
        line = LineString([p1, p2])
        if line.covered_by(polygon):
             lines.append(line)
             if len(lines) >= num_lines:
                 break
                 
    logger.info(f"Generated {len(lines)} valid random lines.")
    return lines

def check_line_intersections(line: LineString, tree, buffered_buildings) -> int:
    """Helper to count intersections for a line."""
    if tree is None: return 0
    indices = tree.query(line)
    count = 0
    for idx in indices:
        if buffered_buildings.values[idx].intersects(line):
            count += 1
    return count

def run_iterative_search(polygon, tree, buffered_buildings):
    logger.info("Starting iterative search: Phase 1 (coarse)")
    import random
    if isinstance(polygon, MultiPolygon):
        polygons = list(polygon.geoms)
        polygon = max(polygons, key=lambda p: p.area)
        
    exterior = polygon.exterior
    num_points_1 = 30
    pts_info = [(i / num_points_1) for i in range(num_points_1)]
    
    lines_phase1 = []
    for i in range(len(pts_info)):
        for j in range(i + 1, len(pts_info)):
            l = LineString([exterior.interpolate(pts_info[i], normalized=True), 
                            exterior.interpolate(pts_info[j], normalized=True)])
            if l.covered_by(polygon):
                lines_phase1.append((l, pts_info[i], pts_info[j]))
                
    best_valid = None
    best_valid_len = 0
    candidate_almost = []
    
    for l, t1, t2 in lines_phase1:
        hits = check_line_intersections(l, tree, buffered_buildings)
        if hits == 0:
            if l.length > best_valid_len:
                best_valid_len = l.length
                best_valid = l
        else:
             if hits < 15: # Almost valid!
                candidate_almost.append((hits, l, t1, t2))
                
    logger.info(f"Phase 1 complete. valid found: {best_valid is not None}. Refining top 15 almost-valid candidate zones...")
    candidate_almost.sort(key=lambda x: (x[0], -x[1].length))
    top_candidates = candidate_almost[:15]
    
    # Phase 2: zoom in
    for hits, l, t1, t2 in top_candidates:
        # wiggle around t1 and t2 with high density
        for _ in range(80):
            nt1 = (t1 + random.uniform(-0.02, 0.02)) % 1.0
            nt2 = (t2 + random.uniform(-0.02, 0.02)) % 1.0
            nl = LineString([exterior.interpolate(nt1, normalized=True), exterior.interpolate(nt2, normalized=True)])
            if nl.covered_by(polygon):
                if check_line_intersections(nl, tree, buffered_buildings) == 0:
                    if nl.length > best_valid_len:
                        best_valid_len = nl.length
                        best_valid = nl
                        
    return best_valid

def check_country_line(country_name: str, min_distance_meters: float, include_ocean: bool = True, algorithm: str = "brute_force") -> dict:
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
    logger.info("Building spatial index for buffered buildings...")
    if not buffered_buildings.empty:
        tree = shapely.STRtree(buffered_buildings.values)
    else:
        tree = None

    # 4. Generate & Check Lines based on algorithm
    longest_valid_line = None
    max_length = 0
    
    if algorithm == "iterative":
        longest_valid_line = run_iterative_search(country_geom_proj, tree, buffered_buildings)
        if longest_valid_line:
            max_length = longest_valid_line.length
    else:
        if algorithm == "monte_carlo":
            candidate_lines = generate_monte_carlo_lines(country_geom_proj, num_lines=1500)
        else: # Default back to brute_force
            candidate_lines = generate_candidate_lines(country_geom_proj, num_points=60) # Increased to 60, approx 1770 lines
            
        logger.info(f"Checking {len(candidate_lines)} lines against building buffers using STRtree...")
        for line in candidate_lines:
            intersects_building = False
            if tree is not None:
                intersecting_indices = tree.query(line)
                for idx in intersecting_indices:
                    if buffered_buildings.values[idx].intersects(line):
                        intersects_building = True
                        break
                        
            if not intersects_building:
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
        # We skip returning raw buffers if there are too many, otherwise it crashes frontend
        if len(buffered_buildings) > 20000:
            logger.warning(f"Skipping buffered_buildings geojson ({len(buffered_buildings)} polygons) - too large for frontend.")
            buffers_geojson = None
        else:
            buffered_gdf = gpd.GeoDataFrame(geometry=buffered_buildings.values, crs=crs_proj).to_crs(epsg=4326)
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
