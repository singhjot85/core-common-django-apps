FROM postgres:14

COPY ./create_database.sh /docker-entrypoint-initdb.d/

RUN sed -i 's/\r$//' /docker-entrypoint-initdb.d/create_database.sh \
    && chmod +x /docker-entrypoint-initdb.d/create_database.sh
