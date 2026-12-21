FROM ghcr.io/osgeo/gdal:ubuntu-small-latest

WORKDIR /app

# Cài thêm libredwg-tools (cung cấp lệnh dwg2dxf để mở file .dwg) và python3-pip
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-pip \
    libredwg-tools \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt

COPY server.py .

EXPOSE 8000
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
