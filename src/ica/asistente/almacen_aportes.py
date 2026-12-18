"""Almacenamiento de los documentos aportados en el repositorio público de GitHub.

Cada aporte es un JSON (texto anonimizado y metadatos) en la carpeta ``aportes/`` de la rama
``aportes``. Se usa una rama aparte porque la plataforma se publica desde ``main``: guardar un
aporte no vuelve a desplegar la aplicación, y el historial de la rama deja registro de cada aporte.

La lectura no necesita credenciales (el repositorio es público). La escritura usa un token de
GitHub con permiso solo sobre el contenido de este repositorio, guardado en los secretos de
Streamlit (``GITHUB_TOKEN_APORTES``); sin él, la plataforma permite consultar pero no guardar.
"""

from __future__ import annotations

import base64
import json
import re

import httpx

API = "https://api.github.com"
REPO_POR_DEFECTO = "Estebannh18/PROYECTO-DE-GRADO---CIENCIA-DE-DATOS-ABIERTOS-ICA"
RAMA = "aportes"
CARPETA = "aportes"
RAMA_BASE = "main"
_ID = re.compile(r"^[0-9a-f]{16}$")


class AporteDuplicado(Exception):
    """El mismo PDF ya fue aportado."""


class ErrorAlmacen(Exception):
    """GitHub rechazó la operación o no respondió."""


class AlmacenAportes:
    def __init__(
        self,
        token: str | None = None,
        repo: str = REPO_POR_DEFECTO,
        rama: str = RAMA,
        cliente: httpx.Client | None = None,
    ):
        self.token = token
        self.repo = repo
        self.rama = rama
        cabeceras = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ica-datos-abiertos",
        }
        if token:
            cabeceras["Authorization"] = f"Bearer {token}"
        self.cliente = cliente or httpx.Client(timeout=20.0)
        self.cabeceras = cabeceras

    @property
    def puede_guardar(self) -> bool:
        return bool(self.token)

    def _pedir(self, metodo: str, ruta: str, **kwargs) -> httpx.Response:
        cabeceras = {**self.cabeceras, **kwargs.pop("headers", {})}
        try:
            return self.cliente.request(metodo, f"{API}{ruta}", headers=cabeceras, **kwargs)
        except httpx.HTTPError as error:
            raise ErrorAlmacen("No fue posible comunicarse con GitHub.") from error

    def _rama_existe(self) -> bool:
        r = self._pedir("GET", f"/repos/{self.repo}/git/ref/heads/{self.rama}")
        if r.status_code == 200:
            return True
        if r.status_code == 404:
            return False
        raise ErrorAlmacen(f"GitHub respondió {r.status_code} al consultar la rama.")

    def _crear_rama(self) -> None:
        base = self._pedir("GET", f"/repos/{self.repo}/git/ref/heads/{RAMA_BASE}")
        if base.status_code != 200:
            raise ErrorAlmacen("No se encontró la rama principal del repositorio.")
        r = self._pedir(
            "POST",
            f"/repos/{self.repo}/git/refs",
            json={"ref": f"refs/heads/{self.rama}", "sha": base.json()["object"]["sha"]},
        )
        if r.status_code not in (201, 422):  # 422: otra sesión la creó al mismo tiempo
            raise ErrorAlmacen(f"GitHub respondió {r.status_code} al crear la rama de aportes.")

    def listar(self) -> list[dict]:
        """Todos los aportes guardados. Si la rama aún no existe, no hay aportes."""
        r = self._pedir(
            "GET", f"/repos/{self.repo}/git/trees/{self.rama}", params={"recursive": "1"}
        )
        if r.status_code in (404, 409):
            return []
        if r.status_code != 200:
            raise ErrorAlmacen(f"GitHub respondió {r.status_code} al listar los aportes.")
        rutas = [
            n["path"]
            for n in r.json().get("tree", [])
            if n["type"] == "blob"
            and n["path"].startswith(f"{CARPETA}/")
            and n["path"].endswith(".json")
        ]
        aportes = []
        for ruta in rutas:
            contenido = self._leer(ruta)
            if contenido is not None:
                aportes.append(contenido)
        return aportes

    def _leer(self, ruta: str) -> dict | None:
        r = self._pedir(
            "GET",
            f"/repos/{self.repo}/contents/{ruta}",
            params={"ref": self.rama},
            headers={"Accept": "application/vnd.github.raw+json"},
        )
        if r.status_code != 200:
            return None
        try:
            return json.loads(r.content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def guardar(self, aporte: dict) -> str:
        """Publica el aporte en la rama de aportes y devuelve la ruta del archivo."""
        if not self.token:
            raise ErrorAlmacen("El guardado de documentos no está habilitado.")
        if not _ID.match(str(aporte.get("id", ""))):
            raise ValueError("Identificador de aporte no válido.")
        if not self._rama_existe():
            self._crear_rama()
        ruta = f"{CARPETA}/{aporte['id']}.json"
        existente = self._pedir(
            "GET", f"/repos/{self.repo}/contents/{ruta}", params={"ref": self.rama}
        )
        if existente.status_code == 200:
            raise AporteDuplicado("Este documento ya fue aportado a la plataforma.")
        contenido = json.dumps(aporte, ensure_ascii=False, indent=1).encode("utf-8")
        r = self._pedir(
            "PUT",
            f"/repos/{self.repo}/contents/{ruta}",
            json={
                "message": f"aporte: {aporte['etiqueta']} · {aporte['municipio']}",
                "content": base64.b64encode(contenido).decode("ascii"),
                "branch": self.rama,
            },
        )
        if r.status_code == 422:
            raise AporteDuplicado("Este documento ya fue aportado a la plataforma.")
        if r.status_code not in (200, 201):
            raise ErrorAlmacen(f"GitHub respondió {r.status_code} al guardar el aporte.")
        return ruta
