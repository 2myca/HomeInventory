FROM python:3.12-slim
RUN pip install --no-cache-dir Flask==3.0.3
WORKDIR /workspace
COPY services/boxtrack_api /workspace/services/boxtrack_api
COPY tools/groundcore_stub.py /workspace/tools/groundcore_stub.py
# Deliberately no production credentials, MariaDB connection, or exposed API port.
