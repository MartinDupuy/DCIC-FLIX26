#!/bin/bash
set -eu

echo "[create-users] Creando usuarios reader_user y writer_user..."

READER_PASSWORD=$(cat /run/secrets/mongo_reader_password | tr -d '\r\n')
WRITER_PASSWORD=$(cat /run/secrets/mongo_writer_password | tr -d '\r\n')

mongosh peliculas-proyectos --eval "
    db.createUser({
        user: 'reader_user',
        pwd: '$READER_PASSWORD',
        roles: [ { role: 'read', db: 'peliculas-proyectos' } ]
    });
    db.createUser({
        user: 'writer_user',
        pwd: '$WRITER_PASSWORD',
        roles: [ { role: 'readWrite', db: 'peliculas-proyectos' } ]
    });
"

echo "[create-users] Usuarios creados exitosamente."
