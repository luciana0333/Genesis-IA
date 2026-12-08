"""
«Columna con distinto tipo que en su histórico» (usuaria, 7 dic., dbo.IncidentesBCRP y dbo.IncidentesBCRPHist): «si es
su hist y la tabla física está allí en el mismo script debería mantener el mismo dato». cCodigoEntidad VARCHAR(4) en la
tabla y VARCHAR(5) en el histórico: un valor de 5 caracteres hace fallar el INSERT en la tabla (error 2628, probado en
SQLEXPRESS). Solo la tabla con su histórico; dos tablas sin relación pueden usar el mismo nombre de columna.
"""
import unittest

from app.analizadores.analizador_tablas import verificar_tabla

REGLA = "TIPO_DISTINTO_CON_HISTORICO"


def _script(nombre_hist, col_tabla, col_hist, tabla="dbo.Incidente", esquema_hist="dbo."):
    return (f"CREATE TABLE {tabla} (\n    nIncidenteId INT IDENTITY(1,1)\n    ,{col_tabla}\n"
            f"    CONSTRAINT PK_Incidente PRIMARY KEY CLUSTERED (nIncidenteId)\n)\n\n"
            f"CREATE TABLE {esquema_hist}{nombre_hist} (\n    nIncidenteHistId INT IDENTITY(1,1)\n    ,nIncidenteId INT NOT NULL\n"
            f"    ,{col_hist}\n    CONSTRAINT PK_{nombre_hist.strip('[]')} PRIMARY KEY CLUSTERED (nIncidenteHistId)\n)\n")


def _de_la_regla(sql):
    return [h for h in verificar_tabla(sql) if h.regla == REGLA]


_TEXTO = "COLLATE SQL_Latin1_General_CP1_CI_AS NOT NULL"

SE_MARCA = {
    "caso real (VARCHAR 4 y 5)": _script("IncidenteHist", f"cCodigoEntidad VARCHAR(4) {_TEXTO}",
                                         f"cCodigoEntidad VARCHAR(5) {_TEXTO}"),
    "histórico más chico": _script("IncidenteHist", f"cGlosa VARCHAR(500) {_TEXTO}", f"cGlosa VARCHAR(200) {_TEXTO}"),
    "INT y BIGINT": _script("IncidenteHist", "nMonto INT NOT NULL", "nMonto BIGINT NOT NULL"),
    "DATETIME y DATE": _script("IncidenteHist", "dFecha DATETIME NOT NULL", "dFecha DATE NOT NULL"),
    "DECIMAL con otra escala": _script("IncidenteHist", "nSaldo DECIMAL(18,2) NOT NULL", "nSaldo DECIMAL(18,4) NOT NULL"),
    "sufijo _Hist": _script("Incidente_Hist", "nMonto INT NOT NULL", "nMonto BIGINT NOT NULL"),
    "sufijo Historico": _script("IncidenteHistorico", "nMonto INT NOT NULL", "nMonto BIGINT NOT NULL"),
    "sufijo Log": _script("IncidenteLog", "nMonto INT NOT NULL", "nMonto BIGINT NOT NULL"),
    "mayúsculas distintas": _script("INCIDENTEHIST", "nMonto INT NOT NULL", "NMONTO BIGINT NOT NULL"),
    "con corchetes": _script("[IncidenteHist]", "nMonto INT NOT NULL", "nMonto BIGINT NOT NULL",
                             tabla="[dbo].[Incidente]", esquema_hist="[dbo]."),
}

NO_SE_MARCA = {
    "mismo tipo": _script("IncidenteHist", f"cCodigo VARCHAR(5) {_TEXTO}", f"cCodigo VARCHAR(5) {_TEXTO}"),
    "ceros a la izquierda (VARCHAR(06) = VARCHAR(6))": _script("IncidenteHist", f"cCodigo VARCHAR(06) {_TEXTO}",
                                                               f"cCodigo VARCHAR(6) {_TEXTO}"),
    "IDENTITY en la tabla e INT en el histórico": _script("IncidenteHist", "nMonto INT NOT NULL", "nMonto INT NOT NULL"),
    "columna solo en el histórico": _script("IncidenteHist", "nMonto INT NOT NULL",
                                            "nProceso INT NOT NULL\n    ,nMonto INT NOT NULL"),
    "tabulaciones después del tipo (OCR.DocumentoLog, 89PSA2026)": _script("IncidenteLog", "nMonto INT IDENTITY(1,1)",
                                                                           "nMonto	INT				NOT NULL"),
    "tablas sin relación": _script("Persona", "nMonto INT NOT NULL", "nMonto BIGINT NOT NULL"),
    "nombre que solo empieza igual (IncidenteDetalle)": _script("IncidenteDetalle", "nMonto INT NOT NULL",
                                                                "nMonto BIGINT NOT NULL"),
}


class TipoDistintoConHistoricoTest(unittest.TestCase):
    def test_se_marca(self):
        for caso, sql in SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(len(_de_la_regla(sql)), 1, sql)

    def test_no_se_marca(self):
        for caso, sql in NO_SE_MARCA.items():
            with self.subTest(caso=caso):
                self.assertEqual(_de_la_regla(sql), [], sql)

    def test_historico_solo_no_se_marca(self):
        solo = ("CREATE TABLE dbo.IncidenteHist (\n    nIncidenteHistId INT IDENTITY(1,1)\n    ,nMonto BIGINT NOT NULL\n"
                "    CONSTRAINT PK_IncidenteHist PRIMARY KEY CLUSTERED (nIncidenteHistId)\n)\n")
        self.assertEqual(_de_la_regla(solo), [])

    def test_mensaje_tabla_y_lineas_del_caso_real(self):
        hallazgo = _de_la_regla(SE_MARCA["caso real (VARCHAR 4 y 5)"])[0]
        self.assertEqual(hallazgo.severidad.value, "alto")
        self.assertEqual(
            hallazgo.mensaje,
            "Se identificó la siguiente columna con distinto tipo de dato o tamaño entre la tabla y su histórico: "
            "'cCodigoEntidad': VARCHAR(4) en dbo.Incidente y VARCHAR(5) en dbo.IncidenteHist. Se recomienda usar el "
            "mismo tipo y tamaño en ambas tablas, ya que el histórico guarda los mismos datos y un valor que entra en "
            "una puede fallar o cortarse al guardarse en la otra.")
        # En pantalla va en tabla (Nombre columna | Desglose de tipos), y «Ver en el código» pasa por las dos líneas.
        self.assertEqual(hallazgo.lineas, [3, 10])
        self.assertEqual([(f["tipo"], f["tablas"]) for f in hallazgo.grupos[0]["detalle"]],
                         [("VARCHAR(4)", ["dbo.Incidente"]), ("VARCHAR(5)", ["dbo.IncidenteHist"])])

    def test_varias_columnas_una_fila_cada_una(self):
        sql = _script("IncidenteHist", f"cCodigo VARCHAR(4) {_TEXTO}\n    ,nMonto INT NOT NULL",
                      f"cCodigo VARCHAR(5) {_TEXTO}\n    ,nMonto BIGINT NOT NULL")
        hallazgo = _de_la_regla(sql)[0]
        self.assertEqual([g["nombre"] for g in hallazgo.grupos], ["cCodigo", "nMonto"])
        self.assertTrue(hallazgo.mensaje.startswith("Se identificaron las siguientes columnas"))


if __name__ == "__main__":
    unittest.main()
