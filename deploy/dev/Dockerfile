FROM python:3.12-slim

# Only the three dependencies required to initialize the existing MariaDB
# schema and run the migration tooling; production Flask is not served.
RUN pip install --no-cache-dir \
    Flask==3.0.3 \
    PyMySQL==1.1.1 \
    requests==2.32.3

WORKDIR /workspace
