"""Read-only, user-initiated point intersections with published city GIS layers."""
import json
import math
import urllib.parse
from core import fetch

BASE="https://gis.elizabethtownky.org/server/rest/services/ZoningMap/MapServer"
LAYERS=(
    (2,"Base zoning","Zone"),
    (1,"Overzone","Title"),
    (0,"Zoning amendments","HearingNumber"),
)
COUNTY_LINKS=(
    ("County GIS directory","https://www.hardincountyky.gov/336/Geographic-Information-Systems-GIS"),
    ("County ArcGIS map gallery","https://hcgo.maps.arcgis.com/home/index.html"),
    ("County search map","https://experience.arcgis.com/experience/68721242014a493e8f8bc2d02d112d9c"),
    ("County industrial tax map","https://hcgo.maps.arcgis.com/apps/instant/nearby/index.html?appid=e987e76d47b5426b9e1f168c268affd2"),
    ("County planning and zoning","https://www.hcpdc.com/zoning"),
)
def validate(lat,lon):
    if not (math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180):
        raise ValueError("Invalid coordinates")

def query_city(lat,lon,fetcher=fetch):
    validate(lat,lon)
    results=[]
    for layer,label,field in LAYERS:
        url=f"{BASE}/{layer}/query?"+urllib.parse.urlencode({"f":"json","geometry":f"{lon},{lat}","geometryType":"esriGeometryPoint","inSR":4326,"spatialRel":"esriSpatialRelIntersects","outFields":field,"returnGeometry":"false"})
        row={"layer":layer,"label":label,"field":field,"source":url,"values":[],"status":"Unavailable"}
        try:
            data,_,_=fetcher(url,2*1024*1024)
            result=json.loads(data)
            if result.get("error") or not isinstance(result.get("features"),list):raise ValueError("Invalid GIS response")
            values=[str(f["attributes"][field]) for f in result["features"] if f.get("attributes",{}).get(field) is not None]
            row["values"]=sorted(set(values))
            row["status"]="Match" if values else ("Features returned without label" if result["features"] else "No intersecting feature returned")
            if result.get("exceededTransferLimit"):row["status"]+=" (partial response)"
        except Exception:pass
        results.append(row)
    return results

def preview_url(lat,lon):
    validate(lat,lon)
    delta=.008
    bbox=f"{max(-180,lon-delta)},{max(-90,lat-delta)},{min(180,lon+delta)},{min(90,lat+delta)}"
    return BASE+"/export?"+urllib.parse.urlencode({"bbox":bbox,"bboxSR":4326,"imageSR":4326,"size":"850,550","layers":"show:0,1,2","format":"png32","f":"image"})

# Census boundaries are geographic context, not zoning, title, tax, or permit determinations.
CENSUS_BASE="https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Current/MapServer"
CENSUS_LAYERS=((82,"Census county"),(28,"Census incorporated place"))

def query_boundaries(lat,lon,fetcher=fetch):
    validate(lat,lon)
    results=[]
    for layer,label in CENSUS_LAYERS:
        url=f"{CENSUS_BASE}/{layer}/query?"+urllib.parse.urlencode({"f":"json","geometry":f"{lon},{lat}","geometryType":"esriGeometryPoint","inSR":4326,"spatialRel":"esriSpatialRelIntersects","where":"STATE='21'","outFields":"NAME,GEOID","returnGeometry":"false"})
        row={"layer":layer,"label":label,"source":url,"values":[],"status":"Unavailable"}
        try:
            data,_,_=fetcher(url,2*1024*1024)
            result=json.loads(data)
            if result.get("error") or not isinstance(result.get("features"),list):raise ValueError("Invalid GIS response")
            row["values"]=[f"{f['attributes']['NAME']} (GEOID {f['attributes']['GEOID']})" for f in result["features"] if f.get("attributes",{}).get("NAME") and f["attributes"].get("GEOID")]
            row["status"]="Match" if row["values"] else ("Feature labels missing" if result["features"] else "No intersecting Kentucky feature returned")
            if result.get("exceededTransferLimit"):row["status"]+=" (partial response)"
        except Exception:pass
        results.append(row)
    return results
