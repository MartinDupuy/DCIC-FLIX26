#!/usr/bin/env python3
"""
scripts/test_data_layer_roundtrip.py

Script de prueba de integración de punta a punta (roundtrip) entre
DataReaderClient y DataWriterClient contra los microservicios activos en Docker.
"""

import sys
import uuid

from flix_common.client import (
    DataReaderClient,
    DataReaderClientError,
    DataWriterClient,
    DataWriterClientError,
)
from flix_common.contracts.audit import AnomalyType, AuditEntry
from flix_common.contracts.data_reader import AuditDetailsParams, PaginationParams
from flix_common.contracts.data_writer import (
    BulkUpdateMovieItem,
    BulkUpdateMoviesParams,
    MovieUpdateFields,
)
from flix_common.secrets import load_secret


def main() -> int:
    print("=" * 70)
    print("DCIC-Flix26: Verificación Roundtrip de Capa de Datos (E1)")
    print("=" * 70)

    # 1. Carga de tokens
    try:
        catalog_token = load_secret("catalog_token")
        cleaning_token = load_secret("cleaning_agent_token")
        print("[OK] Secretos 'catalog_token' y 'cleaning_agent_token' cargados.")
    except (FileNotFoundError, OSError) as e:
        print(f"[FAIL] Error cargando secretos: {e}")
        return 1

    reader_client = DataReaderClient(base_url="http://data-reader:8000", token=catalog_token)
    writer_client = DataWriterClient(base_url="http://data-writer:8000", token=cleaning_token)

    # 2. Verificación de Health
    r_health = reader_client.check_health()
    w_health = writer_client.check_health()
    assert r_health.get("status") == "healthy", f"data-reader no healthy: {r_health}"
    assert w_health.get("status") == "healthy", f"data-writer no healthy: {w_health}"
    print("[OK] Healthcheck positivo en data-reader y data-writer (200 OK).")

    # 3. Verificación de RBAC con clientes tipados
    unauth_writer = DataWriterClient(base_url="http://data-writer:8000", token=None)
    try:
        unauth_writer.check_health()  # /health es público
        # intento de mutación sin token debe fallar con 401
        unauth_writer.update_curation_state({"completed": False, "phase": "cleaning"})
        print("[FAIL] data-writer no rechazó petición sin token.")
        return 1
    except DataWriterClientError as e:
        assert e.status_code == 401, f"Esperado 401, recibido {e.status_code}"
        print("[OK] data-writer rechaza peticiones sin token con 401 Unauthorized.")

    foreign_writer = DataWriterClient(base_url="http://data-writer:8000", token=catalog_token)
    try:
        foreign_writer.update_curation_state({"completed": False, "phase": "cleaning"})
        print("[FAIL] data-writer no rechazó token de catalog-service.")
        return 1
    except DataWriterClientError as e:
        assert e.status_code == 403, f"Esperado 403, recibido {e.status_code}"
        print("[OK] data-writer rechaza token ajeno de catalog_service con 403 Forbidden.")

    bad_reader = DataReaderClient(base_url="http://data-reader:8000", token="invalid_token_123")
    try:
        bad_reader.get_movies()
        print("[FAIL] data-reader no rechazó token inválido.")
        return 1
    except DataReaderClientError as e:
        assert e.status_code == 403, f"Esperado 403, recibido {e.status_code}"
        print("[OK] data-reader rechaza token inválido con 403 Forbidden.")

    # 4. Roundtrip de Lectura y Mutación de Películas
    movies_page = reader_client.get_movies(pagination=PaginationParams(page_size=1))
    items = movies_page.get("items", []) if isinstance(movies_page, dict) else movies_page
    assert len(items) > 0, "No se encontraron películas en data-reader"
    target_movie = items[0]
    movie_id = target_movie.get("id") or target_movie.get("_id")
    original_title = target_movie["title"]

    test_title = f"{original_title} [TEST_ROUNDTRIP_{uuid.uuid4().hex[:6]}]"

    # Actualizar mediante DataWriterClient
    update_res = writer_client.bulk_update_movies(
        BulkUpdateMoviesParams(
            items=[
                BulkUpdateMovieItem(
                    id=movie_id,
                    set=MovieUpdateFields(title=test_title),
                )
            ]
        )
    )
    assert update_res.matched_count == 1, "No matcheó la película en bulk_update"
    print(f"[OK] Película '{movie_id}' actualizada mediante DataWriterClient.")

    # Leer mediante DataReaderClient y comprobar cambio
    updated_movie = reader_client.get_movie_by_id(movie_id)
    assert updated_movie is not None, "get_movie_by_id retornó None"
    assert updated_movie["title"] == test_title, (
        "El título no se actualizó correctamente en lectura"
    )
    print(
        "[OK] Lectura en DataReaderClient refleja inmediatamente la mutación de DataWriterClient."
    )

    # Restaurar película a su título original
    writer_client.bulk_update_movies(
        BulkUpdateMoviesParams(
            items=[
                BulkUpdateMovieItem(
                    id=movie_id,
                    set=MovieUpdateFields(title=original_title),
                )
            ]
        )
    )
    restored_movie = reader_client.get_movie_by_id(movie_id)
    assert restored_movie["title"] == original_title, "Fallo al restaurar título original"
    print("[OK] Título original de la película restaurado con éxito.")

    # 5. Roundtrip de Auditoría Idempotente ($setOnInsert)
    probe_id = f"probe_rt_{uuid.uuid4().hex[:8]}"
    audit_entry = AuditEntry(
        entity_type="movie",
        entity_id=probe_id,
        anomaly_type=AnomalyType.INVALID_YEAR,
        description="Año inválido corregido en test roundtrip",
        before={"year": "unknown"},
        after={"year": 1999},
    )

    batch_res_1 = writer_client.save_audit_batch([audit_entry])
    assert batch_res_1.saved_count == 1
    assert batch_res_1.already_present_count == 0

    # Segunda corrida con mismo id: idempotencia
    batch_res_2 = writer_client.save_audit_batch([audit_entry])
    assert batch_res_2.saved_count == 0
    assert batch_res_2.already_present_count == 1
    print("[OK] Persistencia de auditoría idempotente confirmada ($setOnInsert).")

    # Verificar que aparece en data-reader /audit/details
    audit_details_resp = reader_client.get_audit_details(
        AuditDetailsParams(anomaly_type=AnomalyType.INVALID_YEAR)
    )
    audit_items = (
        audit_details_resp.get("items", [])
        if isinstance(audit_details_resp, dict)
        else audit_details_resp
    )
    found = any(item.get("entity_id") == probe_id for item in audit_items)
    assert found, f"El registro de auditoría {probe_id} no apareció en /audit/details"
    print("[OK] DataReaderClient leyó el registro de auditoría insertado por DataWriterClient.")

    # 6. Limpieza del registro probe de auditoría
    writer_client.delete_entities({"entity_type": "movie", "ids": [probe_id]})

    print("=" * 70)
    print("RESULTADO: Todas las pruebas de roundtrip e integración PASARON exitosamente.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
