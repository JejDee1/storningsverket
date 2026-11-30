# Optional. The supported way to run this project is native Python on Windows.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY config.example.yaml ./
ENV STV_CONFIG=/app/config.yaml
EXPOSE 8000
CMD ["python", "-m", "storningsverket", "serve", "--host", "0.0.0.0"]
