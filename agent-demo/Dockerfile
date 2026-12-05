FROM python:3.12-slim
WORKDIR /app
COPY agent-demo/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY agent-demo/app /app/app
ENV PYTHONPATH=/app
EXPOSE 8081
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8081"]
