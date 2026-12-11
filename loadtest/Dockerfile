# The official Locust image plus the Postgres driver the test uses to pick real
# order items at the start. Used by the `loadtest` service in docker-compose.yml.
FROM locustio/locust:2.48.0
RUN pip install --no-cache-dir "psycopg[binary]==3.3.10"
