"""Generador de datos 100% sintéticos para el monolito legado.

Se ejecuta en memoria al arrancar. Ningún dato real de la institución ficticia
está presente: todo se deriva de una semilla determinística.
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

ESTADOS = ("EN_REVISION", "APROBADO", "RECHAZADO", "PENDIENTE_DOCS", "NOTIFICADO")
TIPOS = ("Matricula", "Beca", "Certificado", "Cambio de carrera", "Inscripcion")
ESPECIALIDADES = ("General", "Odontologia", "Psicologia", "Enfermeria")
NOMBRES = ("Ana", "Luis", "Maria", "Jorge", "Sofia", "Pedro", "Lucia", "Diego")


@dataclass(frozen=True)
class Tramite:
    id: int
    estudiante_id: int
    tipo: str
    estado: str
    creado_en: str
    actualizado_en: str
    observacion: str


@dataclass(frozen=True)
class Estudiante:
    id: int
    nombre: str
    legajo: str
    carrera: str


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def generar_estudiantes(cantidad: int = 300, seed: int = 2026) -> list[Estudiante]:
    rng = random.Random(seed)
    return [
        Estudiante(
            id=i,
            nombre=f"{rng.choice(NOMBRES)} Synthetic-{i:04d}",
            legajo=f"LEG-{seed}-{i:05d}",
            carrera=rng.choice(("Ingenieria", "Derecho", "Medicina", "Economia")),
        )
        for i in range(1, cantidad + 1)
    ]


def generar_tramites(cantidad: int = 5000, seed: int = 2026) -> list[Tramite]:
    rng = random.Random(seed + 1)
    ahora = datetime.now(timezone.utc)
    tramites: list[Tramite] = []
    for i in range(1, cantidad + 1):
        creado = ahora - timedelta(days=rng.randint(0, 400))
        actualizado = creado + timedelta(days=rng.randint(0, 20))
        tramites.append(
            Tramite(
                id=i,
                estudiante_id=rng.randint(1, 300),
                tipo=rng.choice(TIPOS),
                estado=rng.choice(ESTADOS),
                creado_en=_iso(creado),
                actualizado_en=_iso(min(actualizado, ahora)),
                observacion=f"Registro sintético #{i:05d} - sin datos reales",
            )
        )
    return tramites


def tramite_to_dict(tramite: Tramite) -> dict:
    return asdict(tramite)
