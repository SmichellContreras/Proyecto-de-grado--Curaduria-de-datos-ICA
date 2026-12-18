import base64
import json
from types import SimpleNamespace

import httpx
import pytest

from ica.asistente.almacen_aportes import AlmacenAportes, AporteDuplicado, ErrorAlmacen
from ica.asistente.documentos_usuario import (
    PROMPT_DOCUMENTO,
    DocumentoNoValido,
    crear_aporte,
    documento_de_aporte,
    etiqueta_aporte,
    indice_aportes,
    indice_documento,
    leer_documento,
    nombre_legible,
    responder_documento,
)
from ica.asistente.rag import (
    citas_no_respaldadas,
    etiqueta_documento,
    indice_desde_corpus,
    responder,
)


def pdf_con_texto(paginas: list[str]) -> bytes:
    """PDF mínimo con una línea de texto por página (Helvetica), sin dependencias."""
    objetos = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        None,
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    hijos = []
    for texto in paginas:
        lineas = [texto[i : i + 80] for i in range(0, len(texto), 80)] or [""]
        flujo = (
            "BT /F1 10 Tf 40 760 Td 12 TL "
            + " ".join(f"({linea.replace('(', '').replace(')', '')}) '" for linea in lineas)
            + " ET"
        )
        objetos.append(f"<< /Length {len(flujo)} >>\nstream\n{flujo}\nendstream")
        contenido = len(objetos)
        objetos.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {contenido} 0 R >>"
        )
        hijos.append(len(objetos))
    objetos[1] = (
        f"<< /Type /Pages /Kids [{' '.join(f'{h} 0 R' for h in hijos)}] /Count {len(hijos)} >>"
    )
    salida, posiciones = b"%PDF-1.4\n", []
    for i, obj in enumerate(objetos, start=1):
        posiciones.append(len(salida))
        salida += f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(salida)
    salida += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    salida += "".join(f"{p:010d} 00000 n \n" for p in posiciones).encode()
    salida += (
        f"trailer << /Size {len(objetos) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    )
    return salida


PAGINAS = [
    "ACUERDO 012 DE 2024 Por el cual se expide el estatuto tributario del municipio de Prueba. "
    "Contacto: secretaria@prueba.gov.co telefono 3101234567",
    "CAPITULO III IMPUESTO DE INDUSTRIA Y COMERCIO. Articulo 40. Tarifas. Restaurantes, cafes, "
    "bares y otros 302 10 por mil. Comercio de alimentos 201 4 por mil.",
    "CAPITULO IV AVISOS Y TABLEROS. Articulo 60. La tarifa del impuesto de avisos y tableros es "
    "el quince por ciento 15 del impuesto de industria y comercio.",
]


class ClienteFalso:
    def __init__(self, contenido="10 por mil [acuerdo 012 2024, p. 2]"):
        self.mensajes = None
        self.contenido = contenido
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._crear))

    def _crear(self, **kwargs):
        self.mensajes = kwargs["messages"]
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.contenido))]
        )


def test_lee_pdf_en_memoria_y_anonimiza():
    doc = leer_documento(pdf_con_texto(PAGINAS), "acuerdo_012_2024 (1).pdf")
    assert doc.nombre == "acuerdo 012 2024"
    assert doc.paginas_total == 3 and doc.paginas_con_texto == 3
    texto = " ".join(p.texto for p in doc.paginas)
    assert "secretaria@prueba.gov.co" not in texto and "3101234567" not in texto
    assert "[correo]" in texto and "[teléfono]" in texto
    assert not doc.parcialmente_escaneado


def test_rechaza_archivos_que_no_se_pueden_consultar():
    with pytest.raises(DocumentoNoValido, match="no es un PDF"):
        leer_documento(b"hola", "nota.pdf")
    with pytest.raises(DocumentoNoValido, match="escaneado"):
        leer_documento(pdf_con_texto(["", ""]), "escaneado.pdf")
    with pytest.raises(DocumentoNoValido, match="máximo"):
        leer_documento(b"%PDF" + b"0" * (51 * 1024 * 1024), "grande.pdf")


def test_documento_parcialmente_escaneado():
    doc = leer_documento(pdf_con_texto([PAGINAS[1], "", "", ""]), "mixto.pdf")
    assert doc.paginas_con_texto == 1 and doc.parcialmente_escaneado


def test_busca_y_responde_solo_con_el_documento():
    doc = leer_documento(pdf_con_texto(PAGINAS), "acuerdo 012 2024.pdf")
    indice = indice_documento(doc)
    cliente = ClienteFalso()
    texto, recuperados = responder_documento(
        "¿Cuál es la tarifa para restaurantes y bares?", indice, cliente=cliente
    )
    # La página de la tarifa está entre los fragmentos enviados al modelo.
    assert 2 in {r.pagina for r in recuperados}
    assert cliente.mensajes[0]["content"] == PROMPT_DOCUMENTO
    enviado = cliente.mensajes[-1]["content"]
    assert "[acuerdo 012 2024, p. 2]" in enviado
    assert "3101234567" not in enviado
    assert texto.startswith("10 por mil")


def test_citas_con_guiones_tipograficos_se_reconocen():
    doc = leer_documento(pdf_con_texto(PAGINAS), "73352_ACUERDO-028_2019.pdf")
    _, recuperados = responder_documento("tarifa restaurantes", indice_documento(doc),
                                         cliente=ClienteFalso())  # fmt: skip
    pagina = recuperados[0].pagina
    texto = (
        f"Dato [73352 ACUERDO\u2011028 2019, p. {pagina}] y otro [73352 ACUERDO-028 2019, p. 99]"
    )
    assert citas_no_respaldadas(texto, recuperados) == ["[73352 ACUERDO-028 2019, p. 99]"]


def test_nombres_y_etiquetas_no_rompen_las_citas():
    assert nombre_legible("Acuerdo [final].PDF") == "Acuerdo (final)"
    assert etiqueta_aporte("Acuerdo", "012", 2024) == "Acuerdo 012 de 2024 (aporte)"
    assert etiqueta_aporte("Decreto", "", None) == "Decreto sin número (aporte)"


def test_aporte_guarda_texto_anonimizado_y_no_el_pdf():
    doc = leer_documento(pdf_con_texto(PAGINAS), "acuerdo.pdf")
    aporte = crear_aporte(doc, 68001, "Bucaramanga", "Santander", "Acuerdo", "012", 2024,
                          "https://www.bucaramanga.gov.co/acuerdo.pdf", "Llamar al 3101234567")  # fmt: skip
    assert aporte["estado"] == "sin verificar" and aporte["id"] == doc.sha256[:16]
    assert aporte["etiqueta"] == "Acuerdo 012 de 2024 (aporte)"
    serializado = json.dumps(aporte, ensure_ascii=False)
    assert "3101234567" not in serializado and "%PDF" not in serializado
    with pytest.raises(ValueError, match="http"):
        crear_aporte(doc, 68001, "B", "S", "Acuerdo", "1", 2024, "ftp://x")
    with pytest.raises(ValueError, match="año"):
        crear_aporte(doc, 68001, "B", "S", "Acuerdo", "1", 3000)
    assert documento_de_aporte(aporte).paginas_con_texto == 3


def test_asistente_suma_aportes_del_municipio_con_su_marca():
    curado = indice_desde_corpus(
        __import__("pandas").DataFrame(
            [{"codigo_dane": 68001, "documento": "decreto_0040_2022_regimen_tributario",
              "pagina": 25, "seccion": "", "texto": "Restaurantes, cafés, bares y otros 302 10"}]
        ).assign(etiqueta=lambda d: d["documento"].map(etiqueta_documento))
    )  # fmt: skip
    doc = leer_documento(pdf_con_texto(PAGINAS), "acuerdo.pdf")
    aportes = [
        crear_aporte(doc, 68001, "Bucaramanga", "Santander", "Acuerdo", "012", 2024),
        crear_aporte(doc, 5001, "Medellín", "Antioquia", "Acuerdo", "099", 2023) | {"id": "f" * 16},
    ]
    adicional = indice_aportes(aportes)
    cliente = ClienteFalso()
    _, recuperados = responder(
        "tarifa restaurantes", curado, 68001, "Bucaramanga", cliente=cliente, adicional=adicional
    )
    etiquetas = {r.etiqueta for r in recuperados}
    assert etiquetas == {"Decreto 0040 de 2022", "Acuerdo 012 de 2024 (aporte)"}
    # Los aportes de otro municipio no se mezclan.
    assert "Acuerdo 099 de 2023 (aporte)" not in cliente.mensajes[-1]["content"]


def transporte_github(estado: dict):
    """Simula la API de GitHub para la rama de aportes."""

    def manejar(request: httpx.Request) -> httpx.Response:
        ruta, metodo = request.url.path, request.method
        if ruta.endswith("/git/ref/heads/aportes"):
            return httpx.Response(200 if estado["rama"] else 404, json={"object": {"sha": "b"}})
        if ruta.endswith("/git/ref/heads/main"):
            return httpx.Response(200, json={"object": {"sha": "abc"}})
        if ruta.endswith("/git/refs") and metodo == "POST":
            estado["rama"] = True
            return httpx.Response(201, json={})
        if "/git/trees/aportes" in ruta:
            if not estado["rama"]:
                return httpx.Response(404)
            arbol = [{"path": p, "type": "blob"} for p in estado["archivos"]]
            return httpx.Response(200, json={"tree": arbol})
        if "/contents/" in ruta:
            archivo = ruta.split("/contents/")[1]
            if metodo == "PUT":
                assert request.headers["Authorization"] == "Bearer token-prueba"
                cuerpo = json.loads(request.content)
                assert cuerpo["branch"] == "aportes"
                estado["archivos"][archivo] = base64.b64decode(cuerpo["content"])
                return httpx.Response(201, json={})
            if archivo in estado["archivos"]:
                return httpx.Response(200, content=estado["archivos"][archivo])
            return httpx.Response(404)
        return httpx.Response(500)

    return httpx.MockTransport(manejar)


def test_almacen_crea_la_rama_guarda_lista_y_detecta_duplicados():
    estado = {"rama": False, "archivos": {}}
    cliente = httpx.Client(transport=transporte_github(estado))
    almacen = AlmacenAportes("token-prueba", cliente=cliente)
    assert almacen.listar() == []
    doc = leer_documento(pdf_con_texto(PAGINAS), "acuerdo.pdf")
    aporte = crear_aporte(doc, 68001, "Bucaramanga", "Santander", "Acuerdo", "012", 2024)
    ruta = almacen.guardar(aporte)
    assert estado["rama"] and ruta == f"aportes/{aporte['id']}.json"
    assert [a["id"] for a in almacen.listar()] == [aporte["id"]]
    with pytest.raises(AporteDuplicado):
        almacen.guardar(aporte)


def test_sin_token_se_puede_leer_pero_no_guardar():
    estado = {"rama": True, "archivos": {}}
    almacen = AlmacenAportes(None, cliente=httpx.Client(transport=transporte_github(estado)))
    assert not almacen.puede_guardar and almacen.listar() == []
    with pytest.raises(ErrorAlmacen):
        almacen.guardar({"id": "a" * 16})
