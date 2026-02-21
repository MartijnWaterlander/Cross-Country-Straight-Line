# 🌍 Straight Line Country Crossing Checker 🗺️

Welcome to the **Straight Line Country Crossing Checker**! This interactive web application answers a simple but incredibly complex geographical question: 

*Can you draw a perfectly straight line from one side of a country to the other without hitting a single building?*

![App Functionality Demo](file:///C:/Users/marti/.gemini/antigravity/brain/13451a83-60f0-4b31-b623-0f80f53c7117/monaco_demo_1771689004126.webp)

## 🌟 Core Functionality Overview

This application bridges a lightweight, modern React frontend with a high-performance Python spatial analysis backend to compute valid traversal paths in real-time. 

### 1. 📍 Interactive Previews
When you select a country from the dropdown, the map instantly snaps to it and dynamically fetches the precise outline from OpenStreetMap. 

### 2. 🏛️ Dynamic Building Footprint Avoidance
The engine downloads the literal footprint of **every single building in the chosen country**. You can input a "Minimum Distance to Buildings" (e.g., 50 meters), and the system dynamically generates buffered geometries (red zones) around every structure in the country that the line is mathematically prohibited from crossing.

### 3. 🌊 Ocean & Territorial Water Clipping
Countries like Monaco have massive sweeping bays. By toggling the **"Include Ocean"** setting off, the backend uses coastline data to perfectly shear the country boundary down to its bare landmass. The straight line is forced to stay strictly on land!

### 4. 🧮 Multi-Algorithm Search Engine
Finding a gap in a country like Singapore (with >100,000 buildings) requires serious computational power. The engine ships with three selectable algorithms, backed by an R-Tree (`STRTree`) spatial index for massive performance leaps:
- **Iterative Refinement (Fast & Precise)**: Scans a coarse grid, finds zones the line *almost* makes it through, and rapidly "zooms in" mathematically to fire 80+ micro-adjusted angles through tiny structural gaps. *Highly recommended!*
- **Monte Carlo Randomization**: Abandons rigid geometry, blasting 1,500 completely random, rapid-fired angles across the country border to squeeze through awkward bottlenecks fast.
- **Brute Force (Coarse)**: Standard N² check, checking 1,770 structural angles generated systematically across the perimeter. 

---

## 🚀 How to Run the App Locally

### Prerequisites
- Python 3.10+
- Modern Web Browser

### 1. Start the Backend Server
First, you'll need to install the dependencies and run the Python FastAPI server.

```bash
# Navigate to the backend directory
cd backend

# Create a virtual environment
python -m venv venv

# Activate the virtual environment
# Windows:
.\venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

# Install requirements
pip install -r requirements.txt

# Run the backend Application server
python main.py
```
*The backend server will spin up on `http://0.0.0.0:8001`.*

### 2. Open the Frontend Interface
The frontend purposefully requires zero build steps! It is constructed using a high-performance HTML/React/Tailwind stack loaded via CDN.

Simply navigate to your project directory and open the frontend file in your web browser:
```text
frontend/index.html
```

*(You can simply double-click the `index.html` file in your File Explorer, or use the "Live Server" extension in VS Code!)*

---

## 🛠️ Tech Stack & Engineering Highlights

### **Frontend**
- **React 18** (Stand-alone via Babel compiler on the fly).
- **TailwindCSS** for a fluid, responsive, modern UI design scheme.
- **LeafletJS + React Leaflet** mapped to Carto light tiles for brilliant spatial viz.

### **Backend**
- **Python / FastAPI** powering lightning fast endpoints with native concurrent IO.
- **OSMnx** for pinging the Overpass API, downloading and managing raw map element extractions (polygons, coastlines).
- **GeoPandas & Shapely** performing heavy Coordinate Reference System (CRS) local reprojections (EPSG:3857 approximations) to provide true Cartesian distance measurements (meters).
- **STR-Tree (R-Tree Index)**: The secret sauce. Instead of merging buildings, the engine builds binary spatial lookup trees against the arrays, allowing line intersection checks to compute in milliseconds instead of minutes.
