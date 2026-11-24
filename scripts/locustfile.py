"""Prueba de carga controlada (Evidencia 8).

Uso (desde tu computadora, NUNCA contra sistemas que no sean tuyos):
    pip install locust
    set LOCUST_USER=vendedor.leon      (Windows)   | export LOCUST_USER=... (Linux/Mac)
    set LOCUST_PASS=<contraseña>
    locust -f scripts/locustfile.py --host https://<tu-app>.azurewebsites.net

Abre http://localhost:8089, empieza con 10 usuarios y sube a 50/100 poco a poco
mientras observas CPU, tiempo de respuesta y errores en Azure Monitor.
"""
import os
import random
import re

from locust import HttpUser, between, task

SKUS = [f"TS-{i:04d}" for i in range(1, 53)]


class Vendedor(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        html = self.client.get("/login").text
        token = re.search(r'name="csrf" value="(\w+)"', html).group(1)
        self.client.post("/login", data={
            "username": os.getenv("LOCUST_USER", "vendedor.leon"),
            "password": os.getenv("LOCUST_PASS", ""),
            "csrf": token,
        })

    @task(6)
    def catalogo(self):
        self.client.get("/api/productos")

    @task(3)
    def inventario(self):
        self.client.get(f"/api/inventario/{random.choice(SKUS)}",
                        name="/api/inventario/[sku]")

    @task(2)
    def pagina_catalogo(self):
        self.client.get("/productos")

    @task(1)
    def pedido(self):
        # Puede devolver 400 si se agota la existencia: es un resultado válido de negocio
        with self.client.post("/api/pedidos", json={
            "cliente": "Cliente de carga", "sucursal_id": random.randint(1, 5),
            "partidas": [{"sku": random.choice(SKUS), "cantidad": 1}],
        }, catch_response=True) as r:
            if r.status_code in (201, 400):
                r.success()
