FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

COPY *.py ./
COPY tampilan_kositasi_template.html ./

RUN mkdir -p /app/hasil_slr

CMD ["python", "jalankan.py"]
