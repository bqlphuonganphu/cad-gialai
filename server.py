Python
import os
import json
import shutil
import tempfile
import subprocess
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

app = FastAPI(title="VN-2000 Gia Lai CAD/DGN Converter")

# Cho phép trang web HTML gọi API từ mọi domain / localhost
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Chuỗi Proj4 hệ tọa độ VN-2000 tỉnh Gia Lai (108°30' - múi 3°, k0=0.9999)
VN2000_GIALAI_PROJ = (
    "+proj=tmerc +lat_0=0 +lon_0=108.5 +k=0.9999 +x_0=500000 +y_0=0 "
    "+ellps=WGS84 +towgs84=-191.90441429,-39.30318279,-111.45032835,"
    "0.00928836,-0.01975479,0.00427372,0.252906278 +units=m +no_defs"
)


@app.get("/")
def health_check():
    return {"status": "ok", "message": "CAD/DGN to GeoJSON API is running"}


@app.post("/convert")
async def convert_cad_file(file: UploadFile = File(...)):
    filename = file.filename or "input.dgn"
    ext = os.path.splitext(filename)[1].lower()

    if ext not in (".dgn", ".dwg", ".dxf"):
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ định dạng .dgn, .dwg, .dxf")

    tmp_dir = tempfile.mkdtemp(prefix="cad_conv_")
    try:
        input_path = os.path.join(tmp_dir, f"input{ext}")
        output_path = os.path.join(tmp_dir, "output.geojson")

        with open(input_path, "wb") as f:
            shutil.copyfileobj(file.file, f)

        # Dùng ogr2ogr chuyển trực tiếp từ VN-2000 Gia Lai sang WGS84 (EPSG:4326)
        cmd = [
            "ogr2ogr",
            "-f", "GeoJSON",
            output_path,
            input_path,
            "-s_srs", VN2000_GIALAI_PROJ,
            "-t_srs", "EPSG:4326",
            "-skipfailures",
            "-dim", "XY",
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)

        if result.returncode != 0 or not os.path.exists(output_path):
            err_msg = result.stderr.strip() or "Không thể giải mã file."
            if ext == ".dwg" and "Unable to open datasource" in err_msg:
                err_msg = (
                    "GDAL trên máy chủ này chưa có driver DWG (cần bản GDAL có LibreDWG/ODA). "
                    "Hãy dùng Docker hoặc xuất sang .DXF."
                )
            raise HTTPException(status_code=422, detail=err_msg)

        with open(output_path, "r", encoding="utf-8") as f:
            geojson_data = json.load(f)

        return JSONResponse(content=geojson_data)

    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="File quá nặng, vượt quá thời gian xử lý (120s).")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)