FROM python:3.13-alpine

# tzdata: el cambio de dia y last_update usan la zona horaria de Home Assistant
RUN apk add --no-cache tzdata \
    && pip install --no-cache-dir paho-mqtt==2.1.0

COPY app /app
WORKDIR /app
ENV PYTHONUNBUFFERED=1

CMD ["python3", "main.py"]
