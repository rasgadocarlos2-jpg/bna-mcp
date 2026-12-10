FROM python:3.12-slim

RUN groupadd -r bna && useradd -r -g bna bna

WORKDIR /app

COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py ./

USER bna

CMD ["python", "-m", "server"]
