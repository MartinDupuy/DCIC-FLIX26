FROM python:3.12-slim

WORKDIR /app

COPY services/recommender-service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY libs/flix_common /libs/flix_common
RUN pip install --no-cache-dir /libs/flix_common

COPY services/recommender-service/main.py /app/main.py

ENV PORT=8000
EXPOSE 8000

CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
