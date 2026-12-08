"""
Ortografía del diccionario y nombres del script (usuaria, 7 dic., 62PSO2026_DD_TB): «…identificador de la tabla
IncidentesBCRP» en una columna de dbo.IncidentesBCRPHist salía como palabra mal escrita. El diccionario se revisa
tabla por tabla y solo aceptaba los nombres de la tabla revisada; ahora acepta todos los nombres del script.

Lo que sigue marcándose: un nombre escrito distinto al del script (IncidentesBCRPP) y las palabras mal escritas de
verdad. Si el error está en el script (dbo.IncidetesBCRP), lo avisa Tablas: «Nombre de tabla mal escrito».
"""
import unittest

from app.analizadores.analizador_diccionario_tablas import verificar_diccionario_tablas
from app.analizadores.analizador_tablas import verificar_tabla
from app.analizadores.ortografia import disponible

_TABLAS = """CREATE TABLE dbo.IncidentesBCRP (
    nIncidentesBCRPId INT IDENTITY(1,1)
    ,cCodigoEntidad VARCHAR(4) COLLATE SQL_Latin1_General_CP1_CI_AS NOT NULL
    CONSTRAINT PK_IncidentesBCRP PRIMARY KEY CLUSTERED (nIncidentesBCRPId)
)

CREATE TABLE dbo.IncidentesBCRPHist (
    nIncidentesBCRPHistId INT IDENTITY(1,1)
    ,nIncidentesBCRPId INT NOT NULL
    CONSTRAINT PK_IncidentesBCRPHist PRIMARY KEY CLUSTERED (nIncidentesBCRPHistId)
)
"""


def _propiedad(tabla, valor, columna=None):
    texto = (f"EXEC sys.sp_addextendedproperty @name=N'MS_Description', @value=N'{valor}', "
             f"@level0type=N'SCHEMA',@level0name=N'dbo', @level1type=N'TABLE',@level1name=N'{tabla}'")
    return texto + (f", @level2type=N'COLUMN',@level2name=N'{columna}'\n" if columna else "\n")


def _diccionario(descripcion_fk):
    return (_propiedad("IncidentesBCRP", "Tabla que almacena los incidentes.")
            + _propiedad("IncidentesBCRP", "Indica el código único identificador.", "nIncidentesBCRPId")
            + _propiedad("IncidentesBCRP", "Indica el código de la entidad.", "cCodigoEntidad")
            + _propiedad("IncidentesBCRPHist", "Tabla que almacena el histórico de los incidentes.")
            + _propiedad("IncidentesBCRPHist", "Indica el código único identificador de la tabla.",
                         "nIncidentesBCRPHistId")
            + _propiedad("IncidentesBCRPHist", descripcion_fk, "nIncidentesBCRPId"))


def _ortografia(diccionario):
    return [h for h in verificar_diccionario_tablas(_TABLAS, diccionario) if h.regla == "ERROR_ORTOGRAFICO"]


@unittest.skipUnless(disponible(), "Falta el diccionario de español.")
class NombreDeOtraTablaDelScriptTest(unittest.TestCase):
    def test_caso_real_no_se_marca(self):
        self.assertEqual(_ortografia(_diccionario("Indica el código único identificador de la tabla IncidentesBCRP.")), [])

    def test_columna_de_otra_tabla_no_se_marca(self):
        self.assertEqual(_ortografia(_diccionario("Indica el mismo valor que cCodigoEntidad de la otra tabla.")), [])

    def test_nombre_distinto_al_del_script_se_marca(self):
        hallazgos = _ortografia(_diccionario("Indica el código único identificador de la tabla IncidentesBCRPP."))
        self.assertEqual(len(hallazgos), 1)
        self.assertIn("IncidentesBCRPP", hallazgos[0].mensaje)

    def test_palabra_mal_escrita_de_verdad_se_marca(self):
        hallazgos = _ortografia(_diccionario("Indica el códgo único identificador de la tabla IncidentesBCRP."))
        self.assertEqual(len(hallazgos), 1)
        self.assertIn("códgo", hallazgos[0].mensaje)


@unittest.skipUnless(disponible(), "Falta el diccionario de español.")
class NombreDeTablaMalEscritoTest(unittest.TestCase):
    """Si el error está en el nombre de la tabla del script, lo avisa Tablas (el diccionario lo acepta tal cual)."""

    @staticmethod
    def _de_la_regla(tabla):
        sql = (f"CREATE TABLE dbo.{tabla} (\n    nId INT IDENTITY(1,1)\n"
               f"    CONSTRAINT PK_{tabla} PRIMARY KEY CLUSTERED (nId)\n)")
        return [h for h in verificar_tabla(sql) if h.regla == "TABLA_NOMBRE_MAL_ESCRITO"]

    def test_se_marca(self):
        for tabla, esperado in (("IncidetesBCRP", "IncidentesBCRP"), ("SolicitudArchvos", "SolicitudArchivos")):
            with self.subTest(tabla=tabla):
                hallazgos = self._de_la_regla(tabla)
                self.assertEqual(len(hallazgos), 1)
                self.assertIn(f"Se recomienda corregirlo ({esperado})", hallazgos[0].mensaje)

    def test_no_se_marca(self):
        for tabla in ("IncidentesBCRP", "IncidentesBCRPHist", "CuentasPagadas", "Idempotencia", "RegistroEdifTerrIns",
                      "PagosSegurosDetalleHistorico", "PersonaFichaUnicaDatosDiscapacidad", "DocumentoTextract"):
            with self.subTest(tabla=tabla):
                self.assertEqual(self._de_la_regla(tabla), [])

    def test_diccionario_con_tabla_mal_escrita_no_repite_el_aviso(self):
        tabla = "CREATE TABLE dbo.IncidetesBCRP (\n    nId INT IDENTITY(1,1)\n    CONSTRAINT PK_X PRIMARY KEY CLUSTERED (nId)\n)"
        diccionario = (_propiedad("IncidetesBCRP", "Tabla que almacena los incidentes.")
                       + _propiedad("IncidetesBCRP", "Indica el identificador de IncidetesBCRP.", "nId"))
        self.assertEqual([h for h in verificar_diccionario_tablas(tabla, diccionario)
                          if h.regla == "ERROR_ORTOGRAFICO"], [])
        self.assertEqual(len([h for h in verificar_tabla(tabla) if h.regla == "TABLA_NOMBRE_MAL_ESCRITO"]), 1)


if __name__ == "__main__":
    unittest.main()
