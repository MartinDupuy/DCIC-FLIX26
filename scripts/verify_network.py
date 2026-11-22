#!/usr/bin/env python3
"""
scripts/verify_network.py

Suite de verificación automatizada de aislamiento de redes en DCIC-Flix26.
Valida:
1. Capa estática: redes declaradas en docker compose config vs matriz requerida,
   y ausencia de puertos expuestos en host salvo frontend (8080:80).
2. Capa dinámica: sondas clasificadas (DNS y TCP directo por IP) con controles
   positivos y negativos obligatorios desde los contenedores en ejecución.
"""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

# Matriz estricta de redes declaradas por servicio (excluye contenedores de inicialización efímeros)
EXPECTED_NETWORKS = {
    "frontend": {"edge"},
    "api-gateway": {"edge", "backend"},
    "catalog-service": {"backend", "messaging"},
    "recommender-service": {"backend", "messaging"},
    "user-service": {"backend", "messaging"},
    "llm-service": {"backend", "messaging", "egress"},
    "cleaning-agent": {"messaging"},
    "data-reader": {"messaging", "data"},
    "data-writer": {"messaging", "data"},
    "rabbitmq": {"messaging"},
    "mongo": {"data"},
}

# Código de python para sondear DNS dentro de contenedores Python
PYTHON_DNS_PROBE = """
import socket, sys
try:
    socket.gethostbyname(sys.argv[1])
    print("RESOLVED")
    sys.exit(0)
except socket.gaierror:
    print("DNS_FAILED")
    sys.exit(2)
except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)
"""

# Código de python para sondear TCP dentro de contenedores Python
PYTHON_TCP_PROBE = """
import socket, sys
host = sys.argv[1]
port = int(sys.argv[2])
timeout = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.settimeout(timeout)
try:
    s.connect((host, port))
    s.close()
    print("CONNECTED")
    sys.exit(0)
except socket.timeout:
    print("TIMEOUT")
    sys.exit(2)
except ConnectionRefusedError:
    print("REFUSED")
    sys.exit(3)
except OSError as e:
    # No route to host / network unreachable
    print("NO_ROUTE")
    sys.exit(2)
except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)
"""


class TestSuite:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def assert_true(self, condition: bool, description: str, detail: str = "") -> None:
        if condition:
            print(f"  [PASS] {description}")
            self.passed += 1
        else:
            msg = f"  [FAIL] {description}"
            if detail:
                msg += f" -> Detalle: {detail}"
            print(msg)
            self.failed += 1


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def get_compose_config() -> dict[str, Any]:
    proc = run_cmd(["docker", "compose", "config", "--format", "json"])
    if proc.returncode != 0:
        print(f"Error al ejecutar 'docker compose config': {proc.stderr}", file=sys.stderr)
        sys.exit(1)
    return json.loads(proc.stdout)


def get_container_ips(service: str) -> dict[str, str]:
    """Retorna un dict {nombre_red: ip} para el contenedor del servicio."""
    proc = run_cmd(["docker", "compose", "ps", "-q", service])
    if proc.returncode != 0 or not proc.stdout.strip():
        return {}
    cid = proc.stdout.strip().splitlines()[0]
    proc_inspect = run_cmd(
        ["docker", "inspect", cid, "--format", "{{json .NetworkSettings.Networks}}"]
    )
    if proc_inspect.returncode != 0:
        return {}
    try:
        networks = json.loads(proc_inspect.stdout.strip())
        return {
            net_name: conf.get("IPAddress", "")
            for net_name, conf in networks.items()
            if conf.get("IPAddress")
        }
    except (json.JSONDecodeError, OSError):
        return {}


def probe_dns(service: str, target_host: str) -> str:
    """Clasifica resolución DNS: RESOLVED, DNS_FAILED, o PROBE_ERROR."""
    if service == "frontend":
        # Nginx alpine: usamos getent hosts
        proc = run_cmd(
            ["docker", "compose", "exec", "-T", service, "sh", "-c", f"getent hosts {target_host}"]
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return "RESOLVED"
        elif proc.returncode == 2 or not proc.stdout.strip():
            return "DNS_FAILED"
        return f"PROBE_ERROR ({proc.stderr.strip()})"
    else:
        proc = run_cmd(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                service,
                "python",
                "-c",
                PYTHON_DNS_PROBE,
                target_host,
            ]
        )
        output = proc.stdout.strip()
        if "RESOLVED" in output:
            return "RESOLVED"
        if "DNS_FAILED" in output:
            return "DNS_FAILED"
        return f"PROBE_ERROR ({output or proc.stderr.strip()})"


def probe_tcp(service: str, target: str, port: int, timeout: float = 1.5) -> str:
    """Clasifica conexión TCP: CONNECTED, TIMEOUT, NO_ROUTE, REFUSED, o PROBE_ERROR."""
    if service == "frontend":
        # Nginx alpine: usamos nc con timeout
        t = round(timeout) or 1
        proc = run_cmd(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                service,
                "sh",
                "-c",
                f"nc -w {t} -z {target} {port} 2>&1",
            ]
        )
        if proc.returncode == 0:
            return "CONNECTED"
        # Busybox nc devuelve != 0 en timeout o conexión rechazada
        err = (proc.stdout + proc.stderr).lower()
        if "refused" in err:
            return "REFUSED"
        return "TIMEOUT"
    else:
        proc = run_cmd(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                service,
                "python",
                "-c",
                PYTHON_TCP_PROBE,
                target,
                str(port),
                str(timeout),
            ]
        )
        output = proc.stdout.strip()
        for token in ["CONNECTED", "TIMEOUT", "NO_ROUTE", "REFUSED"]:
            if token in output:
                return token
        return f"PROBE_ERROR ({output or proc.stderr.strip()})"


def main() -> int:
    suite = TestSuite()
    print("=" * 70)
    print("DCIC-Flix26: Verificación de Aislamiento de Redes (C10)")
    print("=" * 70)

    # -------------------------------------------------------------
    # 1. Capa Estática: docker compose config
    # -------------------------------------------------------------
    print("\n[1/4] Verificación Estática Declarativa (docker-compose.yml)")
    config = get_compose_config()
    services_cfg = config.get("services", {})

    for svc, expected_nets in EXPECTED_NETWORKS.items():
        svc_conf = services_cfg.get(svc)
        if not svc_conf:
            suite.assert_true(
                False, f"Servicio '{svc}' declarado en docker-compose", "No encontrado"
            )
            continue
        declared_nets = set((svc_conf.get("networks") or {}).keys())
        suite.assert_true(
            declared_nets == expected_nets,
            f"Redes de '{svc}': esperado {sorted(expected_nets)}, obtenido {sorted(declared_nets)}",
            f"Diferencia: {declared_nets ^ expected_nets}",
        )

    # Verificación de puertos publicados
    for svc_name, svc_conf in services_cfg.items():
        ports = svc_conf.get("ports", [])
        if svc_name == "frontend":
            has_8080 = any(
                p.get("published") in [8080, "8080"] and p.get("target") in [80, "80"]
                for p in ports
            )
            suite.assert_true(has_8080, "Frontend publica puerto 8080:80", f"Puertos: {ports}")
        else:
            suite.assert_true(
                len(ports) == 0,
                f"Servicio interno '{svc_name}' NO publica puertos al host",
                f"Puertos expuestos detectados: {ports}",
            )

    # Verificación de secrets-init sin red (network_mode: none / sin redes asignadas)
    secrets_init_cfg = services_cfg.get("secrets-init", {})
    init_nets = set((secrets_init_cfg.get("networks") or {}).keys())
    net_mode = secrets_init_cfg.get("network_mode")
    suite.assert_true(
        len(init_nets) == 0 and net_mode == "none",
        "Servicio 'secrets-init' opera sin red (network_mode: none)",
        f"Redes detectadas: {init_nets}, network_mode: {net_mode}",
    )

    # -------------------------------------------------------------
    # 2. Descubrimiento de IPs internas de contenedores
    # -------------------------------------------------------------
    print("\n[2/4] Obtención de IPs de contenedores para pruebas TCP directas")
    mongo_ips = get_container_ips("mongo")
    rabbit_ips = get_container_ips("rabbitmq")

    mongo_data_ip = (
        mongo_ips.get("flix_data") or next(iter(mongo_ips.values())) if mongo_ips else ""
    )
    rabbit_msg_ip = (
        rabbit_ips.get("flix_messaging") or next(iter(rabbit_ips.values())) if rabbit_ips else ""
    )

    print(f"  IP Mongo en flix_data: {mongo_data_ip or 'No disponible'}")
    print(f"  IP RabbitMQ en flix_messaging: {rabbit_msg_ip or 'No disponible'}")

    suite.assert_true(bool(mongo_data_ip), "IP de Mongo detectada para sondas TCP")
    suite.assert_true(bool(rabbit_msg_ip), "IP de RabbitMQ detectada para sondas TCP")

    # -------------------------------------------------------------
    # 3. Sondas dinámicas: Frontend (red edge)
    # -------------------------------------------------------------
    print("\n[3/4] Sondas Dinámicas: Aislamiento del Frontend (red edge)")
    # Control positivo: Frontend -> Gateway
    status = probe_tcp("frontend", "api-gateway", 8000, timeout=2.0)
    suite.assert_true(
        status == "CONNECTED", "Control positivo: Frontend alcanza api-gateway:8000", status
    )

    # Controles negativos DNS
    status = probe_dns("frontend", "mongo")
    suite.assert_true(status == "DNS_FAILED", "Frontend NO resuelve DNS 'mongo'", status)

    status = probe_dns("frontend", "rabbitmq")
    suite.assert_true(status == "DNS_FAILED", "Frontend NO resuelve DNS 'rabbitmq'", status)

    # Controles negativos TCP por IP
    if mongo_data_ip:
        status = probe_tcp("frontend", mongo_data_ip, 27017, timeout=1.5)
        suite.assert_true(
            status in ["TIMEOUT", "NO_ROUTE"],
            f"Frontend NO conecta a Mongo por IP ({mongo_data_ip}:27017)",
            status,
        )

    if rabbit_msg_ip:
        status = probe_tcp("frontend", rabbit_msg_ip, 5672, timeout=1.5)
        suite.assert_true(
            status in ["TIMEOUT", "NO_ROUTE"],
            f"Frontend NO conecta a RabbitMQ por IP ({rabbit_msg_ip}:5672)",
            status,
        )

    # -------------------------------------------------------------
    # 4. Sondas dinámicas: Backend, Egress y Persistencia
    # -------------------------------------------------------------
    print("\n[4/4] Sondas Dinámicas: Servicios de Dominio, Egress y Datos")

    # A. LLM-Service (Egress vs servicios internos)
    print("  -> Verificando salida a internet (egress vs servicios internos):")
    status_llm_inet = probe_tcp("llm-service", "1.1.1.1", 53, timeout=2.5)
    suite.assert_true(
        status_llm_inet == "CONNECTED",
        "Control positivo egress: LLM-Service conecta a internet (1.1.1.1:53)",
        status_llm_inet,
    )

    status_cat_inet = probe_tcp("catalog-service", "1.1.1.1", 53, timeout=1.5)
    suite.assert_true(
        status_cat_inet in ["TIMEOUT", "NO_ROUTE"],
        "Control negativo egress: Catalog-Service NO sale a internet",
        status_cat_inet,
    )

    status_rec_inet = probe_tcp("recommender-service", "1.1.1.1", 53, timeout=1.5)
    suite.assert_true(
        status_rec_inet in ["TIMEOUT", "NO_ROUTE"],
        "Control negativo egress: Recommender-Service NO sale a internet",
        status_rec_inet,
    )

    status_usr_inet = probe_tcp("user-service", "1.1.1.1", 53, timeout=1.5)
    suite.assert_true(
        status_usr_inet in ["TIMEOUT", "NO_ROUTE"],
        "Control negativo egress: User-Service NO sale a internet",
        status_usr_inet,
    )

    status_ca_inet = probe_tcp("cleaning-agent", "1.1.1.1", 53, timeout=1.5)
    suite.assert_true(
        status_ca_inet in ["TIMEOUT", "NO_ROUTE"],
        "Control negativo egress: Cleaning-Agent NO sale a internet",
        status_ca_inet,
    )

    # B. Aislamiento de Mongo hacia servicios de dominio
    print("  -> Verificando aislamiento de Mongo desde servicios de dominio:")
    for svc in [
        "catalog-service",
        "recommender-service",
        "user-service",
        "cleaning-agent",
        "api-gateway",
    ]:
        dns_res = probe_dns(svc, "mongo")
        suite.assert_true(dns_res == "DNS_FAILED", f"'{svc}' NO resuelve DNS 'mongo'", dns_res)
        if mongo_data_ip:
            tcp_res = probe_tcp(svc, mongo_data_ip, 27017, timeout=1.5)
            suite.assert_true(
                tcp_res in ["TIMEOUT", "NO_ROUTE"],
                f"'{svc}' NO conecta a Mongo por IP ({mongo_data_ip}:27017)",
                tcp_res,
            )

    # C. Data-Reader y Data-Writer (únicos autorizados a Mongo y RabbitMQ)
    print("  -> Verificando conectividad autorizada de Data-Reader y Data-Writer:")
    for svc in ["data-reader", "data-writer"]:
        status_mongo = probe_tcp(svc, "mongo", 27017, timeout=2.0)
        suite.assert_true(
            status_mongo == "CONNECTED",
            f"Control positivo: '{svc}' conecta a mongo:27017",
            status_mongo,
        )

        status_rabbit = probe_tcp(svc, "rabbitmq", 5672, timeout=2.0)
        suite.assert_true(
            status_rabbit == "CONNECTED",
            f"Control positivo: '{svc}' conecta a rabbitmq:5672",
            status_rabbit,
        )

        # No deben llegar al frontend
        dns_front = probe_dns(svc, "frontend")
        suite.assert_true(
            dns_front == "DNS_FAILED", f"'{svc}' NO resuelve DNS 'frontend'", dns_front
        )

    # D. API Gateway: NO debe estar en RabbitMQ
    print("  -> Verificando aislamiento de RabbitMQ desde API Gateway:")
    dns_rabbit = probe_dns("api-gateway", "rabbitmq")
    suite.assert_true(
        dns_rabbit == "DNS_FAILED", "API Gateway NO resuelve DNS 'rabbitmq'", dns_rabbit
    )
    if rabbit_msg_ip:
        tcp_rabbit = probe_tcp("api-gateway", rabbit_msg_ip, 5672, timeout=1.5)
        suite.assert_true(
            tcp_rabbit in ["TIMEOUT", "NO_ROUTE"],
            f"API Gateway NO conecta a RabbitMQ por IP ({rabbit_msg_ip}:5672)",
            tcp_rabbit,
        )

    # E. Cleaning-Agent: SOLO en messaging (no backend, no data, no edge)
    print("  -> Verificando aislamiento de Cleaning-Agent (solo messaging):")
    status_ca_rabbit = probe_tcp("cleaning-agent", "rabbitmq", 5672, timeout=2.0)
    suite.assert_true(
        status_ca_rabbit == "CONNECTED",
        "Control positivo: Cleaning-Agent conecta a rabbitmq:5672",
        status_ca_rabbit,
    )

    dns_ca_front = probe_dns("cleaning-agent", "frontend")
    suite.assert_true(
        dns_ca_front == "DNS_FAILED",
        "Cleaning-Agent NO resuelve 'frontend' (no está en edge)",
        dns_ca_front,
    )

    dns_ca_mongo = probe_dns("cleaning-agent", "mongo")
    suite.assert_true(
        dns_ca_mongo == "DNS_FAILED",
        "Cleaning-Agent NO resuelve 'mongo' (no está en data)",
        dns_ca_mongo,
    )

    # -------------------------------------------------------------
    # Resumen
    # -------------------------------------------------------------
    print("\n" + "=" * 70)
    print(f"RESULTADO: {suite.passed} pruebas exitosas, {suite.failed} fallidas.")
    print("=" * 70)

    return 0 if suite.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
