import os
import json
import shutil
import tempfile
import subprocess
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

app = FastAPI(title="VN-2000 Gia Lai CAD/DGN Converter v2")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Chuỗi Proj4 hệ tọa độ VN-2000 tỉnh Gia Lai (108°30' - múi 3°, k0 = 0.9999)
VN2000_GIALAI_PROJ = (
    "+proj=tmerc +lat_0=0 +lon_0=108.5 +k=0.9999 +x_0=500000 +y_0=0 "
    "+ellps=WGS84 +towgs84=-191.90441429,-39.30318279,-111.45032835,"
    "0.00928836,-0.01975479,0.00427372,0.252906278 +units=m +no_defs"
)

OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def is_dgn_v8(file_path: str) -> bool:
    try:
        with open(file_path, "rb") as f:
            header = f.read(8)
        return header == OLE2_MAGIC
    except Exception:
        return False


def run_ogr2ogr(input_path: str, output_path: str):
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
    return subprocess.run(cmd, capture_output=True, text=True, timeout=180)


@app.get("/")
def health_check():
    has_dwg2dxf = shutil.which("dwg2dxf") is not None
    return {
        "status": "ok",
        "message": "CAD/DGN to GeoJSON API v2 is running",
        "dwg2dxf_available": has_dwg2dxf,
    }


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

        ogr_input = input_path

        # 1. Xử lý file .DWG bằng dwg2dxf (LibreDWG) -> .DXF trước khi đưa vào ogr2ogr
        if ext == ".dwg":
            dwg2dxf_bin = shutil.which("dwg2dxf")
            if dwg2dxf_bin:
                dxf_path = os.path.join(tmp_dir, "converted.dxf")
                conv = subprocess.run(
                    [dwg2dxf_bin, "-y", "-o", dxf_path, input_path],
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                if os.path.exists(dxf_path) and os.path.getsize(dxf_path) > 0:
                    ogr_input = dxf_path
                else:
                    # Thử chạy dwg2dxf không cờ -o (xuất cùng thư mục)
                    subprocess.run(
                        [dwg2dxf_bin, "-y", input_path],
                        cwd=tmp_dir,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )
                    alt_dxf = os.path.join(tmp_dir, "input.dxf")
                    if os.path.exists(alt_dxf) and os.path.getsize(alt_dxf) > 0:
                        ogr_input = alt_dxf

        # 2. Chuyển sang GeoJSON (VN-2000 Gia Lai -> WGS84)
        result = run_ogr2ogr(ogr_input, output_path)

        if result.returncode != 0 or not os.path.exists(output_path):
            err_msg = (result.stderr or "").strip() or "Không thể giải mã file."

            if ext == ".dgn" and is_dgn_v8(input_path):
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "File này là MicroStation DGN V8 (định dạng độc quyền của Bentley). "
                        "Máy chủ GDAL mã nguồn mở chỉ hỗ trợ trực tiếp DGN V7. "
                        "Hãy mở file trong MicroStation -> File -> Save As -> chọn định dạng DGN V7 hoặc DXF rồi import lại."
                    ),
                )

            if ext == ".dwg":
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Không thể giải mã trực tiếp file DWG này (có thể là phiên bản AutoCAD quá mới hoặc bị lỗi cấu trúc). "
                        "Hãy mở trong AutoCAD -> Save As -> chọn DXF (AutoCAD 2013/2018 DXF) rồi mở trực tiếp trên bản đồ."
                    ),
                )

            raise HTTPException(status_code=422, detail=err_msg)

        with open(output_path, "r", encoding="utf-8") as f:
            geojson_data = json.load(f)

        return JSONResponse(content=geojson_data)

    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="File quá nặng, vượt quá thời gian xử lý (180s).")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
