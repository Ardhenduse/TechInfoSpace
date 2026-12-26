FROM pgvector/pgvector:pg16

COPY infrastructure/postgres/init.sql /docker-entrypoint-initdb.d/init.sql

EXPOSE 5432
