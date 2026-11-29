import codecs
import io
import json
import unittest
import urllib.error
import urllib.request

from app.bitbucket import cliente as modulo_cliente
from app.bitbucket.clasificador import clasificar, clasificar_contenido
from app.bitbucket.cliente import ClienteBitbucket, ErrorBitbucket, _SoloRedireccionesDeLaApi
from app.bitbucket.codificacion import decodificar
from app.bitbucket.credencial import Credencial
from app.bitbucket.enlace import EnlaceInvalido, leer_enlace
from app.bitbucket.servicio import leer_cambio

CREDENCIAL = Credencial("persona@cajaica.pe", "ATATT-token-de-prueba")
API = "https://api.bitbucket.org/2.0/repositories/cajaica/objetos-base-de-datos"


class TestEnlace(unittest.TestCase):
    def test_pull_request_commit_y_rama(self):
        pr = leer_enlace("https://bitbucket.org/cajaica/objetos-base-de-datos/pull-requests/265/overview")
        self.assertEqual((pr.tipo, pr.referencia), ("pr", "265"))
        commit = leer_enlace("bitbucket.org/cajaica/genn-ocr/commits/602464364D664F7377A8CB43F65D4D8248980305")
        self.assertEqual((commit.tipo, commit.referencia[:7]), ("commit", "6024643"))
        rama = leer_enlace("https://bitbucket.org/cajaica/objetos-base-de-datos/branch/feature/60PSO2026-cts")
        self.assertEqual((rama.tipo, rama.referencia), ("rama", "feature/60PSO2026-cts"))

    def test_rechaza_lo_que_no_es_de_la_caja(self):
        for texto in ("https://github.com/cajaica/x/pull/1", "https://bitbucket.org/otraempresa/repo/pull-requests/1",
                      "https://bitbucket.org/cajaica/repo/src/master/a.sql", "",
                      "https://bitbucket.org/cajaica/repo/branch/../../x"):
            with self.subTest(texto=texto), self.assertRaises(EnlaceInvalido):
                leer_enlace(texto)


class TestCodificacion(unittest.TestCase):
    """Caso de la usuaria (28 nov.): la vista web dañaba las ñ y tildes; el archivo original no."""

    TEXTO = "-- Descripción: año de la operación (Ñandú, 25°)\r\nSELECT 1"

    def test_reconoce_cada_codificacion(self):
        for datos in (self.TEXTO.encode("utf-8"), codecs.BOM_UTF8 + self.TEXTO.encode("utf-8"),
                      self.TEXTO.encode("utf-16"), self.TEXTO.encode("utf-16-le"), self.TEXTO.encode("cp1252")):
            with self.subTest(datos=datos[:6]):
                self.assertEqual(decodificar(datos)[0], self.TEXTO)

    def test_los_caracteres_danados_de_verdad_se_conservan(self):
        danado = "-- DescripciÃ³n del aÃ±o"
        self.assertEqual(decodificar(danado.encode("utf-8"))[0], danado)


class TestClasificador(unittest.TestCase):
    def test_tipos(self):
        casos = {
            "CREATE TABLE [CLICKTOPAY].[Cliente] (nId INT)": ("tabla", "CLICKTOPAY.Cliente", False),
            "CREATE NONCLUSTERED INDEX IX_A ON dbo.TB_A (nId)": ("indices", "dbo.TB_A", False),
            "CREATE PROCEDURE dbo.PA_GDD_Cliente_Sel_Resumen AS SELECT 1": ("reporte", "dbo.PA_GDD_Cliente_Sel_Resumen", False),
            "CREATE OR ALTER PROC dbo.PA_Cliente_Upd_Estado AS UPDATE T SET a=1": ("procedimiento", "dbo.PA_Cliente_Upd_Estado", False),
            "CREATE PROCEDURE Tablon.PA_BI_Ins_ColocacSaldoDia AS SELECT 1": ("procedimiento", "Tablon.PA_BI_Ins_ColocacSaldoDia", False),
            "CREATE PROCEDURE CLICKTOPAY.PA_Cliente_Sel_PorId AS SELECT 1": ("procedimiento", "CLICKTOPAY.PA_Cliente_Sel_PorId", True),
            "CREATE SCHEMA CLICKTOPAY": ("esquema", "CLICKTOPAY", False),
            "INSERT INTO dbo.T (a) VALUES (1)": ("datos", None, False),
            "EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'Cliente', @level0type=N'SCHEMA', "
            "@level0name=N'CLICKTOPAY', @level1type=N'TABLE', @level1name=N'Cliente'":
                ("diccionario_tabla", "CLICKTOPAY.Cliente", False),
        }
        for sql, esperado in casos.items():
            with self.subTest(sql=sql[:40]):
                r = clasificar_contenido(sql)
                self.assertEqual((r["tipo"], r["objeto"], r["dudoso"]), esperado)

    def test_diccionarios_por_posicion_y_sin_comillas(self):
        """Formatos reales del historial: argumentos sin nombre y nombres sin comillas."""
        posicion = ("EXEC sys.sp_addextendedproperty N'MS_Description', N'Consulta, el cliente', N'SCHEMA', "
                    "@level0name=N'CLICKTOPAY', N'PROCEDURE', @level1name=N'PA_Cliente_Sel_PorId'")
        sin_comillas = ("EXEC sys.sp_addextendedproperty @name = N'MS_Description', @value = N'Id', "
                        "@level0type = N'SCHEMA', @level0name = dbo, @level1type = N'TABLE', @level1name = TB_Estado, "
                        "@level2type = N'COLUMN', @level2name = nEstadoId;")
        self.assertEqual(clasificar_contenido(posicion)["objeto"], "CLICKTOPAY.PA_Cliente_Sel_PorId")
        self.assertEqual((clasificar_contenido(sin_comillas)["tipo"], clasificar_contenido(sin_comillas)["objeto"]),
                         ("diccionario_tabla", "dbo.TB_Estado"))

    def test_un_procedimiento_con_temporales_sigue_siendo_procedimiento(self):
        sql = "CREATE PROCEDURE dbo.PA_X_Upd_Y AS\nCREATE TABLE #T (a INT)\nINSERT INTO #T VALUES (1)"
        self.assertEqual(clasificar_contenido(sql)["tipo"], "procedimiento")

    def test_lo_comentado_no_cuenta(self):
        self.assertEqual(clasificar_contenido("-- CREATE TABLE dbo.X (a INT)\nSELECT 1")["tipo"], "otro")

    def test_parejas_de_diccionario_e_indices(self):
        archivos = clasificar([
            {"id": "a1", "ruta": "Tablas/Cliente.sql", "estado": "agregado", "contenido": "CREATE TABLE Cliente (a INT)"},
            {"id": "a2", "ruta": "Indices/IX.sql", "estado": "agregado",
             "contenido": "CREATE INDEX IX_A ON dbo.cliente (a)"},
            {"id": "a3", "ruta": "Dic/Cliente_DD.sql", "estado": "agregado",
             "contenido": "EXEC sp_addextendedproperty @name=N'MS_Description', @value=N'x', @level0type=N'SCHEMA', "
                          "@level0name=N'dbo', @level1type=N'TABLE', @level1name=N'Cliente'"},
            {"id": "a4", "ruta": "Tablas/Viejo.sql", "estado": "eliminado", "contenido": ""},
        ])
        self.assertEqual([a["pareja"] for a in archivos], [None, "a1", "a1", None])


class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class _BitbucketFalso:
    """Responde como la API según la dirección y anota cada pedido."""

    def __init__(self, respuestas):
        self.respuestas = respuestas
        self.pedidos = []

    def __call__(self, pedido, timeout=None):
        self.pedidos.append(pedido)
        respuesta = self.respuestas.get(pedido.full_url)
        if respuesta is None:
            raise urllib.error.HTTPError(pedido.full_url, 404, "no", {}, None)
        if isinstance(respuesta, int):
            raise urllib.error.HTTPError(pedido.full_url, respuesta, "error", {}, None)
        return _Respuesta(respuesta if isinstance(respuesta, bytes) else json.dumps(respuesta).encode())


class TestSoloLectura(unittest.TestCase):
    def test_solo_hace_get_y_solo_a_la_api(self):
        falso = _BitbucketFalso({f"{API}/pullrequests/1": {"ok": True}})
        cliente = ClienteBitbucket(CREDENCIAL, abridor=falso)
        cliente.json(f"{API}/pullrequests/1")
        self.assertEqual([p.get_method() for p in falso.pedidos], ["GET"])
        for url in ("https://bitbucket.org/cajaica/x", "http://api.bitbucket.org/2.0/x",
                    "https://api.bitbucket.org.otro.com/2.0/x", "https://api.bitbucket.org:8443/2.0/x"):
            with self.subTest(url=url), self.assertRaises(ErrorBitbucket):
                cliente.json(url)
        self.assertEqual(len(falso.pedidos), 1)

    def test_no_existen_funciones_para_escribir(self):
        publicas = {nombre for nombre in dir(ClienteBitbucket) if not nombre.startswith("_")}
        self.assertEqual(publicas, {"json", "paginas", "archivo"})

    def test_redireccion_solo_dentro_de_la_api_y_con_la_clave(self):
        manejador = _SoloRedireccionesDeLaApi()
        pedido = urllib.request.Request(f"{API}/pullrequests/1/diffstat", headers={"Authorization": "Basic x"})
        nuevo = manejador.redirect_request(pedido, None, 302, "Found", {}, f"{API}/diffstat/cajaica/x:a%0Db")
        self.assertEqual(nuevo.get_header("Authorization"), "Basic x")
        with self.assertRaises(ErrorBitbucket):
            manejador.redirect_request(pedido, None, 302, "Found", {}, "https://otro-sitio.com/robar")

    def test_el_token_no_aparece_al_mostrar_la_credencial(self):
        self.assertNotIn("ATATT", repr(CREDENCIAL))

    def test_401_da_un_mensaje_claro(self):
        cliente = ClienteBitbucket(CREDENCIAL, abridor=_BitbucketFalso({f"{API}/pullrequests/1": 401}))
        with self.assertRaises(ErrorBitbucket) as error:
            cliente.json(f"{API}/pullrequests/1")
        self.assertEqual(error.exception.estado, 401)
        self.assertIn("vencido", str(error.exception))


class TestLeerCambio(unittest.TestCase):
    def test_pull_request_trae_solo_los_sql_en_su_version(self):
        ansi = "CREATE PROCEDURE dbo.PA_Cliente_Upd_Año AS UPDATE T SET a = 1".encode("cp1252")
        falso = _BitbucketFalso({
            f"{API}/pullrequests/265": {"title": "Ajuste", "author": {"display_name": "Dev Uno"},
                                         "source": {"commit": {"hash": "abc123"},
                                                    "repository": {"full_name": "cajaica/objetos-base-de-datos"}}},
            f"{API}/pullrequests/265/diffstat?pagelen=500": {"values": [
                {"status": "modified", "old": {"path": "Proc/PA.sql"}, "new": {"path": "Proc/PA.sql"}},
                {"status": "added", "old": None, "new": {"path": "Docs/leeme.md"}},
                {"status": "removed", "old": {"path": "Tablas/Viejo.sql"}, "new": None},
            ], "next": f"{API}/pullrequests/265/diffstat?pagelen=500&page=2"},
            f"{API}/pullrequests/265/diffstat?pagelen=500&page=2": {"values": [
                {"status": "added", "old": None, "new": {"path": "Tablas/Nueva Tabla.sql"}}]},
            f"{API}/src/abc123/Proc/PA.sql": ansi,
            f"{API}/src/abc123/Tablas/Nueva%20Tabla.sql": codecs.BOM_UTF16_LE + "CREATE TABLE dbo.Nueva (a INT)".encode("utf-16-le"),
        })
        resultado = leer_cambio(leer_enlace(f"https://bitbucket.org/cajaica/objetos-base-de-datos/pull-requests/265"),
                                ClienteBitbucket(CREDENCIAL, abridor=falso))
        self.assertEqual(resultado["origen"]["titulo"], "Ajuste")
        self.assertEqual(resultado["origen"]["autor"], "Dev Uno")
        archivos = {a["ruta"]: a for a in resultado["archivos"]}
        self.assertEqual(set(archivos), {"Proc/PA.sql", "Tablas/Viejo.sql", "Tablas/Nueva Tabla.sql"})
        self.assertIn("PA_Cliente_Upd_Año", archivos["Proc/PA.sql"]["contenido"])
        self.assertEqual(archivos["Proc/PA.sql"]["tipo"], "procedimiento")
        self.assertEqual(archivos["Tablas/Nueva Tabla.sql"]["tipo"], "tabla")
        self.assertEqual(archivos["Tablas/Viejo.sql"]["contenido"], "")
        self.assertEqual({p.get_method() for p in falso.pedidos}, {"GET"})
        # El eliminado no se pide.
        self.assertFalse(any("Viejo" in p.full_url for p in falso.pedidos))

    def test_commit(self):
        falso = _BitbucketFalso({
            f"{API}/commit/6024643": {"hash": "6024643ffff", "message": "Agrega reporte\n\ndetalle",
                                      "author": {"raw": "Dev Dos <dev@cajaica.pe>"}},
            f"{API}/diffstat/6024643ffff?pagelen=500": {"values": [
                {"status": "added", "new": {"path": "R.sql"}}]},
            f"{API}/src/6024643ffff/R.sql": b"CREATE PROCEDURE dbo.PA_GDD_X_Sel_Y AS SELECT 1",
        })
        resultado = leer_cambio(leer_enlace("https://bitbucket.org/cajaica/objetos-base-de-datos/commits/6024643"),
                                ClienteBitbucket(CREDENCIAL, abridor=falso))
        self.assertEqual((resultado["origen"]["titulo"], resultado["origen"]["autor"]), ("Agrega reporte", "Dev Dos"))
        self.assertEqual(resultado["archivos"][0]["tipo"], "reporte")

    def test_limite_de_archivos(self):
        valores = [{"status": "added", "new": {"path": f"{n}.sql"}} for n in range(151)]
        falso = _BitbucketFalso({
            f"{API}/commit/6024643": {"hash": "6024643"},
            f"{API}/diffstat/6024643?pagelen=500": {"values": valores},
        })
        with self.assertRaises(ErrorBitbucket):
            leer_cambio(leer_enlace("https://bitbucket.org/cajaica/objetos-base-de-datos/commits/6024643"),
                        ClienteBitbucket(CREDENCIAL, abridor=falso))


if __name__ == "__main__":
    unittest.main()
