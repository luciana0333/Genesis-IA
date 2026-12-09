"""Observaciones del plan con 4 casos o más van en tabla (usuaria, 8 dic., PRB04: «cuando son más de 3 deberían
aplicar en tabla»): spill a TempDB, sobreestimación de memoria y lectura residual. Con 3 o menos, solo el texto."""

import unittest

from app.analizadores.planes_ejecucion import analizar_plan_negocio, construir_diagrama
from app.analizadores.planes_ejecucion.reglas_reporte import tabla_casos


def _spill(nodo: int, escritas: int) -> str:
    return (f'<RelOp NodeId="{nodo}" PhysicalOp="Sort" LogicalOp="Sort" EstimatedTotalSubtreeCost="0.2" EstimateRows="1">'
            f'<Warnings><SpillToTempDb SpillLevel="1" SpilledThreadCount="1"/>'
            f'<SortSpillDetails GrantedMemoryKb="1840" UsedMemoryKb="1840" WritesToTempDb="{escritas}" '
            f'ReadsFromTempDb="{escritas}"/></Warnings></RelOp>')


def _scan(nodo: int, tabla: str, leidas: int, devueltas: int) -> str:
    return (f'<RelOp NodeId="{nodo}" PhysicalOp="Index Scan" LogicalOp="Index Scan" EstimatedTotalSubtreeCost="0.5" '
            f'EstimateRows="1"><RunTimeInformation><RunTimeCountersPerThread Thread="0" ActualRows="{devueltas}" '
            f'ActualRowsRead="{leidas}" ActualExecutions="1"/></RunTimeInformation>'
            f'<IndexScan><Object Schema="[dbo]" Table="[{tabla}]" Index="[IX_{tabla}]"/></IndexScan></RelOp>')


def _plan(operadores: str) -> str:
    return f"""
<ShowPlanXML><BatchSequence><Batch><Statements>
<StmtSimple StatementType="SELECT" StatementSubTreeCost="1" StatementText="SELECT 1">
  <QueryPlan>
    <RelOp NodeId="0" PhysicalOp="Nested Loops" LogicalOp="Inner Join" EstimatedTotalSubtreeCost="1" EstimateRows="1">
      <NestedLoops>{operadores}</NestedLoops>
    </RelOp>
  </QueryPlan>
</StmtSimple></Statements></Batch></BatchSequence></ShowPlanXML>"""


def _reglas(xml: str):
    return {h.regla: h for h in analizar_plan_negocio(construir_diagrama(xml))}


class TestCasosEnTabla(unittest.TestCase):
    def test_tabla_desde_cuatro(self):
        self.assertIsNone(tabla_casos(["A"], [["1"], ["2"], ["3"]]))
        self.assertEqual(tabla_casos(["A"], [["1"], ["2"], ["3"], ["4"]])["filas"], [["1"], ["2"], ["3"], ["4"]])

    def test_cuatro_spills_en_tabla_sin_columna_tabla(self):
        hallazgo = _reglas(_plan("".join(_spill(n, 100 * n) for n in range(1, 5))))["SPILL_TEMPDB_DETECTADO"]
        self.assertEqual(hallazgo.casosTabla["columnas"], ["Consulta", "Operador", "Páginas en TempDB"])
        self.assertEqual(hallazgo.casosTabla["filas"][3], ["1", "Sort", "400"])
        self.assertIn("Se identificaron 4 spills a TempDB", hallazgo.mensaje)  # el texto sigue completo (Copiar)

    def test_tres_spills_solo_texto(self):
        hallazgo = _reglas(_plan("".join(_spill(n, 100) for n in range(1, 4))))["SPILL_TEMPDB_DETECTADO"]
        self.assertIsNone(getattr(hallazgo, "casosTabla", None))

    def test_cuatro_lecturas_residuales_en_tabla(self):
        xml = _plan("".join(_scan(n, f"T{n}", 2_000_000, n) for n in range(1, 5)))
        hallazgo = _reglas(xml)["LECTURA_RESIDUAL_ELEVADA"]
        self.assertEqual(hallazgo.casosTabla["columnas"],
                         ["Tabla", "Operador", "Consultas", "Filas leídas", "Filas devueltas"])
        self.assertEqual(hallazgo.casosTabla["filas"][0], ["[dbo].[T1]", "Index Scan (IX_T1)", "1", "2,000,000", "1"])


if __name__ == "__main__":
    unittest.main()
