FROM python:3.13-slim

RUN useradd --create-home motor
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY motor/ motor/
COPY config/ config/
RUN mkdir -p dados && chown motor:motor dados

USER motor
EXPOSE 8000
CMD ["python", "-m", "motor.app"]
