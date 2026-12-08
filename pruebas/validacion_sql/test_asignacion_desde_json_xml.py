"""
ASIGNACION_VARIAS_FILAS: «SELECT @c = CodigoEntidad, … FROM OPENJSON(@cJsonDatosIncidentes) WITH (…)» lee el JSON que
recibe el propio procedimiento, no una tabla (usuaria, 7 dic., dbo.PA_IncidentesBCRP_Ins_Incidente). Tampoco OPENXML.
@xml.nodes() se sigue marcando (por decidir). Se sigue marcando si hay otra tabla en el FROM, el OPENJSON lee una columna o el FROM es una tabla.
"""
import unittest

from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura

DISPONIBLE = LECTOR_SCRIPTDOM.estado().get("disponible")
REGLA = "ASIGNACION_VARIAS_FILAS"
_DECLARA = ("DECLARE @cJson NVARCHAR(4000) = N'[{\"a\":\"1\"}]', @x XML = N'<r a=\"1\"/>', @h INT, @c VARCHAR(5), "
            "@n INT\n")

NO_SE_MARCA = {
    "OPENJSON con WITH (caso real)": "SELECT @c = CodigoEntidad, @n = TipoRol FROM OPENJSON(@cJson) "
                                     "WITH (CodigoEntidad VARCHAR(5) '$.CodigoEntidad', TipoRol INT '$.TipoRol');",
    "OPENJSON sin WITH": "SELECT @c = [value] FROM OPENJSON(@cJson)",
    "OPENJSON con ruta": "SELECT @c = a FROM OPENJSON(@cJson, '$.datos') WITH (a VARCHAR(5))",
    "OPENXML": "SELECT @c = a FROM OPENXML(@h, '/r', 1) WITH (a VARCHAR(5))",
}

SE_MARCA = {
    # Pendiente de decisión de la usuaria (7 dic.): .nodes() puede traer varios nodos (lotes).
    "@xml.nodes()": "SELECT @c = T.c.value('@a', 'VARCHAR(5)') FROM @x.nodes('/r/f') AS T(c)",
    "tabla": "SELECT @c = cCodigo FROM dbo.Entidad",
    "OPENJSON con JOIN a una tabla": "SELECT @c = E.cCodigo FROM OPENJSON(@cJson) WITH (a INT) J "
                                     "INNER JOIN dbo.Entidad E ON E.nId = J.a",
    "OPENJSON de una columna (CROSS APPLY)": "SELECT @c = J.a FROM dbo.Entidad E CROSS APPLY OPENJSON(E.cDatos) "
                                             "WITH (a VARCHAR(5)) J",
}


def _marca(sql):
    return REGLA in [h.regla for h in validar_estructura(_DECLARA + sql)]


@unittest.skipUnless(DISPONIBLE, "Esta PC no tiene ScriptDom (viene con SSMS).")
class AsignacionDesdeJsonXmlTest(unittest.TestCase):
    def test_json_o_xml_de_entrada_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertFalse(_marca(sql), sql)

    def test_tablas_se_siguen_marcando(self):
        for caso, sql in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertTrue(_marca(sql), sql)


if __name__ == "__main__":
    unittest.main()
