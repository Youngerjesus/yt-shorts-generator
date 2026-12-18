FROM apache/airflow:3.4.1-python3.12
RUN mkdir -p /opt/airflow/state
COPY --chown=airflow:root scripts/airflow/requirements.txt /tmp/shorts-requirements.txt
RUN pip install --no-cache-dir -r /tmp/shorts-requirements.txt
COPY --chown=airflow:root src/yt_shorts /opt/airflow/src/yt_shorts
COPY --chown=airflow:root examples/story.html /opt/airflow/examples/story.html
COPY --chown=airflow:root dags /opt/airflow/dags
ENV PYTHONPATH=/opt/airflow/src
