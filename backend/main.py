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
        result = check_country_line(request.country_name, request.min_distance_meters, request.include_ocean)
        return result
    except Exception as e:
        logger.error(f"Error processing request: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
