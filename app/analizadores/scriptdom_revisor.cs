// Revisor de Genesis sobre el árbol de ScriptDom (el código ya desarmado como lo entiende SQL Server).
// PowerShell lo compila una sola vez al abrir (Add-Type, C# 5 de .NET Framework: sin $"..." ni ?.).
// Devuelve hechos (tipo, línea y datos); los mensajes y la severidad se definen en Python (scriptdom.py).
//
// Los casos que hacen fallar el script o que dan un resultado equivocado se comprobaron en SQL Server.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.SqlServer.TransactSql.ScriptDom;

public static class GenesisRevisor
{
    public static List<Dictionary<string, object>> Revisar(TSqlFragment arbol)
    {
        var ctes = new GenesisBuscaCtes();
        arbol.Accept(ctes);
        var identidades = new GenesisBuscaIdentidad();
        arbol.Accept(identidades);
        var soloEsNulo = new GenesisBuscaSoloEsNulo();
        arbol.Accept(soloEsNulo);
        var unicas = new GenesisBuscaColumnasUnicas();
        arbol.Accept(unicas);
        var bits = new GenesisBuscaBitsConValor();
        arbol.Accept(bits);
        var visitante = new GenesisVisitante();
        visitante.BitsConValor = bits.ConValor();
        visitante.ColumnasUnicas = unicas.Unicas();
        visitante.SoloEsNulo = soloEsNulo;
        visitante.NombresCte = ctes.Nombres;
        visitante.TemporalesDefinidas = identidades.Definidas;
        visitante.TemporalesConIdentity = identidades.ConIdentity;
        arbol.Accept(visitante);
        visitante.Hallazgos.AddRange(GenesisDropSinTemporal.Revisar(arbol));
        return visitante.Hallazgos.OrderBy(h => (int)h["linea"]).ToList();
    }
}

// DROP de una tabla temporal que no se crea ni se usa en todo el script: «DROP TABLE IF EXISTS #TmpRegistros» cuando
// la temporal es #TmpRegistro (usuaria, 2 dic., CANALES.PA_NET_CCEExtArchivoRecep). Con IF EXISTS no da error: el DROP
// no borra nada y nadie se entera. Se mira el script entero (una temporal sigue viva después de un GO).
public static class GenesisDropSinTemporal
{
    private class Buscador : TSqlFragmentVisitor
    {
        public readonly List<Tuple<string, int, int, int>> Drops = new List<Tuple<string, int, int, int>>();
        // Sin IF EXISTS ni IF OBJECT_ID(...) antes: si la tabla no existe, el DROP falla (error 3701, probado).
        public readonly HashSet<string> SinValidar = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private int dentroDeObjectId;

        public override void ExplicitVisit(IfStatement si)
        {
            bool valida = si.Predicate != null && si.Predicate.ScriptTokenStream != null
                && Enumerable.Range(si.Predicate.FirstTokenIndex, si.Predicate.LastTokenIndex - si.Predicate.FirstTokenIndex + 1)
                    .Any(i => string.Equals(si.Predicate.ScriptTokenStream[i].Text, "OBJECT_ID", StringComparison.OrdinalIgnoreCase));
            if (valida) dentroDeObjectId++;
            base.ExplicitVisit(si);
            if (valida) dentroDeObjectId--;
        }

        public override void Visit(DropTableStatement borrar)
        {
            foreach (var objeto in borrar.Objects)
            {
                string nombre = objeto.BaseIdentifier != null ? objeto.BaseIdentifier.Value : null;
                if (nombre == null || !nombre.StartsWith("#")) continue;
                Drops.Add(Tuple.Create(nombre, borrar.StartLine, borrar.FirstTokenIndex, borrar.LastTokenIndex));
                if (!borrar.IsIfExists && dentroDeObjectId == 0) SinValidar.Add(nombre);
            }
        }
    }

    public static List<Dictionary<string, object>> Revisar(TSqlFragment arbol)
    {
        var resultado = new List<Dictionary<string, object>>();
        var buscador = new Buscador();
        arbol.Accept(buscador);
        if (buscador.Drops.Count == 0 || arbol.ScriptTokenStream == null) return resultado;
        // Todas las temporales que aparecen fuera de un DROP (CREATE, INSERT, SELECT, UPDATE, TRUNCATE, JOIN…).
        var usadas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var fichas = arbol.ScriptTokenStream;
        for (int i = 0; i < fichas.Count; i++)
        {
            string texto = fichas[i].Text;
            if (string.IsNullOrEmpty(texto)) continue;
            texto = texto.Trim('[', ']');
            if (!texto.StartsWith("#")) continue;
            if (buscador.Drops.Any(d => i >= d.Item3 && i <= d.Item4)) continue;
            usadas.Add(texto);
        }
        var avisadas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var borrado in buscador.Drops)
        {
            if (usadas.Contains(borrado.Item1) || !avisadas.Add(borrado.Item1)) continue;
            var hallazgo = new Dictionary<string, object>();
            hallazgo["tipo"] = "DROP_TEMPORAL_INEXISTENTE";
            hallazgo["linea"] = borrado.Item2;
            hallazgo["tabla"] = borrado.Item1;
            hallazgo["parecida"] = Parecida(borrado.Item1, usadas) ?? "";
            hallazgo["sin_validar"] = buscador.SinValidar.Contains(borrado.Item1);
            resultado.Add(hallazgo);
        }
        return resultado;
    }

    // La temporal del script que difiere en una o dos letras (#TmpRegistros → #TmpRegistro), si hay una sola.
    private static string Parecida(string nombre, IEnumerable<string> usadas)
    {
        var candidatas = usadas.Where(u => Distancia(nombre.ToLowerInvariant(), u.ToLowerInvariant()) <= 2).ToList();
        return candidatas.Count == 1 ? candidatas[0] : null;
    }

    private static int Distancia(string a, string b)
    {
        var d = new int[a.Length + 1, b.Length + 1];
        for (int i = 0; i <= a.Length; i++) d[i, 0] = i;
        for (int j = 0; j <= b.Length; j++) d[0, j] = j;
        for (int i = 1; i <= a.Length; i++)
            for (int j = 1; j <= b.Length; j++)
                d[i, j] = Math.Min(Math.Min(d[i - 1, j] + 1, d[i, j - 1] + 1), d[i - 1, j - 1] + (a[i - 1] == b[j - 1] ? 0 : 1));
        return d[a.Length, b.Length];
    }
}

// Variable o parámetro declarado en el bloque, con su tipo.
public class GenesisDeclaracion
{
    public string Nombre;
    public int Posicion;
    public int Linea;
    public string Familia = "";   // varchar, nvarchar, int, datetime...
    public int Largo;             // tamaño declarado; -1 = MAX; 0 = sin tamaño o no aplica
    public bool EsTabla;
    public bool EsParametro;
    public bool EsSalida;
    public bool TieneValor;
}

// Nombres de todas las CTE del script (WITH Nombre AS (...)).
// Variables que solo se leen en «@v IS NULL» / «@v IS NOT NULL» (usuaria, 2 dic.,
// CAPTACIONES.AperNorE_InsCuentaCtsDigital_SP: SET @IdCanalElect = (SELECT TOP 1 …) … IF (@IdCanalElect IS NULL)).
// Con un TOP 1 así solo se pregunta si existe algún registro: da igual qué fila traiga. También anota qué variable
// recibe cada subconsulta de SET @v = (SELECT …) y DECLARE @v = (SELECT …).
public class GenesisBuscaSoloEsNulo : TSqlFragmentVisitor
{
    private readonly HashSet<int> asignaciones = new HashSet<int>();
    private readonly HashSet<int> enEsNulo = new HashSet<int>();
    private readonly List<VariableReference> referencias = new List<VariableReference>();
    // Posición de la consulta (SELECT TOP 1 …) -> variable que recibe su valor.
    public readonly Dictionary<int, string> VariableDeLaSubconsulta = new Dictionary<int, string>();

    private static ScalarExpression Desenvuelta(ScalarExpression expresion)
    {
        while (expresion is ParenthesisExpression) expresion = ((ParenthesisExpression)expresion).Expression;
        return expresion;
    }

    private void AnotarSubconsulta(ScalarExpression valor, string variable)
    {
        var subconsulta = Desenvuelta(valor) as ScalarSubquery;
        var consulta = subconsulta != null ? subconsulta.QueryExpression as QuerySpecification : null;
        if (consulta != null) VariableDeLaSubconsulta[consulta.StartOffset] = variable;
    }

    public override void Visit(SetVariableStatement asignacion)
    {
        if (asignacion.Variable == null) return;
        asignaciones.Add(asignacion.Variable.StartOffset);
        // SET @v = (…) solamente; SET @v += (…) también lee el valor anterior.
        if (asignacion.AssignmentKind == AssignmentKind.Equals) AnotarSubconsulta(asignacion.Expression, asignacion.Variable.Name);
    }

    public override void Visit(SelectSetVariable asignacion)
    {
        if (asignacion.Variable != null && asignacion.AssignmentKind == AssignmentKind.Equals)
            asignaciones.Add(asignacion.Variable.StartOffset);
    }

    public override void Visit(DeclareVariableElement declaracion)
    {
        if (declaracion.Value != null) AnotarSubconsulta(declaracion.Value, declaracion.VariableName.Value);
    }

    public override void Visit(BooleanIsNullExpression esNulo)
    {
        var variable = Desenvuelta(esNulo.Expression) as VariableReference;
        if (variable != null) enEsNulo.Add(variable.StartOffset);
    }

    public override void Visit(VariableReference variable) { referencias.Add(variable); }

    /// Se lee al menos una vez y todas sus lecturas son «IS NULL» / «IS NOT NULL».
    public bool SoloSePreguntaSiEsNula(string nombre)
    {
        var lecturas = referencias.Where(r => string.Equals(r.Name, nombre, StringComparison.OrdinalIgnoreCase)
            && !asignaciones.Contains(r.StartOffset)).ToList();
        return lecturas.Count > 0 && lecturas.All(r => enEsNulo.Contains(r.StartOffset));
    }
}

public class GenesisBuscaCtes : TSqlFragmentVisitor
{
    public readonly HashSet<string> Nombres = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    public override void Visit(CommonTableExpression cte) { Nombres.Add(cte.ExpressionName.Value); }
}

// Tablas temporales y variables de tabla definidas en el script, y cuáles tienen una columna IDENTITY
// (CREATE TABLE, DECLARE @T TABLE, ALTER TABLE ... ADD ... IDENTITY o SELECT IDENTITY(...) INTO #T).
// Con IDENTITY, el ORDER BY de un INSERT ... SELECT define la numeración (comprobado en SQL Server, 22 nov.).
public class GenesisBuscaIdentidad : TSqlFragmentVisitor
{
    public readonly HashSet<string> Definidas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    public readonly HashSet<string> ConIdentity = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    private static string Nombre(SchemaObjectName nombre)
    {
        if (nombre == null) return "";
        // [dbo].[#Lavado] es #Lavado: SQL Server ignora el esquema de una temporal (usuaria, 8 dic., PRB04).
        if (nombre.BaseIdentifier != null && nombre.BaseIdentifier.Value.StartsWith("#")) return nombre.BaseIdentifier.Value;
        return string.Join(".", nombre.Identifiers.Select(i => i.Value));
    }

    private void Registrar(string tabla, bool conIdentity)
    {
        if (string.IsNullOrEmpty(tabla) || !(tabla.StartsWith("#") || tabla.StartsWith("@"))) return;
        Definidas.Add(tabla);
        if (conIdentity) ConIdentity.Add(tabla);
    }

    private static bool TieneIdentity(TableDefinition definicion)
    {
        return definicion != null && definicion.ColumnDefinitions.Any(c => c.IdentityOptions != null);
    }

    public override void Visit(CreateTableStatement tabla) { Registrar(Nombre(tabla.SchemaObjectName), TieneIdentity(tabla.Definition)); }

    public override void Visit(DeclareTableVariableBody tabla)
    {
        if (tabla.VariableName != null) Registrar(tabla.VariableName.Value, TieneIdentity(tabla.Definition));
    }

    public override void Visit(AlterTableAddTableElementStatement alter)
    {
        string tabla = Nombre(alter.SchemaObjectName);
        if (TieneIdentity(alter.Definition)) Registrar(tabla, true);
    }

    public override void Visit(SelectStatement sentencia)
    {
        if (sentencia.Into == null) return;
        var buscador = new GenesisBuscaFuncionIdentity();
        sentencia.QueryExpression.Accept(buscador);
        Registrar(Nombre(sentencia.Into), buscador.Encontrada);
    }
}

// Columnas de una temporal o variable de tabla que no se repiten por cómo se crean en el mismo script: IDENTITY,
// PRIMARY KEY o UNIQUE de una sola columna, y ROW_NUMBER() sin PARTITION BY (o IDENTITY()) en un SELECT … INTO.
// «SELECT TOP 1 … FROM #T WHERE nId = @i» trae siempre una sola fila: el TOP sin ORDER BY no se marca (usuaria, 7 dic.,
// RRHH.FluRh_EnvioAlertasAdendas_SP: #tabTemp.nId IDENTITY, #inmediato.id_tabla de ROW_NUMBER).
public class GenesisBuscaColumnasUnicas : TSqlFragmentVisitor
{
    private readonly Dictionary<string, HashSet<string>> porCreacion = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
    // De ROW_NUMBER: dejan de ser únicas si la tabla recibe otro INSERT.
    private readonly Dictionary<string, HashSet<string>> porNumeracion = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> conInsert = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> conIdentityInsert = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    // Columnas que algún UPDATE cambia (por nombre, en cualquier tabla): ya no se puede asegurar que no se repitan.
    private readonly HashSet<string> actualizadas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    private static string Nombre(SchemaObjectName nombre)
    {
        if (nombre == null) return "";
        // [dbo].[#Lavado] es #Lavado: SQL Server ignora el esquema de una temporal (usuaria, 8 dic., PRB04).
        if (nombre.BaseIdentifier != null && nombre.BaseIdentifier.Value.StartsWith("#")) return nombre.BaseIdentifier.Value;
        return string.Join(".", nombre.Identifiers.Select(i => i.Value));
    }

    private static bool EsTemporal(string tabla) { return tabla.StartsWith("#") || tabla.StartsWith("@"); }

    private static void Anotar(Dictionary<string, HashSet<string>> mapa, string tabla, string columna)
    {
        HashSet<string> columnas;
        if (!mapa.TryGetValue(tabla, out columnas)) mapa[tabla] = columnas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        columnas.Add(columna);
    }

    private void DeLaDefinicion(string tabla, TableDefinition definicion)
    {
        if (definicion == null || !EsTemporal(tabla)) return;
        foreach (var columna in definicion.ColumnDefinitions)
        {
            bool unica = columna.IdentityOptions != null
                || columna.Constraints.Any(c => c is UniqueConstraintDefinition);
            if (unica) Anotar(porCreacion, tabla, columna.ColumnIdentifier.Value);
        }
        foreach (var restriccion in definicion.TableConstraints.OfType<UniqueConstraintDefinition>())
            if (restriccion.Columns.Count == 1 && restriccion.Columns[0].Column.MultiPartIdentifier != null)
                Anotar(porCreacion, tabla, restriccion.Columns[0].Column.MultiPartIdentifier.Identifiers.Last().Value);
    }

    public override void Visit(CreateTableStatement tabla) { DeLaDefinicion(Nombre(tabla.SchemaObjectName), tabla.Definition); }

    public override void Visit(DeclareTableVariableBody tabla)
    {
        if (tabla.VariableName != null) DeLaDefinicion(tabla.VariableName.Value, tabla.Definition);
    }

    public override void Visit(SelectStatement sentencia)
    {
        if (sentencia.Into == null) return;
        string tabla = Nombre(sentencia.Into);
        var consulta = sentencia.QueryExpression as QuerySpecification;
        if (!EsTemporal(tabla) || consulta == null) return;
        foreach (var elemento in consulta.SelectElements.OfType<SelectScalarExpression>())
        {
            if (elemento.ColumnName == null) continue;
            var expresion = elemento.Expression;
            while (expresion is ParenthesisExpression) expresion = ((ParenthesisExpression)expresion).Expression;
            var funcion = expresion as FunctionCall;
            bool numeracion = funcion != null && funcion.OverClause != null
                && string.Equals(funcion.FunctionName.Value, "ROW_NUMBER", StringComparison.OrdinalIgnoreCase)
                && funcion.OverClause.Partitions.Count == 0;
            if (numeracion) Anotar(porNumeracion, tabla, elemento.ColumnName.Value);
            else if (expresion is IdentityFunctionCall) Anotar(porCreacion, tabla, elemento.ColumnName.Value);
        }
    }

    public override void Visit(InsertSpecification insercion)
    {
        var destino = insercion.Target as NamedTableReference;
        if (destino != null) conInsert.Add(Nombre(destino.SchemaObject));
        var variable = insercion.Target as VariableTableReference;
        if (variable != null) conInsert.Add(variable.Variable.Name);
    }

    public override void Visit(SetIdentityInsertStatement identidad)
    {
        if (identidad.IsOn) conIdentityInsert.Add(Nombre(identidad.Table));
    }

    public override void Visit(UpdateSpecification actualizacion)
    {
        foreach (var asignacion in actualizacion.SetClauses.OfType<AssignmentSetClause>())
            if (asignacion.Column != null && asignacion.Column.MultiPartIdentifier != null)
                actualizadas.Add(asignacion.Column.MultiPartIdentifier.Identifiers.Last().Value);
    }

    public Dictionary<string, HashSet<string>> Unicas()
    {
        var resultado = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
        foreach (var par in porCreacion)
            if (!conIdentityInsert.Contains(par.Key))
                foreach (var columna in par.Value) if (!actualizadas.Contains(columna)) Anotar(resultado, par.Key, columna);
        foreach (var par in porNumeracion)
            if (!conInsert.Contains(par.Key))
                foreach (var columna in par.Value) if (!actualizadas.Contains(columna)) Anotar(resultado, par.Key, columna);
        return resultado;
    }
}

// CREATE UNIQUE INDEX … ON #T (a, b): clave única de la temporal, aunque se cree después del INSERT.
public class GenesisBuscaIndicesUnicos : TSqlFragmentVisitor
{
    private readonly Dictionary<string, List<HashSet<string>>> claves;
    public GenesisBuscaIndicesUnicos(Dictionary<string, List<HashSet<string>>> claves) { this.claves = claves; }

    public override void Visit(CreateIndexStatement indice)
    {
        if (!indice.Unique || indice.OnName == null || indice.OnName.BaseIdentifier == null) return;
        string tabla = indice.OnName.BaseIdentifier.Value;
        if (!tabla.StartsWith("#")) return;
        var columnas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var columna in indice.Columns)
            if (columna.Column != null && columna.Column.MultiPartIdentifier != null)
                columnas.Add(columna.Column.MultiPartIdentifier.Identifiers.Last().Value);
        if (columnas.Count == 0) return;
        List<HashSet<string>> lista;
        if (!claves.TryGetValue(tabla, out lista)) claves[tabla] = lista = new List<HashSet<string>>();
        lista.Add(columnas);
    }
}

public class GenesisBuscaFuncionIdentity : TSqlFragmentVisitor
{
    public bool Encontrada;
    public override void Visit(IdentityFunctionCall funcion) { Encontrada = true; }
}

// ¿La expresión usa alguna columna? (una función que solo recibe variables da lo mismo en cada fila).
public class GenesisBuscaColumna : TSqlFragmentVisitor
{
    public bool Encontrada;
    public override void Visit(ColumnReferenceExpression columna) { Encontrada = true; }
}

// Variables BIT que nunca quedan NULL: se declaran con 0 o 1 y en todo el script solo reciben 0 o 1 (SET, SELECT @v =,
// UPDATE … SET @v =). Un OUTPUT de EXEC o un FETCH INTO puede dejarlas en NULL: entonces no cuentan. Los parámetros
// tampoco (quien llama puede mandar NULL). Para el CASE sin ELSE (usuaria, 9 dic., PRB09 FluCredAprb_InsDatos_SP L1182).
public class GenesisBuscaBitsConValor : TSqlFragmentVisitor
{
    private readonly HashSet<string> candidatas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> descartadas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    public HashSet<string> ConValor()
    {
        var resultado = new HashSet<string>(candidatas, StringComparer.OrdinalIgnoreCase);
        resultado.ExceptWith(descartadas);
        return resultado;
    }

    public static bool EsCeroOUno(ScalarExpression valor)
    {
        while (valor is ParenthesisExpression) valor = ((ParenthesisExpression)valor).Expression;
        var entero = valor as IntegerLiteral;
        return entero != null && (entero.Value == "0" || entero.Value == "1");
    }

    private void Asigna(VariableReference variable, ScalarExpression valor, bool esIgual)
    {
        if (variable != null && (!esIgual || !EsCeroOUno(valor))) descartadas.Add(variable.Name);
    }

    public override void Visit(DeclareVariableElement elemento)
    {
        var tipo = elemento.DataType as SqlDataTypeReference;
        bool esBit = tipo != null && tipo.SqlDataTypeOption == SqlDataTypeOption.Bit;
        string nombre = elemento.VariableName.Value;
        if (elemento is ProcedureParameter || !esBit || !EsCeroOUno(elemento.Value)) descartadas.Add(nombre);
        else candidatas.Add(nombre);
    }
    public override void Visit(SetVariableStatement asignacion)
    {
        Asigna(asignacion.Variable, asignacion.Expression, asignacion.AssignmentKind == AssignmentKind.Equals);
    }
    public override void Visit(SelectSetVariable asignacion)
    {
        Asigna(asignacion.Variable, asignacion.Expression, asignacion.AssignmentKind == AssignmentKind.Equals);
    }
    public override void Visit(AssignmentSetClause asignacion)
    {
        Asigna(asignacion.Variable, asignacion.NewValue, asignacion.AssignmentKind == AssignmentKind.Equals);
    }
    public override void Visit(ExecuteParameter parametro)
    {
        var variable = parametro.ParameterValue as VariableReference;
        if (parametro.IsOutput && variable != null) descartadas.Add(variable.Name);
    }
    public override void Visit(FetchCursorStatement fetch)
    {
        foreach (var variable in fetch.IntoVariables) descartadas.Add(variable.Name);
    }
}

// Busca un agregado (SUM, COUNT...) sin entrar en subconsultas: en ellas el agregado es válido.
// SUM(...) en el SELECT de la consulta (sin entrar a subconsultas ni tablas derivadas).
public class GenesisBuscaSuma : TSqlFragmentVisitor
{
    public bool Encontrado;
    public override void ExplicitVisit(ScalarSubquery nodo) { }
    public override void ExplicitVisit(QueryDerivedTable nodo) { }
    public override void Visit(FunctionCall funcion)
    {
        if (funcion.CallTarget == null && string.Equals(funcion.FunctionName.Value, "SUM", StringComparison.OrdinalIgnoreCase))
            Encontrado = true;
    }
}

// Comparaciones de una condición (=, <>, LIKE, BETWEEN, IN), también las de sus subconsultas.
public class GenesisBuscaComparaciones : TSqlFragmentVisitor
{
    public List<TSqlFragment> Encontradas = new List<TSqlFragment>();
    public override void Visit(BooleanComparisonExpression nodo) { Encontradas.Add(nodo); }
    public override void Visit(LikePredicate nodo) { Encontradas.Add(nodo); }
    public override void Visit(BooleanTernaryExpression nodo) { Encontradas.Add(nodo); }
    public override void Visit(InPredicate nodo) { Encontradas.Add(nodo); }
}

// Las tablas (o alias) de las columnas de una expresión («» si la columna no lleva alias) y sus variables.
public class GenesisBuscaOrigenes : TSqlFragmentVisitor
{
    public HashSet<string> Tablas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    public HashSet<string> Variables = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    public override void Visit(VariableReference nodo) { Variables.Add(nodo.Name); }
    public override void Visit(ColumnReferenceExpression nodo)
    {
        if (nodo.MultiPartIdentifier == null) return;
        var partes = nodo.MultiPartIdentifier.Identifiers;
        Tablas.Add(partes.Count > 1 ? partes[partes.Count - 2].Value : "");
    }
}

// Columnas que usa una consulta (con su alias o «» si van sin alias) fuera de un tramo del texto (el ON de un JOIN).
// SELECT * o SELECT a.* cuentan como uso; COUNT(*) no es una columna.
public class GenesisBuscaUsos : TSqlFragmentVisitor
{
    public int Desde = -1, Hasta = -1;
    public HashSet<string> Alias = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    public bool SinAlias, Estrella;
    private bool Fuera(TSqlFragment nodo) { return nodo.StartOffset < Desde || nodo.StartOffset >= Hasta; }
    public override void Visit(ColumnReferenceExpression nodo)
    {
        if (!Fuera(nodo) || nodo.ColumnType == ColumnType.Wildcard || nodo.MultiPartIdentifier == null) return;
        var partes = nodo.MultiPartIdentifier.Identifiers;
        if (partes.Count > 1) Alias.Add(partes[partes.Count - 2].Value); else SinAlias = true;
    }
    public override void Visit(SelectStarExpression nodo)
    {
        if (!Fuera(nodo)) return;
        var partes = nodo.Qualifier == null ? null : nodo.Qualifier.Identifiers;
        if (partes == null || partes.Count == 0) Estrella = true; else Alias.Add(partes[partes.Count - 1].Value);
    }
}

public class GenesisBuscaAgregado : TSqlFragmentVisitor
{
    public int Linea;
    public override void ExplicitVisit(ScalarSubquery nodo) { }
    public override void ExplicitVisit(QueryDerivedTable nodo) { }
    public override void Visit(FunctionCall funcion)
    {
        if (Linea == 0 && funcion.OverClause == null && GenesisVisitante.EsAgregado(funcion)) Linea = funcion.StartLine;
    }
}

// Divisor que ya convierte el 0 en NULL por dentro: SUM(IIF(x = 0, NULL, x)), SUM(CASE WHEN x = 0 THEN NULL …), SUM(NULLIF(x, 0)).
public class GenesisBuscaCeroANull : TSqlFragmentVisitor
{
    public bool Encontrado;
    private static bool EsNull(ScalarExpression e)
    {
        while (e is ParenthesisExpression) e = ((ParenthesisExpression)e).Expression;
        return e is NullLiteral;
    }
    private static bool EsCero(ScalarExpression e)
    {
        while (e is ParenthesisExpression) e = ((ParenthesisExpression)e).Expression;
        decimal valor;
        return e is Literal && !(e is StringLiteral) && decimal.TryParse(((Literal)e).Value, System.Globalization.NumberStyles.Any,
            System.Globalization.CultureInfo.InvariantCulture, out valor) && valor == 0;
    }
    // igual = true: «x = 0» (el THEN da NULL); igual = false: «x <> 0» (lo demás da NULL).
    private static bool ComparaConCero(BooleanExpression condicion, bool igual)
    {
        while (condicion is BooleanParenthesisExpression) condicion = ((BooleanParenthesisExpression)condicion).Expression;
        var comparacion = condicion as BooleanComparisonExpression;
        if (comparacion == null || !(EsCero(comparacion.FirstExpression) || EsCero(comparacion.SecondExpression))) return false;
        var tipo = comparacion.ComparisonType;
        return igual ? tipo == BooleanComparisonType.Equals
            : tipo == BooleanComparisonType.NotEqualToBrackets || tipo == BooleanComparisonType.NotEqualToExclamation;
    }
    public override void Visit(IIfCall llamada)
    {
        if ((ComparaConCero(llamada.Predicate, true) && EsNull(llamada.ThenExpression))
            || (ComparaConCero(llamada.Predicate, false) && EsNull(llamada.ElseExpression))) Encontrado = true;
    }
    public override void Visit(SearchedCaseExpression caso)
    {
        foreach (var cuando in caso.WhenClauses)
            if (ComparaConCero(cuando.WhenExpression, true) && EsNull(cuando.ThenExpression)) Encontrado = true;
        if (caso.WhenClauses.Count == 1 && ComparaConCero(caso.WhenClauses[0].WhenExpression, false)
            && (caso.ElseExpression == null || EsNull(caso.ElseExpression))) Encontrado = true;
    }
    public override void Visit(NullIfExpression nulo)
    {
        if (EsCero(nulo.SecondExpression)) Encontrado = true;
    }
}

// --- DECIMAL / NUMERIC sin decimales (usuaria, 10 dic., PRB10 dbo.PA_Ins_MovBaja «@nMontoVenta Decimal =0»): SQL Server
// lo toma como DECIMAL(18,0) y redondea a entero (probado: 1250.75 queda en 1251 y 0.40 en 0). Variables, parámetros,
// columnas (temporales, variables tabla, WITH de OPENJSON / OPENXML), CAST / CONVERT, .value() de XML y RETURNS.
// No se marca lo que es entero: por el dato (COUNT, DATEDIFF, un INT…), por el nombre (nMovNro, nCantidad, nDias) o por
// ser IDENTITY; tampoco DECIMAL(18,0), que se escribió a propósito, ni ROUND(x, 0). DECIMAL(18) solo si es un monto.
public class GenesisDecimales : TSqlFragmentVisitor
{
    public enum Clase { Entero, Decimal, Desconocido }
    public readonly List<Dictionary<string, object>> Casos = new List<Dictionary<string, object>>();

    private class Declarado { public DataTypeReference Tipo; public int Linea; public bool EsParametro; }
    private class Conversion { public DataTypeReference Tipo; public ScalarExpression Valor; public TSqlFragment Nodo; }
    private readonly Dictionary<string, Declarado> variables = new Dictionary<string, Declarado>(StringComparer.OrdinalIgnoreCase);
    private readonly Dictionary<string, List<ScalarExpression>> valores = new Dictionary<string, List<ScalarExpression>>(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> conOtrosValores = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    private readonly List<Conversion> conversiones = new List<Conversion>();
    private readonly HashSet<int> enOperacion = new HashSet<int>();

    // Nombres de montos y tasas: en cualquier parte del nombre (nMontoVenta, nSaldoCap) o como palabra completa (nTEA).
    private static readonly Regex NombreDeMonto = new Regex(
        @"monto|saldo|importe|tasa|inter[eé]s|capital|costo|precio|deuda|porcentaje|porcen|comisi[oó]n|provisi[oó]n|sueldo|"
        + @"remunera|soles|d[oó]lares|deducible|desembols|dep[oó]sito|retiro|gasto|impuesto|descuento|valorneto|cambio|deprecia",
        RegexOptions.IgnoreCase);
    private static readonly HashSet<string> PalabrasDeMonto = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "tea", "tem", "tcea", "trea", "tna", "itf", "igv", "mora", "pago", "abono", "cargo", "cuota", "mto", "sld", "porc", "pct",
          "ingreso", "ingresos", "egreso", "egresos", "factor", "ratio", "promedio" };
    private static readonly HashSet<string> PalabrasDeEntero = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "id", "nro", "num", "numero", "número", "cod", "codigo", "código", "cant", "cantidad", "dia", "dias", "día", "días", "mes",
          "meses", "anio", "anios", "año", "años", "ano", "anho", "periodo", "semestre", "item", "orden", "correlativo", "secuencia",
          "contador", "conteo", "count", "cont", "edad", "fila", "filas", "registro", "registros", "pagina", "página", "estado", "flag",
          "plazo", "version", "versión", "tipo", "movnro", "nromov", "linea", "línea", "indice", "índice", "dni", "ruc", "telefono",
          "celular", "tarjeta", "cuenta", "lote", "moneda", "agencia", "area", "nivel", "minutos", "segundos", "horas", "veces" };

    private static Clase PorNombre(string nombre)
    {
        if (string.IsNullOrEmpty(nombre)) return Clase.Desconocido;
        nombre = nombre.TrimStart('@', '#');
        var palabras = Regex.Matches(nombre, @"\p{Lu}+(?!\p{Ll})|\p{Lu}?\p{Ll}+").Cast<Match>().Select(m => m.Value).ToList();
        bool deEntero = palabras.Any(p => PalabrasDeEntero.Contains(p));
        // nNroCuota, nCantidadPagos: lo que cuenta manda sobre «cuota» o «pago»; nMontoMes sigue siendo un monto.
        if (NombreDeMonto.IsMatch(nombre))
            return palabras.Any(p => p.StartsWith("cant", StringComparison.OrdinalIgnoreCase) || p.Equals("nro", StringComparison.OrdinalIgnoreCase)
                                     || p.Equals("id", StringComparison.OrdinalIgnoreCase) || p.StartsWith("cod", StringComparison.OrdinalIgnoreCase)
                                     || p.StartsWith("num", StringComparison.OrdinalIgnoreCase)) ? Clase.Entero : Clase.Decimal;
        if (deEntero) return Clase.Entero;
        return palabras.Any(p => PalabrasDeMonto.Contains(p)) ? Clase.Decimal : Clase.Desconocido;
    }

    // Cantidad de números entre paréntesis: 0 (DECIMAL), 1 (DECIMAL(18)), 2 (DECIMAL(18,2)); -1 si no es DECIMAL / NUMERIC.
    private static int Tamanos(DataTypeReference tipo)
    {
        var sql = tipo as SqlDataTypeReference;
        if (sql == null || (sql.SqlDataTypeOption != SqlDataTypeOption.Decimal && sql.SqlDataTypeOption != SqlDataTypeOption.Numeric)) return -1;
        return sql.Parameters.Count;
    }

    private static Clase PorTipo(DataTypeReference tipo)
    {
        var sql = tipo as SqlDataTypeReference;
        if (sql == null) return Clase.Desconocido;
        switch (sql.SqlDataTypeOption)
        {
            case SqlDataTypeOption.Int: case SqlDataTypeOption.BigInt: case SqlDataTypeOption.SmallInt:
            case SqlDataTypeOption.TinyInt: case SqlDataTypeOption.Bit: return Clase.Entero;
            case SqlDataTypeOption.Money: case SqlDataTypeOption.SmallMoney: case SqlDataTypeOption.Float:
            case SqlDataTypeOption.Real: return Clase.Decimal;
            case SqlDataTypeOption.Decimal: case SqlDataTypeOption.Numeric:
                return sql.Parameters.Count > 1 && sql.Parameters[1].Value.TrimStart('0') != "" ? Clase.Decimal : Clase.Entero;
        }
        return Clase.Desconocido;
    }

    private static ScalarExpression Desenvuelta(ScalarExpression e)
    {
        while (true)
        {
            if (e is ParenthesisExpression) e = ((ParenthesisExpression)e).Expression;
            else if (e is UnaryExpression) e = ((UnaryExpression)e).Expression;
            else return e;
        }
    }

    private Clase Juntas(IEnumerable<ScalarExpression> partes)
    {
        var clases = partes.Where(p => p != null && !(Desenvuelta(p) is NullLiteral)).Select(ClaseDe).ToList();
        if (clases.Contains(Clase.Decimal)) return Clase.Decimal;
        return clases.Count > 0 && clases.All(c => c == Clase.Entero) ? Clase.Entero : Clase.Desconocido;
    }

    private static readonly HashSet<string> FuncionesEnteras = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "COUNT", "COUNT_BIG", "DATEDIFF", "DATEDIFF_BIG", "DATEPART", "YEAR", "MONTH", "DAY", "LEN", "DATALENGTH", "ROW_NUMBER", "RANK",
          "DENSE_RANK", "NTILE", "CHARINDEX", "PATINDEX", "FLOOR", "CEILING", "SIGN", "SCOPE_IDENTITY", "CHECKSUM" };
    private static readonly HashSet<string> FuncionesQueConservan = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "SUM", "MAX", "MIN", "AVG", "ABS", "LAG", "LEAD", "FIRST_VALUE", "LAST_VALUE" };

    private Clase ClaseDe(ScalarExpression expresion)
    {
        var e = Desenvuelta(expresion);
        if (e is IntegerLiteral) return Clase.Entero;
        if (e is NumericLiteral || e is RealLiteral || e is MoneyLiteral) return Clase.Decimal;
        var texto = e as StringLiteral;
        if (texto != null)
            return Regex.IsMatch(texto.Value, @"^\s*-?\d*\.\d+\s*$") ? Clase.Decimal
                : Regex.IsMatch(texto.Value, @"^\s*-?\d+\s*$") ? Clase.Entero : Clase.Desconocido;
        if (e is GlobalVariableExpression) return Clase.Entero;  // @@ROWCOUNT, @@ERROR
        var variable = e as VariableReference;
        if (variable != null)
        {
            Declarado declarado;
            var clase = variables.TryGetValue(variable.Name, out declarado) ? PorTipo(declarado.Tipo) : Clase.Desconocido;
            return clase == Clase.Desconocido ? PorNombre(variable.Name) : clase;
        }
        var columna = e as ColumnReferenceExpression;
        if (columna != null)
            return columna.MultiPartIdentifier == null ? Clase.Desconocido : PorNombre(columna.MultiPartIdentifier.Identifiers.Last().Value);
        if (e is CastCall) return PorTipo(((CastCall)e).DataType);
        if (e is ConvertCall) return PorTipo(((ConvertCall)e).DataType);
        if (e is TryCastCall) return PorTipo(((TryCastCall)e).DataType);
        if (e is TryConvertCall) return PorTipo(((TryConvertCall)e).DataType);
        if (e is CoalesceExpression) return Juntas(((CoalesceExpression)e).Expressions);
        if (e is NullIfExpression) return ClaseDe(((NullIfExpression)e).FirstExpression);
        if (e is IIfCall) return Juntas(new[] { ((IIfCall)e).ThenExpression, ((IIfCall)e).ElseExpression });
        if (e is SearchedCaseExpression)
            return Juntas(((SearchedCaseExpression)e).WhenClauses.Select(w => w.ThenExpression).Concat(new[] { ((SearchedCaseExpression)e).ElseExpression }));
        if (e is SimpleCaseExpression)
            return Juntas(((SimpleCaseExpression)e).WhenClauses.Select(w => w.ThenExpression).Concat(new[] { ((SimpleCaseExpression)e).ElseExpression }));
        var operacion = e as BinaryExpression;
        if (operacion != null) return Juntas(new[] { operacion.FirstExpression, operacion.SecondExpression });
        var subconsulta = e as ScalarSubquery;
        if (subconsulta != null)
        {
            var consulta = subconsulta.QueryExpression as QuerySpecification;
            var elemento = consulta != null && consulta.SelectElements.Count == 1 ? consulta.SelectElements[0] as SelectScalarExpression : null;
            return elemento == null ? Clase.Desconocido : ClaseDe(elemento.Expression);
        }
        var funcion = e as FunctionCall;
        if (funcion == null || funcion.CallTarget != null) return Clase.Desconocido;
        string nombre = funcion.FunctionName.Value;
        if (FuncionesEnteras.Contains(nombre)) return Clase.Entero;
        if (nombre.Equals("ROUND", StringComparison.OrdinalIgnoreCase) && funcion.Parameters.Count >= 2)
        {
            var decimales = Desenvuelta(funcion.Parameters[1]) as IntegerLiteral;
            return decimales != null && decimales.Value.Trim('0') == "" ? Clase.Entero : ClaseDe(funcion.Parameters[0]);
        }
        if (nombre.Equals("ISNULL", StringComparison.OrdinalIgnoreCase)) return Juntas(funcion.Parameters);
        if (FuncionesQueConservan.Contains(nombre) && funcion.Parameters.Count > 0) return ClaseDe(funcion.Parameters[0]);
        return Clase.Desconocido;
    }

    private void Agregar(int linea, string elemento, string frase, string tipo)
    {
        Casos.Add(new Dictionary<string, object> { { "linea", linea }, { "elemento", elemento }, { "frase", frase }, { "tipoDato", tipo } });
    }

    private static string Escrito(TSqlFragment nodo)
    {
        var texto = new System.Text.StringBuilder();
        for (int i = nodo.FirstTokenIndex; i <= nodo.LastTokenIndex; i++) texto.Append(nodo.ScriptTokenStream[i].Text);
        return Regex.Replace(texto.ToString(), @"\s+", " ").Trim();
    }

    private static string NombreTipo(DataTypeReference tipo) { return Regex.Replace(Escrito(tipo), @"\s+", "").ToUpperInvariant(); }

    private static bool PorNombreSeMarca(int tamanos, string nombre)
    {
        var clase = PorNombre(nombre);
        return tamanos == 0 ? clase != Clase.Entero : tamanos == 1 && clase == Clase.Decimal;
    }

    private void Guardar(string variable, ScalarExpression valor, AssignmentKind tipo)
    {
        List<ScalarExpression> lista;
        if (!valores.TryGetValue(variable, out lista)) valores[variable] = lista = new List<ScalarExpression>();
        if (valor == null || tipo == AssignmentKind.DivideEquals) conOtrosValores.Add(variable);
        else lista.Add(valor);
    }

    public override void Visit(DeclareVariableElement elemento)
    {
        string nombre = elemento.VariableName.Value;
        if (!variables.ContainsKey(nombre))
            variables[nombre] = new Declarado { Tipo = elemento.DataType, Linea = elemento.StartLine, EsParametro = elemento is ProcedureParameter };
        if (elemento.Value != null) Guardar(nombre, elemento.Value, AssignmentKind.Equals);
    }
    public override void Visit(SetVariableStatement a) { if (a.Variable != null) Guardar(a.Variable.Name, a.Expression, a.AssignmentKind); }
    public override void Visit(SelectSetVariable a) { if (a.Variable != null) Guardar(a.Variable.Name, a.Expression, a.AssignmentKind); }
    public override void Visit(AssignmentSetClause a) { if (a.Variable != null) Guardar(a.Variable.Name, a.NewValue, a.AssignmentKind); }
    public override void Visit(ExecuteParameter parametro)
    {
        var variable = parametro.ParameterValue as VariableReference;
        if (parametro.IsOutput && variable != null) conOtrosValores.Add(variable.Name);
    }
    public override void Visit(FetchCursorStatement fetch) { foreach (var variable in fetch.IntoVariables) conOtrosValores.Add(variable.Name); }

    public override void Visit(ColumnDefinitionBase columna)
    {
        if (columna.ColumnIdentifier == null) return;
        var definicion = columna as ColumnDefinition;
        if (definicion != null && definicion.IdentityOptions != null) return;
        int tamanos = Tamanos(columna.DataType);
        string nombre = columna.ColumnIdentifier.Value;
        if (tamanos >= 0 && PorNombreSeMarca(tamanos, nombre))
            Agregar(columna.StartLine, "la columna " + nombre, "que la columna " + nombre + " se define como", NombreTipo(columna.DataType));
    }

    public override void Visit(ScalarFunctionReturnType retorno)
    {
        int tamanos = Tamanos(retorno.DataType);
        if (tamanos == 0) Agregar(retorno.StartLine, "el resultado de la función", "que la función devuelve", NombreTipo(retorno.DataType));
    }

    // CAST(n AS DECIMAL) / x: si no se sabe qué es n, suele ser un entero convertido para que la división dé decimales.
    public override void Visit(BinaryExpression operacion)
    {
        if (operacion.BinaryExpressionType != BinaryExpressionType.Divide && operacion.BinaryExpressionType != BinaryExpressionType.Multiply) return;
        enOperacion.Add(Desenvuelta(operacion.FirstExpression).StartOffset);
        enOperacion.Add(Desenvuelta(operacion.SecondExpression).StartOffset);
    }

    private void Convierte(DataTypeReference tipo, ScalarExpression valor, TSqlFragment nodo)
    {
        if (Tamanos(tipo) >= 0) conversiones.Add(new Conversion { Tipo = tipo, Valor = valor, Nodo = nodo });
    }
    public override void Visit(CastCall c) { Convierte(c.DataType, c.Parameter, c); }
    public override void Visit(ConvertCall c) { Convierte(c.DataType, c.Parameter, c); }
    public override void Visit(TryCastCall c) { Convierte(c.DataType, c.Parameter, c); }
    public override void Visit(TryConvertCall c) { Convierte(c.DataType, c.Parameter, c); }

    private static readonly Regex DecimalEnXml = new Regex(@"^\s*(decimal|numeric|dec)\s*(\(\s*\d+\s*\))?\s*$", RegexOptions.IgnoreCase);

    public override void Visit(FunctionCall funcion)
    {
        if (funcion.CallTarget == null || funcion.Parameters.Count != 2 || funcion.FunctionName.Value != "value") return;
        var tipo = Desenvuelta(funcion.Parameters[1]) as StringLiteral;
        var ruta = Desenvuelta(funcion.Parameters[0]) as StringLiteral;
        var partes = tipo == null ? Match.Empty : DecimalEnXml.Match(tipo.Value);
        if (!partes.Success || ruta == null) return;
        // El último nombre de la ruta: (MontoCuota/text())[1] -> MontoCuota; @nSaldo -> nSaldo.
        var nombres = Regex.Matches(ruta.Value.Replace("text()", ""), @"[\w]*\p{L}[\w]*");
        string nombre = nombres.Count > 0 ? nombres[nombres.Count - 1].Value : "";
        if (PorNombreSeMarca(partes.Groups[2].Success ? 1 : 0, nombre))
            Agregar(funcion.StartLine, "el valor '" + ruta.Value + "' del XML", "que el valor '" + ruta.Value + "' del XML se lee como",
                    Regex.Replace(tipo.Value, @"\s+", "").ToUpperInvariant());
    }

    /// Con todo el código leído: qué variables y conversiones pierden decimales.
    public void Cerrar()
    {
        foreach (var par in variables)
        {
            int tamanos = Tamanos(par.Value.Tipo);
            if (tamanos < 0 || tamanos > 1) continue;
            List<ScalarExpression> lista;
            if (!valores.TryGetValue(par.Key, out lista)) lista = new List<ScalarExpression>();
            var clases = lista.Where(v => !(Desenvuelta(v) is NullLiteral)).Select(ClaseDe).ToList();
            bool marcar = clases.Contains(Clase.Decimal) || PorNombreSeMarca(tamanos, par.Key);
            // Una variable que solo recibe enteros (COUNT, DATEDIFF, un INT) no pierde nada, salvo que el nombre diga monto.
            if (marcar && !clases.Contains(Clase.Decimal) && PorNombre(par.Key) == Clase.Desconocido && !par.Value.EsParametro
                && clases.Count > 0 && clases.All(c => c == Clase.Entero) && !conOtrosValores.Contains(par.Key)) marcar = false;
            if (marcar) Agregar(par.Value.Linea, par.Key, "que " + par.Key + " se declara como", NombreTipo(par.Value.Tipo));
        }
        foreach (var conversion in conversiones)
        {
            int tamanos = Tamanos(conversion.Tipo);
            if (tamanos > 1) continue;
            var clase = ClaseDe(conversion.Valor);
            if (clase == Clase.Entero || (clase == Clase.Desconocido && (tamanos == 1 || enOperacion.Contains(conversion.Nodo.StartOffset)))) continue;
            string escrito = Escrito(conversion.Nodo);
            Agregar(conversion.Nodo.StartLine, escrito, "la conversión " + escrito, "");
        }
    }
}

// Qué valores recibe cada variable (DECLARE, SET, SELECT) y cuáles llegan por otro lado (OUTPUT, FETCH, parámetro).
public class GenesisValoresDeVariables : TSqlFragmentVisitor
{
    public readonly Dictionary<string, List<ScalarExpression>> Valores = new Dictionary<string, List<ScalarExpression>>(StringComparer.OrdinalIgnoreCase);
    public readonly HashSet<string> DeAfuera = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    private void Guardar(string variable, ScalarExpression valor)
    {
        List<ScalarExpression> lista;
        if (!Valores.TryGetValue(variable, out lista)) Valores[variable] = lista = new List<ScalarExpression>();
        if (valor == null) DeAfuera.Add(variable); else lista.Add(valor);
    }
    public override void Visit(DeclareVariableElement d)
    {
        if (d is ProcedureParameter) DeAfuera.Add(d.VariableName.Value);
        if (d.Value != null) Guardar(d.VariableName.Value, d.Value);
    }
    public override void Visit(SetVariableStatement a) { if (a.Variable != null) Guardar(a.Variable.Name, a.AssignmentKind == AssignmentKind.Equals ? a.Expression : null); }
    public override void Visit(SelectSetVariable a) { if (a.Variable != null) Guardar(a.Variable.Name, a.AssignmentKind == AssignmentKind.Equals ? a.Expression : null); }
    public override void Visit(AssignmentSetClause a) { if (a.Variable != null) DeAfuera.Add(a.Variable.Name); }
    public override void Visit(ExecuteParameter p) { var v = p.ParameterValue as VariableReference; if (p.IsOutput && v != null) DeAfuera.Add(v.Name); }
    public override void Visit(FetchCursorStatement f) { foreach (var v in f.IntoVariables) DeAfuera.Add(v.Name); }
}

public class GenesisVisitante : TSqlFragmentVisitor
{
    public readonly List<Dictionary<string, object>> Hallazgos = new List<Dictionary<string, object>>();
    public HashSet<string> NombresCte = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    public GenesisBuscaSoloEsNulo SoloEsNulo = new GenesisBuscaSoloEsNulo();
    public HashSet<string> TemporalesDefinidas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    public HashSet<string> TemporalesConIdentity = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    // Condiciones de los CASE / IIF abiertos: una división dentro de uno que valida el divisor ya está protegida.
    private readonly List<string> condicionesCase = new List<string>();

    private static readonly HashSet<string> Agregados = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "SUM", "COUNT", "COUNT_BIG", "AVG", "MIN", "MAX", "STDEV", "STDEVP", "VAR", "VARP", "STRING_AGG" };
    private static readonly HashSet<string> FuncionesSobreColumna = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "YEAR", "MONTH", "DAY", "DATEPART", "DATEDIFF", "DATEADD", "ISNULL", "UPPER", "LOWER", "LTRIM", "RTRIM",
          "TRIM", "REPLACE", "ABS", "EOMONTH", "FORMAT" };
    private static readonly HashSet<string> TiposFecha = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "datetime", "smalldatetime", "datetime2" };
    private static readonly HashSet<string> TiposTexto = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "varchar", "char", "nvarchar", "nchar" };
    private static readonly HashSet<string> TiposNumero = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "int", "bigint", "smallint", "tinyint", "decimal", "numeric", "money", "smallmoney", "float", "real" };
    // Métodos de los tipos XML, hierarchyid y geography (R.X.value(...)): no son funciones propias.
    private static readonly HashSet<string> MetodosDeTipos = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "value", "query", "exist", "nodes", "modify", "ToString", "GetAncestor", "GetDescendant", "GetLevel",
          "IsDescendantOf", "GetReparentedValue", "STDistance", "STAsText", "STContains", "STIntersects", "Lat", "Long" };
    private static readonly Regex PalabrasSql = new Regex(@"\b(SELECT|INSERT|UPDATE|DELETE|WHERE|EXEC|EXECUTE|FROM)\b", RegexOptions.IgnoreCase);
    private static readonly Regex Credencial = new Regex(@"\b(pwd|password)\s*=\s*[^;'\s]+", RegexOptions.IgnoreCase);
    private static readonly Regex SoloFecha = new Regex(@"^\s*\d{4}-?\d{2}-?\d{2}\s*$");

    // --- Estado del bloque actual (entre GO) ---------------------------------------------------------
    private Dictionary<string, int> temporales;
    private Dictionary<string, GenesisDeclaracion> declaraciones;
    private Dictionary<string, Dictionary<string, string>> columnasDeTablas;   // #T / @T -> columna -> tipo
    private HashSet<int> objetivos;      // posición de las variables que reciben un valor (no son lecturas)
    private HashSet<int> ignoradas;      // @p = ... de un EXEC: es el parámetro del procedimiento llamado
    private HashSet<int> lecturasNulas;  // @x IS NULL, ISNULL(@x, ...): leer NULL ahí es intencional
    private List<KeyValuePair<string, int>> escrituras;   // variable -> posición desde la que ya tiene valor
    private List<Tuple<string, int, int>> usos;           // variable, posición, línea
    private List<Tuple<string, int>> etiquetasGoto;       // etiqueta, línea del GOTO
    private HashSet<string> etiquetas;
    private List<Tuple<string, int, string>> sentencias;  // texto normalizado, línea, tipo (bloques repetidos)
    private HashSet<int> sentenciasEnCatch = new HashSet<int>();  // líneas de esas sentencias que están en un CATCH
    private List<Tuple<int, string>> concatenaciones;     // SQL dinámico armado con un parámetro de texto
    private bool ejecutaDinamico;
    private bool xactAbort;
    private bool anidamientoAvisado;
    // ROLLBACK_CON_TRANCOUNT_MAYOR_A_1: transacciones abiertas una dentro de otra (BEGIN TRAN sin COMMIT antes) y
    // SAVE TRANSACTION. Con un solo nivel, «IF @@TRANCOUNT > 1» nunca se cumple (usuaria, 1 dic., PA_INSERCTSSUELDOS).
    private int nivelTransaccion, nivelTransaccionMaximo;
    private bool usaSavepoint;

    private int profundidadWhile, profundidadCondicion, profundidadCase, profundidadExists, profundidadTry,
                profundidadCatch, profundidadGuarda, profundidadAnidamiento;
    private readonly Stack<Dictionary<string, string>> tablasDelFrom = new Stack<Dictionary<string, string>>();
    // El WHERE u ON que se está recorriendo (el más interno): LIKE '%…' no se marca si la misma columna ya se filtra
    // por su inicio en ese filtro (usuaria, 7 dic.).
    private readonly Stack<BooleanExpression> condicionesActuales = new Stack<BooleanExpression>();
    // Temporal -> columnas que no se repiten (IDENTITY, PK/UNIQUE de una columna, ROW_NUMBER sin PARTITION BY).
    public Dictionary<string, HashSet<string>> ColumnasUnicas = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
    // Variables BIT que nunca quedan NULL (GenesisBuscaBitsConValor).
    public HashSet<string> BitsConValor = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    private readonly Stack<HashSet<string>> opcionalesDelFrom = new Stack<HashSet<string>>();
    // ISNULL sobre columnas: columnas NOT NULL de las temporales del script (tabla -> columna -> línea) y de dónde
    // se llena cada columna de una temporal (tabla -> columna -> tabla física y columna de origen).
    private Dictionary<string, Dictionary<string, int>> columnasNoNulas;
    private Dictionary<string, Dictionary<string, Tuple<string, string>>> origenes;
    private readonly HashSet<int> isnullRevisados = new HashSet<int>();
    // CASE que son el argumento de MAX / MIN / COUNT / AVG / STRING_AGG: el NULL sin ELSE es justo lo que se busca
    // (MAX(CASE WHEN rol = 20 THEN cPersCod END) pasa filas a columnas; un ELSE cambiaría el resultado).
    private readonly HashSet<int> casesEnAgregado = new HashSet<int>();
    // Claves únicas (PRIMARY KEY / UNIQUE) de las temporales y variables tabla: tabla -> conjuntos de columnas.
    private readonly Dictionary<string, List<HashSet<string>>> clavesUnicas =
        new Dictionary<string, List<HashSet<string>>>(StringComparer.OrdinalIgnoreCase);
    // UNION que alimentan un INSERT a una tabla con clave única sobre esas columnas: quitar repetidos es necesario,
    // con UNION ALL el INSERT fallaría (usuaria, 8 dic., PRB05 ConciliacionDiaria).
    private readonly HashSet<int> unionesNecesarios = new HashSet<int>();
    // Consulta en curso, para ver su WHERE desde un CASE.
    private readonly Stack<QuerySpecification> consultasEnCurso = new Stack<QuerySpecification>();
    private static readonly HashSet<string> AgregadosQueIgnoranNull = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
    {
        "MAX", "MIN", "COUNT", "COUNT_BIG", "AVG", "STRING_AGG",
    };
    private readonly Stack<bool> consultasConFrom = new Stack<bool>();
    private int actualizacionesAbiertas;

    private void Agregar(string tipo, int linea, params object[] pares)
    {
        var hallazgo = new Dictionary<string, object>();
        hallazgo["tipo"] = tipo;
        hallazgo["linea"] = linea;
        for (int i = 0; i + 1 < pares.Length; i += 2) hallazgo[(string)pares[i]] = pares[i + 1];
        Hallazgos.Add(hallazgo);
    }

    // --- Utilidades ------------------------------------------------------------------------------------
    private static string Nombre(SchemaObjectName nombre)
    {
        if (nombre == null) return "";
        // [dbo].[#Lavado] es #Lavado: SQL Server ignora el esquema de una temporal (usuaria, 8 dic., PRB04).
        if (nombre.BaseIdentifier != null && nombre.BaseIdentifier.Value.StartsWith("#")) return nombre.BaseIdentifier.Value;
        return string.Join(".", nombre.Identifiers.Select(i => i.Value));
    }

    private static bool TieneColumna(ScalarExpression expresion)
    {
        var buscador = new GenesisBuscaColumna();
        if (expresion != null) expresion.Accept(buscador);
        return buscador.Encontrada;
    }

    public static bool EsAgregado(FunctionCall funcion)
    {
        return funcion.CallTarget == null && Agregados.Contains(funcion.FunctionName.Value);
    }

    private static string Texto(TSqlFragment fragmento)
    {
        if (fragmento == null || fragmento.FirstTokenIndex < 0) return "";
        var texto = new StringBuilder();
        for (int i = fragmento.FirstTokenIndex; i <= fragmento.LastTokenIndex; i++)
        {
            var ficha = fragmento.ScriptTokenStream[i];
            if (ficha.TokenType == TSqlTokenType.SingleLineComment || ficha.TokenType == TSqlTokenType.MultilineComment) continue;
            texto.Append(ficha.TokenType == TSqlTokenType.WhiteSpace ? " " : ficha.Text);
        }
        return Regex.Replace(texto.ToString(), @"\s+", " ").Trim();
    }

    // Texto para comparar dos fragmentos: sin espacios, comentarios ni mayúsculas.
    private static string Normalizado(TSqlFragment fragmento)
    {
        if (fragmento == null || fragmento.FirstTokenIndex < 0) return "";
        var partes = new List<string>();
        for (int i = fragmento.FirstTokenIndex; i <= fragmento.LastTokenIndex; i++)
        {
            var ficha = fragmento.ScriptTokenStream[i];
            if (ficha.TokenType == TSqlTokenType.WhiteSpace || ficha.TokenType == TSqlTokenType.SingleLineComment
                || ficha.TokenType == TSqlTokenType.MultilineComment) continue;
            partes.Add(ficha.Text.ToUpperInvariant());
        }
        return string.Join(" ", partes);
    }

    private static int CantidadDeFichas(TSqlFragment fragmento)
    {
        int cantidad = 0;
        for (int i = fragmento.FirstTokenIndex; i <= fragmento.LastTokenIndex; i++)
        {
            var tipo = fragmento.ScriptTokenStream[i].TokenType;
            if (tipo != TSqlTokenType.WhiteSpace && tipo != TSqlTokenType.SingleLineComment
                && tipo != TSqlTokenType.MultilineComment) cantidad++;
        }
        return cantidad;
    }

    private static bool Contiene(TSqlFragment fragmento, params string[] palabras)
    {
        if (fragmento == null || fragmento.FirstTokenIndex < 0) return false;
        for (int i = fragmento.FirstTokenIndex; i <= fragmento.LastTokenIndex; i++)
        {
            string texto = fragmento.ScriptTokenStream[i].Text;
            if (palabras.Any(p => string.Equals(texto, p, StringComparison.OrdinalIgnoreCase))) return true;
        }
        return false;
    }

    private static ScalarExpression SinParentesis(ScalarExpression expresion)
    {
        while (expresion is ParenthesisExpression) expresion = ((ParenthesisExpression)expresion).Expression;
        return expresion;
    }

    // CAST/CONVERT a DATE directamente sobre una columna de fecha (por el estándar de nombres: dFecha, dtRegistro, o
    // con «Fec»/«Fecha» y sin prefijo de texto o número, como Fec_Rep). Genesis no conoce el tipo real de la columna.
    private static bool ConvierteColumnaFechaADate(ScalarExpression parametro, DataTypeReference tipo)
    {
        var sql = tipo as SqlDataTypeReference;
        var columna = parametro != null ? SinParentesis(parametro) as ColumnReferenceExpression : null;
        if (sql == null || sql.SqlDataTypeOption != SqlDataTypeOption.Date || columna == null) return false;
        string nombre = NombreColumna(columna);
        if (System.Text.RegularExpressions.Regex.IsMatch(nombre, "^dt?[A-Z]")) return true;
        return nombre.IndexOf("fec", StringComparison.OrdinalIgnoreCase) >= 0
               && !System.Text.RegularExpressions.Regex.IsMatch(nombre, "^[cnb][A-Z]");
    }

    // Un valor que no depende de la fila: 1, '13', -1, NULL o una variable.
    private static bool EsValorFijo(ScalarExpression expresion)
    {
        var e = SinParentesis(expresion);
        if (e is Literal || e is VariableReference) return true;
        var unaria = e as UnaryExpression;
        return unaria != null && SinParentesis(unaria.Expression) is Literal;
    }

    // Valor fijo, también convertido con CAST o CONVERT: CAST(3082.00 AS MONEY), CONVERT(VARCHAR(8), 's/period').
    private static bool EsValorFijoConvertido(ScalarExpression expresion)
    {
        var e = SinParentesis(expresion);
        var cast = e as CastCall;
        if (cast != null) return EsValorFijoConvertido(cast.Parameter);
        var convert = e as ConvertCall;
        if (convert != null) return EsValorFijoConvertido(convert.Parameter);
        return EsValorFijo(e);
    }

    // Columna del SELECT que no depende de la fila: «@x = 1» o «CAST(3082.00 AS MONEY)».
    private static bool EsElementoDeValorFijo(SelectElement elemento)
    {
        var asignacion = elemento as SelectSetVariable;
        if (asignacion != null)
            return asignacion.AssignmentKind == AssignmentKind.Equals && EsValorFijoConvertido(asignacion.Expression);
        var columna = elemento as SelectScalarExpression;
        return columna != null && EsValorFijoConvertido(columna.Expression);
    }

    private static BooleanExpression SinParentesis(BooleanExpression expresion)
    {
        while (expresion is BooleanParenthesisExpression) expresion = ((BooleanParenthesisExpression)expresion).Expression;
        return expresion;
    }

    private static QuerySpecification PrimeraConsulta(QueryExpression consulta)
    {
        while (true)
        {
            var parentesis = consulta as QueryParenthesisExpression;
            var union = consulta as BinaryQueryExpression;
            if (parentesis != null) consulta = parentesis.QueryExpression;
            else if (union != null) consulta = union.FirstQueryExpression;
            else return consulta as QuerySpecification;
        }
    }

    private static void TipoDe(DataTypeReference tipo, GenesisDeclaracion declaracion)
    {
        var sql = tipo as SqlDataTypeReference;
        if (sql == null) { declaracion.Familia = tipo != null ? Nombre(tipo.Name).ToLowerInvariant() : ""; return; }
        declaracion.Familia = sql.SqlDataTypeOption.ToString().ToLowerInvariant();
        if (sql.Parameters.Count == 0) return;
        if (sql.Parameters[0] is MaxLiteral) declaracion.Largo = -1;
        else
        {
            int largo;
            if (int.TryParse(sql.Parameters[0].Value, out largo)) declaracion.Largo = largo;
        }
    }

    private GenesisDeclaracion Declarada(string nombre, int posicion)
    {
        GenesisDeclaracion declaracion;
        if (declaraciones.TryGetValue(nombre, out declaracion) && declaracion.Posicion <= posicion) return declaracion;
        return null;
    }

    private static bool EsTemporal(string tabla)
    {
        return tabla != null && (tabla.StartsWith("#") || tabla.StartsWith("@"));
    }

    // Temporal, variable de tabla, CTE o función que devuelve una tabla: no es una tabla física con índices.
    // Una subconsulta o un CROSS APPLY (SELECT … UNION ALL …) tampoco es una tabla física: sus columnas no tienen índice
    // (usuaria, 25 nov.: ISNULL(C.nImporte, 0) de un CROSS APPLY salía como «función sobre la columna»).
    private bool NoEsFisica(string tabla)
    {
        return EsTemporal(tabla) || EsSubconsulta(tabla) || (tabla != null && NombresCte.Contains(tabla));
    }

    // TOP (2147483647) o TOP 100 PERCENT: devuelve todas las filas (truco para el optimizador), así que el ORDER BY no
    // cambia qué filas trae (usuaria, 25 nov.).
    private static bool TopDeTodasLasFilas(TopRowFilter top)
    {
        var valor = SinParentesis(top.Expression) as Literal;
        if (valor == null) return false;
        string texto = valor.Value.Trim();
        return top.Percent ? texto == "100" : texto == "2147483647" || texto == "9223372036854775807";
    }

    // Origen de las columnas de STRING_SPLIT, OPENJSON, dbo.fn_X() o @xml.nodes(): se trata como una subconsulta
    // (no es una tabla física) y, además, una función sobre su columna no impide ningún índice (usuaria, 23 nov.:
    // TRIM(S.value) de STRING_SPLIT se marcaba como «función sobre la columna»).
    private const string FUNCION_DE_TABLA = "(funcion de tabla)";
    private static readonly HashSet<string> FuncionesDeTabla = new HashSet<string>(StringComparer.Ordinal)
    {
        "GlobalFunctionTableReference", "SchemaObjectFunctionTableReference", "OpenJsonTableReference",
        "OpenXmlTableReference", "VariableMethodCallTableReference", "BuiltInFunctionTableReference",
    };

    private static bool EsSubconsulta(string tabla)
    {
        return tabla == "(subconsulta)" || tabla == FUNCION_DE_TABLA;
    }

    // Columna dentro de funciones anidadas: YEAR(CAST(dFecha AS DATE)) -> dFecha.
    private static ColumnReferenceExpression ColumnaDentro(ScalarExpression expresion)
    {
        var e = SinParentesis(expresion);
        var columna = e as ColumnReferenceExpression;
        if (columna != null) return columna;
        var cast = e as CastCall;
        if (cast != null) return ColumnaDentro(cast.Parameter);
        var convert = e as ConvertCall;
        if (convert != null) return ColumnaDentro(convert.Parameter);
        var llamada = e as FunctionCall;
        if (llamada != null && llamada.CallTarget == null && llamada.Parameters.Count > 0
            && FuncionesSobreColumna.Contains(llamada.FunctionName.Value))
            return ColumnaDentro(llamada.Parameters[0]);
        var izquierda = e as LeftFunctionCall;  // LEFT(col, n)
        if (izquierda != null && izquierda.Parameters.Count > 0) return ColumnaDentro(izquierda.Parameters[0]);
        return null;
    }

    // Tabla de una columna (c.cCodigo -> la tabla del alias c), según el FROM de la consulta actual.
    private string TablaDe(ColumnReferenceExpression columna)
    {
        if (columna.MultiPartIdentifier == null || tablasDelFrom.Count == 0) return null;
        var partes = columna.MultiPartIdentifier.Identifiers;
        var actual = tablasDelFrom.Peek();
        if (partes.Count >= 2)
        {
            string calificador = partes[partes.Count - 2].Value;
            foreach (var mapa in tablasDelFrom)
            {
                string tabla;
                if (mapa.TryGetValue(calificador, out tabla)) return tabla;
            }
            return null;
        }
        return actual.Count == 1 ? actual.Values.First() : null;
    }

    // a.dFecha dentro de una subconsulta cuyo FROM no tiene «a»: es de la consulta de afuera, un valor fijo para cada
    // ejecución de la subconsulta. DATEADD(DAY, 1, a.dFecha) no impide el índice de la tabla de la subconsulta
    // (usuaria, 9 dic., PRB06 pa_RiesgosAnexo15A: «WHERE CAST(dFecCamb AS DATE) = DATEADD(DAY, 1, a.dCtaSaldoFecha)»).
    private bool EsDeLaConsultaExterna(ColumnReferenceExpression columna)
    {
        if (columna.MultiPartIdentifier == null || tablasDelFrom.Count < 2) return false;
        var partes = columna.MultiPartIdentifier.Identifiers;
        if (partes.Count < 2) return false;
        string calificador = partes[partes.Count - 2].Value;
        return !tablasDelFrom.Peek().ContainsKey(calificador) && tablasDelFrom.Any(m => m.ContainsKey(calificador));
    }

    private static string NombreColumna(ColumnReferenceExpression columna)
    {
        if (columna.MultiPartIdentifier == null) return "";
        return columna.MultiPartIdentifier.Identifiers.Last().Value;
    }

    private static Dictionary<string, string> MapaDelFrom(FromClause from)
    {
        return MapaDelFrom(from, null);
    }

    // `opcionales`: nombres (alias) de las tablas del lado opcional de un LEFT / RIGHT / FULL JOIN u OUTER APPLY,
    // cuyas columnas pueden llegar en NULL aunque en la tabla sean NOT NULL.
    private static Dictionary<string, string> MapaDelFrom(FromClause from, HashSet<string> opcionales)
    {
        var mapa = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (from != null) foreach (var referencia in from.TableReferences) LlenarMapa(referencia, mapa, opcionales, false);
        return mapa;
    }

    private static void LlenarMapa(TableReference referencia, Dictionary<string, string> mapa)
    {
        LlenarMapa(referencia, mapa, null, false);
    }

    private static void LlenarMapa(TableReference referencia, Dictionary<string, string> mapa, HashSet<string> opcionales,
                                   bool opcional)
    {
        var calificado = referencia as QualifiedJoin;
        var sinCalificar = referencia as UnqualifiedJoin;
        var parentesis = referencia as JoinParenthesisTableReference;
        if (calificado != null)
        {
            var tipo = calificado.QualifiedJoinType;
            LlenarMapa(calificado.FirstTableReference, mapa, opcionales,
                       opcional || tipo == QualifiedJoinType.RightOuter || tipo == QualifiedJoinType.FullOuter);
            LlenarMapa(calificado.SecondTableReference, mapa, opcionales,
                       opcional || tipo == QualifiedJoinType.LeftOuter || tipo == QualifiedJoinType.FullOuter);
            return;
        }
        if (sinCalificar != null)
        {
            LlenarMapa(sinCalificar.FirstTableReference, mapa, opcionales, opcional);
            LlenarMapa(sinCalificar.SecondTableReference, mapa, opcionales,
                       opcional || sinCalificar.UnqualifiedJoinType == UnqualifiedJoinType.OuterApply);
            return;
        }
        if (parentesis != null) { LlenarMapa(parentesis.Join, mapa, opcionales, opcional); return; }
        var nombrada = referencia as NamedTableReference;
        var variable = referencia as VariableTableReference;
        var conAlias = referencia as TableReferenceWithAlias;
        // STRING_SPLIT, OPENJSON, dbo.fn_X(), @xml.nodes(…): funciones que devuelven una tabla, sin índices propios.
        string tabla = nombrada != null ? Nombre(nombrada.SchemaObject) : variable != null ? variable.Variable.Name
            : FuncionesDeTabla.Contains(referencia.GetType().Name) ? FUNCION_DE_TABLA : "(subconsulta)";
        var nombres = new List<string>();
        if (conAlias != null && conAlias.Alias != null) nombres.Add(conAlias.Alias.Value);
        else if (nombrada != null) { nombres.Add(tabla); nombres.Add(nombrada.SchemaObject.BaseIdentifier.Value); }
        else if (variable != null) nombres.Add(tabla);
        foreach (var nombre in nombres)
        {
            mapa[nombre] = tabla;
            if (opcional && opcionales != null) opcionales.Add(nombre);
        }
    }

    // Tabla de la columna y si está del lado opcional de un OUTER JOIN, según los FROM que la rodean.
    private string TablaDe(ColumnReferenceExpression columna, out bool opcional)
    {
        opcional = false;
        if (columna.MultiPartIdentifier == null || tablasDelFrom.Count == 0) return null;
        var partes = columna.MultiPartIdentifier.Identifiers;
        var mapas = tablasDelFrom.ToArray();
        var opcionales = opcionalesDelFrom.ToArray();
        if (partes.Count >= 2)
        {
            string calificador = partes[partes.Count - 2].Value;
            for (int i = 0; i < mapas.Length; i++)
            {
                string tabla;
                if (!mapas[i].TryGetValue(calificador, out tabla)) continue;
                opcional = opcionales[i].Contains(calificador);
                return tabla;
            }
            return null;
        }
        if (mapas[0].Count == 0) return null;
        var unica = mapas[0].Values.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        if (unica.Count != 1) return null;
        opcional = opcionales[0].Count > 0;
        return unica[0];
    }

    // --- Bloque (entre GO): se reinicia el estado y al final se revisan las variables --------------------
    public override void ExplicitVisit(TSqlBatch lote)
    {
        temporales = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        declaraciones = new Dictionary<string, GenesisDeclaracion>(StringComparer.OrdinalIgnoreCase);
        columnasDeTablas = new Dictionary<string, Dictionary<string, string>>(StringComparer.OrdinalIgnoreCase);
        columnasNoNulas = new Dictionary<string, Dictionary<string, int>>(StringComparer.OrdinalIgnoreCase);
        origenes = new Dictionary<string, Dictionary<string, Tuple<string, string>>>(StringComparer.OrdinalIgnoreCase);
        objetivos = new HashSet<int>();
        ignoradas = new HashSet<int>();
        lecturasNulas = new HashSet<int>();
        escrituras = new List<KeyValuePair<string, int>>();
        usos = new List<Tuple<string, int, int>>();
        etiquetasGoto = new List<Tuple<string, int>>();
        etiquetas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        sentencias = new List<Tuple<string, int, string>>();
        sentenciasEnCatch = new HashSet<int>();
        concatenaciones = new List<Tuple<int, string>>();
        ejecutaDinamico = xactAbort = anidamientoAvisado = false;
        clavesUnicas.Clear();
        // CREATE UNIQUE INDEX sobre una temporal, aunque esté después del INSERT (usuaria, 8 dic., PRB05 Sel_Resumen).
        lote.Accept(new GenesisBuscaIndicesUnicos(clavesUnicas));

        valoresDeVariables = new GenesisValoresDeVariables();
        lote.Accept(valoresDeVariables);
        RevisarLista(lote.Statements);
        base.ExplicitVisit(lote);
        CerrarBloque();
        var decimales = new GenesisDecimales();
        lote.Accept(decimales);
        decimales.Cerrar();
        foreach (var caso in decimales.Casos)
            Agregar("DECIMAL_SIN_DECIMALES", (int)caso["linea"], "elemento", caso["elemento"], "frase", caso["frase"],
                    "tipoDato", caso["tipoDato"]);
    }

    private void CerrarBloque()
    {
        var avisadas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var uso in usos)
        {
            string nombre = uso.Item1;
            var declaracion = Declarada(nombre, uso.Item2);
            // 137: la variable no está declarada (o se usa antes de su DECLARE).
            if (declaracion == null)
            {
                if (avisadas.Add(nombre)) Agregar("VARIABLE_NO_DECLARADA", uso.Item3, "variable", nombre);
                continue;
            }
            // Se lee antes de recibir un valor: vale NULL.
            if (declaracion.EsParametro || declaracion.EsTabla || declaracion.TieneValor || declaracion.Familia == "cursor") continue;
            if (objetivos.Contains(uso.Item2) || lecturasNulas.Contains(uso.Item2)) continue;
            bool asignada = escrituras.Any(e => string.Equals(e.Key, nombre, StringComparison.OrdinalIgnoreCase) && e.Value <= uso.Item2);
            if (!asignada && avisadas.Add(nombre))
                Agregar("VARIABLE_SIN_VALOR", uso.Item3, "variable", nombre, "familia", declaracion.Familia);
        }
        foreach (var declaracion in declaraciones.Values.Where(d => d.EsParametro))
        {
            bool usado = usos.Any(u => string.Equals(u.Item1, declaracion.Nombre, StringComparison.OrdinalIgnoreCase));
            if (!usado) Agregar("PARAMETRO_SIN_USO", declaracion.Linea, "variable", declaracion.Nombre);
            else if (declaracion.EsSalida && !escrituras.Any(e => string.Equals(e.Key, declaracion.Nombre, StringComparison.OrdinalIgnoreCase)))
                Agregar("PARAMETRO_OUTPUT_SIN_VALOR", declaracion.Linea, "variable", declaracion.Nombre);
        }
        foreach (var salto in etiquetasGoto.Where(g => !etiquetas.Contains(g.Item1)))
            Agregar("GOTO_SIN_ETIQUETA", salto.Item2, "etiqueta", salto.Item1);
        // La misma instrucción en el TRY y en el CATCH es a propósito: el CATCH vuelve a leer o reintenta tras el error
        // (usuaria, 7 dic., PRB03 PA_Documento_Ins_Solicitud: relee la idempotencia tras el error 2601/2627).
        foreach (var todas in sentencias.GroupBy(s => s.Item1))
        {
            // Si alguna está fuera del CATCH, solo cuentan esas; si todas están en CATCH, cuentan todas.
            var grupo = todas.Where(s => !sentenciasEnCatch.Contains(s.Item2)).ToList();
            if (grupo.Count == 0) grupo = todas.ToList();
            if (grupo.Count < 2) continue;
            Agregar("BLOQUE_REPETIDO", grupo.Skip(1).First().Item2, "lineas", grupo.Select(s => s.Item2).ToArray(),
                    "instruccion", grupo.First().Item3);
        }
        if (ejecutaDinamico)
            foreach (var concatenacion in concatenaciones)
                Agregar("SQL_DINAMICO_CONCATENA_PARAMETRO", concatenacion.Item1, "variable", concatenacion.Item2);
    }

    // --- Declaraciones y asignaciones de variables ---------------------------------------------------
    public override void Visit(DeclareVariableElement elemento)
    {
        string nombre = elemento.VariableName.Value;
        var parametro = elemento as ProcedureParameter;
        if (declaraciones.ContainsKey(nombre))
            Agregar("VARIABLE_DECLARADA_DOS_VECES", elemento.StartLine, "variable", nombre, "primera", declaraciones[nombre].Linea);
        var declaracion = new GenesisDeclaracion
        {
            Nombre = nombre, Posicion = elemento.StartOffset, Linea = elemento.StartLine,
            EsParametro = parametro != null, EsSalida = parametro != null && parametro.Modifier == ParameterModifier.Output,
            TieneValor = elemento.Value != null,
        };
        TipoDe(elemento.DataType, declaracion);
        if (!declaraciones.ContainsKey(nombre)) declaraciones[nombre] = declaracion;
        if (elemento.Value != null)
        {
            escrituras.Add(new KeyValuePair<string, int>(nombre, elemento.StartOffset + elemento.FragmentLength));
            RevisarTextoLargo(declaracion, elemento.Value, elemento.StartLine);
            if (parametro == null) RevisarDatoCortado(declaracion, elemento.Value, elemento.StartLine, null);
            RevisarConcatenacion(elemento.Value, nombre);
        }
    }

    public override void Visit(DeclareTableVariableBody tabla)
    {
        if (tabla.VariableName == null) return;
        string nombre = tabla.VariableName.Value;
        if (declaraciones.ContainsKey(nombre))
            Agregar("VARIABLE_DECLARADA_DOS_VECES", tabla.StartLine, "variable", nombre, "primera", declaraciones[nombre].Linea);
        else
            declaraciones[nombre] = new GenesisDeclaracion { Nombre = nombre, Posicion = tabla.StartOffset, Linea = tabla.StartLine, EsTabla = true };
        RevisarDefinicion(nombre, tabla.Definition);
        if (tabla.Definition != null && !columnasDeVariablesTabla.ContainsKey(nombre))
        {
            var columnas = new Dictionary<string, GenesisDeclaracion>(StringComparer.OrdinalIgnoreCase);
            foreach (var columna in tabla.Definition.ColumnDefinitions)
            {
                if (columna.ColumnIdentifier == null || columna.DataType == null) continue;
                var tipo = new GenesisDeclaracion { Nombre = "la columna " + columna.ColumnIdentifier.Value + " de " + nombre };
                TipoDe(columna.DataType, tipo);
                columnas[columna.ColumnIdentifier.Value] = tipo;
            }
            columnasDeVariablesTabla[nombre] = columnas;
        }
    }

    // Columnas (con su tipo) de cada DECLARE @T TABLE (…), para «Dato cortado» (usuaria, 7 dic.).
    private readonly Dictionary<string, Dictionary<string, GenesisDeclaracion>> columnasDeVariablesTabla =
        new Dictionary<string, Dictionary<string, GenesisDeclaracion>>(StringComparer.OrdinalIgnoreCase);

    // Columnas de texto de cada temporal (CREATE TABLE #T, ALTER TABLE #T ADD), para «Dato cortado» (usuaria, 11 dic.,
    // PRB10 PA_BienesAsegurados_Ins_Bienes: #T.cUsuario VARCHAR(10) en @cUser VARCHAR(4)). Si la temporal se crea más de una
    // vez, queda el tamaño más chico: solo se marca lo que es seguro en todas.
    private void AnotarColumnasDeTemporal(string tabla, TableDefinition definicion)
    {
        if (definicion == null || tabla == null || !tabla.StartsWith("#")) return;
        Dictionary<string, GenesisDeclaracion> columnas;
        if (!columnasDeVariablesTabla.TryGetValue(tabla, out columnas))
            columnasDeVariablesTabla[tabla] = columnas = new Dictionary<string, GenesisDeclaracion>(StringComparer.OrdinalIgnoreCase);
        foreach (var columna in definicion.ColumnDefinitions)
        {
            if (columna.ColumnIdentifier == null || columna.DataType == null) continue;
            string nombre = columna.ColumnIdentifier.Value;
            var tipo = new GenesisDeclaracion { Nombre = "la columna " + nombre + " de " + tabla };
            TipoDe(columna.DataType, tipo);
            GenesisDeclaracion previa;
            if (columnas.TryGetValue(nombre, out previa) && TiposTexto.Contains(previa.Familia)
                && (!TiposTexto.Contains(tipo.Familia) || tipo.Largo == -1 || (previa.Largo != -1 && previa.Largo <= tipo.Largo))) continue;
            columnas[nombre] = tipo;
        }
    }

    public override void Visit(AlterTableAddTableElementStatement alter)
    {
        AnotarColumnasDeTemporal(Nombre(alter.SchemaObjectName), alter.Definition);
    }

    // ALTER TABLE #T ALTER COLUMN c VARCHAR(4): el tamaño nuevo reemplaza al anterior.
    public override void Visit(AlterTableAlterColumnStatement alter)
    {
        string tabla = Nombre(alter.SchemaObjectName);
        Dictionary<string, GenesisDeclaracion> columnas;
        if (alter.DataType == null || alter.ColumnIdentifier == null || !columnasDeVariablesTabla.TryGetValue(tabla, out columnas)) return;
        var tipo = new GenesisDeclaracion { Nombre = "la columna " + alter.ColumnIdentifier.Value + " de " + tabla };
        TipoDe(alter.DataType, tipo);
        columnas[alter.ColumnIdentifier.Value] = tipo;
    }

    // Columna de una temporal o variable tabla del FROM, también con JOIN: por su alias o, sin alias, si una sola la tiene
    // (con dos, SQL Server daría error de columna ambigua).
    private GenesisDeclaracion ColumnaDeTemporal(QuerySpecification consulta, ColumnReferenceExpression columna)
    {
        if (consulta == null || consulta.FromClause == null || columna.MultiPartIdentifier == null) return null;
        var partes = columna.MultiPartIdentifier.Identifiers;
        var mapa = MapaDelFrom(consulta.FromClause);
        IEnumerable<string> tablas = mapa.Values.Distinct(StringComparer.OrdinalIgnoreCase);
        if (partes.Count >= 2)
        {
            string tabla;
            if (!mapa.TryGetValue(partes[partes.Count - 2].Value, out tabla)) return null;
            tablas = new[] { tabla };
        }
        GenesisDeclaracion encontrada = null;
        foreach (var tabla in tablas)
        {
            Dictionary<string, GenesisDeclaracion> columnas;
            GenesisDeclaracion tipo;
            if (tabla == null || !columnasDeVariablesTabla.TryGetValue(tabla, out columnas) || !columnas.TryGetValue(partes.Last().Value, out tipo)) continue;
            if (encontrada != null) return null;
            encontrada = tipo;
        }
        return encontrada;
    }

    // Funciones que no cambian el largo del dato: ISNULL(c, ''), MAX(c), UPPER(c), LTRIM(RTRIM(c)), COALESCE(c, '').
    private static readonly HashSet<string> ConservanElLargo = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "ISNULL", "MAX", "MIN", "UPPER", "LOWER", "LTRIM", "RTRIM", "TRIM" };
    private static ScalarExpression SinFuncionesDeLargo(ScalarExpression valor)
    {
        while (true)
        {
            valor = SinParentesis(valor);
            var funcion = valor as FunctionCall;
            var coalesce = valor as CoalesceExpression;
            if (funcion != null && funcion.CallTarget == null && funcion.Parameters.Count > 0 && ConservanElLargo.Contains(funcion.FunctionName.Value))
                valor = funcion.Parameters[0];
            else if (coalesce != null && coalesce.Expressions.Count > 0) valor = coalesce.Expressions[0];
            else return valor;
        }
    }

    // DECLARE cur CURSOR FOR SELECT c FROM #T … FETCH NEXT FROM cur INTO @v: cada columna va a su variable.
    private readonly Dictionary<string, QuerySpecification> consultasDeCursores = new Dictionary<string, QuerySpecification>(StringComparer.OrdinalIgnoreCase);
    public override void Visit(DeclareCursorStatement cursor)
    {
        if (cursor.Name == null || cursor.CursorDefinition == null || cursor.CursorDefinition.Select == null) return;
        consultasDeCursores[cursor.Name.Value] = cursor.CursorDefinition.Select.QueryExpression as QuerySpecification;
    }

    private void RevisarFetch(FetchCursorStatement fetch)
    {
        QuerySpecification consulta;
        if (fetch.Cursor == null || fetch.Cursor.Name == null || fetch.Cursor.Name.Identifier == null
            || !consultasDeCursores.TryGetValue(fetch.Cursor.Name.Identifier.Value, out consulta) || consulta == null
            || consulta.SelectElements.Count != fetch.IntoVariables.Count) return;
        for (int i = 0; i < fetch.IntoVariables.Count; i++)
        {
            var elemento = consulta.SelectElements[i] as SelectScalarExpression;
            string variable = fetch.IntoVariables[i].Name;
            // El mismo FETCH suele repetirse dentro del WHILE: un solo caso.
            if (elemento != null && fetchRevisados.Add(fetch.Cursor.Name.Identifier.Value + "|" + i + "|" + variable))
                RevisarDatoCortado(Declarada(variable, fetch.StartOffset), elemento.Expression, fetch.StartLine,
                                   ColumnasDeOpenJson(consulta), consulta);
        }
    }
    private readonly HashSet<string> fetchRevisados = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    private void Asigna(VariableReference variable, TSqlFragment hasta, AssignmentKind tipo)
    {
        if (variable == null) return;
        // SET @i += 1 también lee la variable: no se marca como solo escritura.
        if (tipo == AssignmentKind.Equals) objetivos.Add(variable.StartOffset);
        escrituras.Add(new KeyValuePair<string, int>(variable.Name, hasta.StartOffset + hasta.FragmentLength));
    }

    public override void Visit(SetVariableStatement asignacion)
    {
        Asigna(asignacion.Variable, asignacion, asignacion.AssignmentKind);
        if (asignacion.Variable == null || asignacion.Expression == null) return;
        var declaracion = Declarada(asignacion.Variable.Name, asignacion.StartOffset);
        if (asignacion.AssignmentKind == AssignmentKind.Equals)
        {
            RevisarTextoLargo(declaracion, asignacion.Expression, asignacion.StartLine);
            RevisarDatoCortado(declaracion, asignacion.Expression, asignacion.StartLine, null);
        }
        RevisarConcatenacion(asignacion.Expression, asignacion.Variable.Name);
    }

    public override void Visit(SelectSetVariable asignacion)
    {
        Asigna(asignacion.Variable, asignacion, asignacion.AssignmentKind);
        var declaracion = Declarada(asignacion.Variable.Name, asignacion.StartOffset);
        if (asignacion.AssignmentKind == AssignmentKind.Equals) RevisarTextoLargo(declaracion, asignacion.Expression, asignacion.StartLine);
        RevisarConcatenacion(asignacion.Expression, asignacion.Variable.Name);
    }

    public override void Visit(AssignmentSetClause asignacion)
    {
        if (asignacion.Variable != null) Asigna(asignacion.Variable, asignacion, asignacion.AssignmentKind);
    }

    public override void Visit(FetchCursorStatement fetch)
    {
        RevisarFetch(fetch);
        foreach (var variable in fetch.IntoVariables) Asigna(variable, fetch, AssignmentKind.Equals);
    }

    public override void Visit(ExecuteParameter parametro)
    {
        if (parametro.Variable != null) ignoradas.Add(parametro.Variable.StartOffset);
        var valor = parametro.ParameterValue as VariableReference;
        if (parametro.IsOutput && valor != null) Asigna(valor, parametro, AssignmentKind.Equals);
    }

    public override void Visit(ExecuteSpecification ejecucion)
    {
        if (ejecucion.Variable != null) Asigna(ejecucion.Variable, ejecucion, AssignmentKind.Equals);
        if (ejecucion.ExecutableEntity is ExecutableStringList)
        {
            ejecutaDinamico = true;
            foreach (var parte in ((ExecutableStringList)ejecucion.ExecutableEntity).Strings) RevisarConcatenacion(parte, null);
        }
    }

    public override void Visit(VariableReference variable)
    {
        if (ignoradas.Contains(variable.StartOffset)) return;
        usos.Add(Tuple.Create(variable.Name, variable.StartOffset, variable.StartLine));
    }

    public override void Visit(BooleanIsNullExpression expresion)
    {
        var variable = SinParentesis(expresion.Expression) as VariableReference;
        if (variable != null) lecturasNulas.Add(variable.StartOffset);
    }

    public override void Visit(CoalesceExpression expresion)
    {
        // COALESCE(CASE … END, CASE … END): el NULL del CASE sin ELSE es justo lo que hace probar el siguiente valor
        // (usuaria, 8 dic., PRB05 Sel_Resumen).
        foreach (var parametro in expresion.Expressions) MarcarCaseConValorPorDefecto(parametro);
        var variable = expresion.Expressions.Count > 0 ? SinParentesis(expresion.Expressions[0]) as VariableReference : null;
        if (variable != null) lecturasNulas.Add(variable.StartOffset);
    }

    // --- Texto unido a un número sin convertir (usuaria, 7 dic., dbo.PA_constante_Upd_MantenimientoCatalogoBCRP) ------
    // «'dbo.PA_…: ' + ERROR_LINE() + ERROR_MESSAGE()»: SQL Server convierte el texto a número y la sentencia falla
    // (probado en SQLEXPRESS). Con un texto fijo es seguro; con una variable de texto depende de su contenido (validar).
    private static readonly HashSet<string> FuncionesNumericas = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "ERROR_LINE", "ERROR_NUMBER", "ERROR_SEVERITY", "ERROR_STATE", "LEN", "DATALENGTH", "CHARINDEX", "PATINDEX",
          "SCOPE_IDENTITY", "YEAR", "MONTH", "DAY", "DATEPART", "DATEDIFF" };
    private static readonly HashSet<string> GlobalesNumericas = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "@@ROWCOUNT", "@@ERROR", "@@TRANCOUNT", "@@IDENTITY", "@@FETCH_STATUS", "@@SPID", "@@NESTLEVEL" };

    // "texto" (seguro que no es un número), "textoVariable" (texto de contenido desconocido), "numero" o "".
    private string ClaseDeValor(ScalarExpression valor)
    {
        valor = SinParentesis(valor);
        var texto = valor as StringLiteral;
        if (texto != null)
        {
            decimal numero;
            // '' y '10' no fallan (SQL Server los suma): no se marcan.
            if (texto.Value.Trim().Length == 0 || decimal.TryParse(texto.Value.Trim(), System.Globalization.NumberStyles.Any,
                    System.Globalization.CultureInfo.InvariantCulture, out numero)) return "";
            return "texto";
        }
        if (valor is IntegerLiteral || valor is NumericLiteral || valor is MoneyLiteral || valor is RealLiteral) return "numero";
        var global = valor as GlobalVariableExpression;
        if (global != null) return GlobalesNumericas.Contains(global.Name) ? "numero" : "";
        var variable = valor as VariableReference;
        if (variable != null)
        {
            var declaracion = Declarada(variable.Name, variable.StartOffset);
            if (declaracion == null || declaracion.EsTabla) return "";
            if (TiposNumero.Contains(declaracion.Familia) || string.Equals(declaracion.Familia, "bit", StringComparison.OrdinalIgnoreCase)) return "numero";
            return TiposTexto.Contains(declaracion.Familia) ? "textoVariable" : "";
        }
        var funcion = valor as FunctionCall;
        if (funcion != null && funcion.CallTarget == null)
        {
            if (FuncionesNumericas.Contains(funcion.FunctionName.Value)) return "numero";
            return string.Equals(funcion.FunctionName.Value, "ERROR_MESSAGE", StringComparison.OrdinalIgnoreCase) ? "texto" : "";
        }
        DataTypeReference tipo = valor is CastCall ? ((CastCall)valor).DataType : valor is ConvertCall ? ((ConvertCall)valor).DataType : null;
        if (tipo != null)
        {
            var convertido = new GenesisDeclaracion();
            TipoDe(tipo, convertido);
            if (TiposNumero.Contains(convertido.Familia)) return "numero";
            return TiposTexto.Contains(convertido.Familia) ? "textoVariable" : "";
        }
        var suma = valor as BinaryExpression;
        if (suma != null && suma.BinaryExpressionType == BinaryExpressionType.Add)
        {
            string primera = ClaseDeValor(suma.FirstExpression), segunda = ClaseDeValor(suma.SecondExpression);
            if (primera == "numero" && segunda == "numero") return "numero";
            if (primera.StartsWith("texto") && segunda.StartsWith("texto"))
                return primera == "texto" || segunda == "texto" ? "texto" : "textoVariable";
        }
        return "";  // mezcla (ya se marcó más adentro) o desconocido
    }

    private void RevisarTextoMasNumero(BinaryExpression suma)
    {
        string primera = ClaseDeValor(suma.FirstExpression), segunda = ClaseDeValor(suma.SecondExpression);
        ScalarExpression texto = null, numero = null;
        string clase = null;
        if (primera.StartsWith("texto") && segunda == "numero") { texto = suma.FirstExpression; numero = suma.SecondExpression; clase = primera; }
        else if (segunda.StartsWith("texto") && primera == "numero") { texto = suma.SecondExpression; numero = suma.FirstExpression; clase = segunda; }
        if (texto == null) return;
        Agregar(clase == "texto" ? "TEXTO_MAS_NUMERO" : "TEXTO_MAS_NUMERO_VALIDAR", suma.StartLine,
                "texto", Texto(SinParentesis(texto)), "numero", Texto(SinParentesis(numero)));
    }

    // --- Dato que se corta al guardarse en una variable más chica (usuaria, 7 dic., dbo.PA_IncidentesBCRP_Ins_Incidente)
    // «cCorreoElec VARCHAR(200) '$.cCorreoElec'» de OPENJSON en @cCorreoResponsable VARCHAR(40): SQL Server lo corta sin
    // error (probado en SQLEXPRESS). Solo con los dos tamaños escritos en el script: otra variable o parámetro, una
    // columna del WITH de OPENJSON o un .value('…', 'VARCHAR(n)') de XML. Validar: no se sabe si el dato real lo supera.
    private static readonly Regex TipoDeTextoEnXml = new Regex(@"^\s*(n?varchar|n?char)\s*\(\s*(\d+|max)\s*\)\s*$", RegexOptions.IgnoreCase);

    private static string NombreDelTipo(GenesisDeclaracion tipo)
    {
        return tipo.Familia.ToUpperInvariant() + "(" + (tipo.Largo == -1 ? "MAX" : tipo.Largo.ToString()) + ")";
    }

    private void RevisarDatoCortado(GenesisDeclaracion destino, ScalarExpression valor, int linea,
                                    Dictionary<string, GenesisDeclaracion> columnasJson, QuerySpecification deConsulta = null)
    {
        if (destino == null || destino.EsTabla || !TiposTexto.Contains(destino.Familia) || destino.Largo <= 0) return;
        var origen = SinFuncionesDeLargo(valor);
        // SET @v = (SELECT col FROM @T WHERE …): el dato es la columna de la variable tabla (usuaria, 7 dic.,
        // dbo.PA_IncidentesBCRP_Sel_TextoPlano: nConsEquivalente VARCHAR(4000) en @cCodigoTipoRol VARCHAR(3)).
        var subconsulta = origen as ScalarSubquery;
        if (subconsulta != null)
        {
            var consulta = subconsulta.QueryExpression as QuerySpecification;
            if (consulta == null || consulta.SelectElements.Count != 1) return;
            var elemento = consulta.SelectElements[0] as SelectScalarExpression;
            if (elemento == null) return;
            origen = SinFuncionesDeLargo(elemento.Expression);
            columnasJson = ColumnasDeOpenJson(consulta);
            deConsulta = consulta;
        }
        GenesisDeclaracion tipoOrigen = null;
        string nombre = null;
        var variable = origen as VariableReference;
        if (variable != null)
        {
            tipoOrigen = Declarada(variable.Name, variable.StartOffset);
            nombre = variable.Name;
            if (tipoOrigen != null && tipoOrigen.EsTabla) tipoOrigen = null;
        }
        var columna = origen as ColumnReferenceExpression;
        if (columna != null && columnasJson != null && columna.MultiPartIdentifier != null
            && columnasJson.TryGetValue(columna.MultiPartIdentifier.Identifiers.Last().Value, out tipoOrigen))
            nombre = string.IsNullOrEmpty(tipoOrigen.Nombre) ? columna.MultiPartIdentifier.Identifiers.Last().Value : tipoOrigen.Nombre;
        else if (columna != null)
        {
            tipoOrigen = ColumnaDeTemporal(deConsulta, columna);
            if (tipoOrigen != null) nombre = tipoOrigen.Nombre;
        }
        var funcion = origen as FunctionCall;
        if (funcion != null && funcion.CallTarget != null && funcion.Parameters.Count == 2
            && string.Equals(funcion.FunctionName.Value, "value", StringComparison.OrdinalIgnoreCase))
        {
            var tipoXml = SinParentesis(funcion.Parameters[1]) as StringLiteral;
            var ruta = SinParentesis(funcion.Parameters[0]) as StringLiteral;
            var partes = tipoXml != null ? TipoDeTextoEnXml.Match(tipoXml.Value) : Match.Empty;
            if (partes.Success)
            {
                tipoOrigen = new GenesisDeclaracion { Familia = partes.Groups[1].Value.ToLowerInvariant() };
                tipoOrigen.Largo = string.Equals(partes.Groups[2].Value, "max", StringComparison.OrdinalIgnoreCase)
                    ? -1 : int.Parse(partes.Groups[2].Value);
                nombre = ruta != null ? "el valor '" + ruta.Value + "' del XML" : "el valor del XML";
            }
        }
        if (tipoOrigen == null || !TiposTexto.Contains(tipoOrigen.Familia)) return;
        if (tipoOrigen.Largo == -1 || tipoOrigen.Largo > destino.Largo)
            Agregar("DATO_CORTADO_EN_VARIABLE", linea, "origen", nombre, "tipoOrigen", NombreDelTipo(tipoOrigen),
                    "variable", destino.Nombre, "tipoVariable", NombreDelTipo(destino), "largo", destino.Largo);
    }

    // Columnas del WITH de un OPENJSON del FROM, con su tipo.
    private static Dictionary<string, GenesisDeclaracion> ColumnasDeOpenJson(QuerySpecification consulta)
    {
        if (consulta.FromClause == null) return null;
        Dictionary<string, GenesisDeclaracion> columnas = null;
        foreach (var json in consulta.FromClause.TableReferences.OfType<OpenJsonTableReference>())
            foreach (var item in json.SchemaDeclarationItems)
            {
                if (item.ColumnDefinition == null || item.ColumnDefinition.ColumnIdentifier == null) continue;
                var tipo = new GenesisDeclaracion();
                TipoDe(item.ColumnDefinition.DataType, tipo);
                if (columnas == null) columnas = new Dictionary<string, GenesisDeclaracion>(StringComparer.OrdinalIgnoreCase);
                columnas[item.ColumnDefinition.ColumnIdentifier.Value] = tipo;
            }
        return columnas;
    }

    // --- Texto más largo que la variable / ISNULL que corta -------------------------------------------
    private void RevisarTextoLargo(GenesisDeclaracion declaracion, ScalarExpression valor, int linea)
    {
        var literal = SinParentesis(valor) as StringLiteral;
        if (declaracion == null || literal == null || !TiposTexto.Contains(declaracion.Familia) || declaracion.Largo <= 0) return;
        if (literal.Value.Length > declaracion.Largo)
            Agregar("TEXTO_MAS_LARGO_QUE_VARIABLE", linea, "variable", declaracion.Nombre, "largo", declaracion.Largo,
                    "texto", literal.Value, "queda", literal.Value.Substring(0, declaracion.Largo));
    }

    // Parámetro de ISNULL/COALESCE: el CASE directo, o el CASE dentro de un agregado (ISNULL(SUM(CASE … END), 0)):
    // si todo da NULL, el valor por defecto lo reemplaza (usuaria, 8 dic., PRB05 PA_PagosSeguros_Ins_PagosSeguros).
    private void MarcarCaseConValorPorDefecto(ScalarExpression parametro)
    {
        var interno = SinParentesis(parametro);
        var agregado = interno as FunctionCall;
        if (agregado != null && agregado.CallTarget == null && agregado.OverClause == null
            && AgregadosConValorPorDefecto.Contains(agregado.FunctionName.Value) && agregado.Parameters.Count == 1)
            interno = SinParentesis(agregado.Parameters[0]);
        if (interno is SearchedCaseExpression || interno is SimpleCaseExpression) casesEnAgregado.Add(interno.StartOffset);
    }

    private static readonly HashSet<string> AgregadosConValorPorDefecto = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "SUM", "AVG", "MAX", "MIN" };

    public override void Visit(FunctionCall funcion)
    {
        string nombre = funcion.FunctionName.Value;
        // MAX(CASE … END) y similares: se marca el CASE para no pedirle ELSE (caso real
        // PA_GDD_CredFallidoComiteDetalle_Sel_FallidosGeneral, usuaria 23 nov.).
        // ISNULL(CASE … END, x): igual que COALESCE, el NULL del CASE se reemplaza (usuaria, 8 dic.).
        if (funcion.CallTarget == null && string.Equals(nombre, "ISNULL", StringComparison.OrdinalIgnoreCase)
            && funcion.Parameters.Count == 2)
            MarcarCaseConValorPorDefecto(funcion.Parameters[0]);
        if (funcion.CallTarget == null && AgregadosQueIgnoranNull.Contains(nombre))
            foreach (var parametro in funcion.Parameters)
            {
                var interno = SinParentesis(parametro);
                if (interno is SearchedCaseExpression || interno is SimpleCaseExpression) casesEnAgregado.Add(interno.StartOffset);
            }
        // ISNULL(columna, ...) fuera de una comparación (en el SELECT, un SET, un IN...): validar si la columna
        // acepta NULL. Las de una comparación se revisan con su condición (RevisarFuncionSobreColumna).
        if (funcion.CallTarget == null && string.Equals(nombre, "ISNULL", StringComparison.OrdinalIgnoreCase)
            && funcion.Parameters.Count == 2 && !isnullRevisados.Contains(funcion.StartOffset))
        {
            var columnaIsnull = SinParentesis(funcion.Parameters[0]) as ColumnReferenceExpression;
            if (columnaIsnull != null) RevisarIsnull(funcion, columnaIsnull, profundidadCondicion > 0 ? "condicion" : "select", "");
        }
        if (funcion.CallTarget == null && string.Equals(nombre, "ISNULL", StringComparison.OrdinalIgnoreCase) && funcion.Parameters.Count == 2)
        {
            var primera = SinParentesis(funcion.Parameters[0]) as VariableReference;
            if (primera != null)
            {
                lecturasNulas.Add(primera.StartOffset);
                var declaracion = Declarada(primera.Name, funcion.StartOffset);
                var literal = SinParentesis(funcion.Parameters[1]) as StringLiteral;
                if (declaracion != null && TiposTexto.Contains(declaracion.Familia) && declaracion.Largo > 0
                    && literal != null && literal.Value.Length > declaracion.Largo)
                    Agregar("ISNULL_TRUNCA", funcion.StartLine, "variable", primera.Name, "largo", declaracion.Largo,
                            "texto", literal.Value, "queda", literal.Value.Substring(0, declaracion.Largo));
            }
        }
        // Función escalar propia (dbo.fn_...) que recibe una columna, dentro de una consulta con FROM: se ejecuta
        // fila por fila. No cuentan los métodos de XML (R.X.value(...)) ni una función que solo recibe variables.
        if (funcion.CallTarget is MultiPartIdentifierCallTarget && !MetodosDeTipos.Contains(nombre)
            && consultasConFrom.Contains(true) && funcion.Parameters.Any(TieneColumna))
        {
            var objetivo = (MultiPartIdentifierCallTarget)funcion.CallTarget;
            string esquema = string.Join(".", objetivo.MultiPartIdentifier.Identifiers.Select(i => i.Value));
            Agregar("FUNCION_ESCALAR_POR_FILA", funcion.StartLine, "funcion", esquema + "." + nombre,
                    "contexto", actualizacionesAbiertas > 0 ? "un UPDATE" : "una consulta");
        }
    }

    // --- Tablas: columna repetida, dos PK, dos IDENTITY, temporal creada dos veces ---------------------
    private void CreaTemporal(SchemaObjectName nombre, int linea)
    {
        string tabla = Nombre(nombre);
        TemporalEnFuncion(tabla, linea);
        if (!tabla.StartsWith("#")) return;
        int primera;
        if (temporales.TryGetValue(tabla, out primera))
            Agregar("TEMPORAL_CREADA_DOS_VECES", linea, "tabla", tabla, "primera", primera);
        else
            temporales[tabla] = linea;
    }

    public override void Visit(CreateTableStatement tabla)
    {
        CreaTemporal(tabla.SchemaObjectName, tabla.StartLine);
        RevisarDefinicion(Nombre(tabla.SchemaObjectName), tabla.Definition);
        AnotarColumnasDeTemporal(Nombre(tabla.SchemaObjectName), tabla.Definition);
    }

    private void RevisarDefinicion(string tabla, TableDefinition definicion)
    {
        if (definicion == null) return;
        var vistas = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        var tipos = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        int primaryKeys = 0, lineaSegundaPk = 0, identidades = 0, lineaSegundaIdentidad = 0;
        var noNulas = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        foreach (var columna in definicion.ColumnDefinitions)
        {
            // NOT NULL, IDENTITY o PRIMARY KEY: la columna nunca tiene NULL.
            bool noNula = columna.IdentityOptions != null || columna.Constraints.Any(r =>
                (r is NullableConstraintDefinition && !((NullableConstraintDefinition)r).Nullable)
                || (r is UniqueConstraintDefinition && ((UniqueConstraintDefinition)r).IsPrimaryKey));
            if (noNula) noNulas[columna.ColumnIdentifier.Value] = columna.StartLine;
            string nombre = columna.ColumnIdentifier.Value;
            int primera;
            if (vistas.TryGetValue(nombre, out primera))
                Agregar("COLUMNA_REPETIDA_EN_TABLA", columna.StartLine, "tabla", tabla, "columna", nombre, "primera", primera);
            else
                vistas[nombre] = columna.StartLine;
            var tipo = new GenesisDeclaracion();
            TipoDe(columna.DataType, tipo);
            tipos[nombre] = tipo.Familia;
            if (columna.IdentityOptions != null && ++identidades == 2) lineaSegundaIdentidad = columna.StartLine;
            foreach (var restriccion in columna.Constraints)
            {
                var unica = restriccion as UniqueConstraintDefinition;
                if (unica != null && unica.IsPrimaryKey && ++primaryKeys == 2) lineaSegundaPk = restriccion.StartLine;
            }
        }
        foreach (var restriccion in definicion.TableConstraints)
        {
            var unica = restriccion as UniqueConstraintDefinition;
            if (unica != null && unica.IsPrimaryKey && ++primaryKeys == 2) lineaSegundaPk = restriccion.StartLine;
            if (unica != null && unica.IsPrimaryKey)
                foreach (var columnaPk in unica.Columns)
                {
                    string nombre = NombreColumna(columnaPk.Column);
                    if (!noNulas.ContainsKey(nombre)) noNulas[nombre] = restriccion.StartLine;
                }
        }
        if (EsTemporal(tabla)) columnasNoNulas[tabla] = noNulas;
        if (EsTemporal(tabla))
        {
            var claves = new List<HashSet<string>>();
            foreach (var columna in definicion.ColumnDefinitions)
                if (columna.Constraints.Any(r => r is UniqueConstraintDefinition))
                    claves.Add(new HashSet<string>(StringComparer.OrdinalIgnoreCase) { columna.ColumnIdentifier.Value });
            foreach (var unica in definicion.TableConstraints.OfType<UniqueConstraintDefinition>())
                claves.Add(new HashSet<string>(unica.Columns.Select(c => NombreColumna(c.Column)), StringComparer.OrdinalIgnoreCase));
            List<HashSet<string>> previas;
            if (clavesUnicas.TryGetValue(tabla, out previas)) previas.AddRange(claves); else clavesUnicas[tabla] = claves;
        }
        if (primaryKeys > 1) Agregar("DOS_PRIMARY_KEY", lineaSegundaPk, "tabla", tabla, "cantidad", primaryKeys);
        if (identidades > 1) Agregar("DOS_IDENTITY", lineaSegundaIdentidad, "tabla", tabla, "cantidad", identidades);
        if (EsTemporal(tabla)) columnasDeTablas[tabla] = tipos;
    }

    // --- Tipos: mal escritos, tamaños fuera de rango, VARCHAR sin tamaño -----------------------------
    private readonly HashSet<int> tiposDeConversion = new HashSet<int>();

    public override void Visit(CastCall llamada) { MarcarConversion(llamada.DataType, llamada.Parameter); }
    // Formato (tercer parámetro) de cada CONVERT, por la posición de su tipo: CONVERT(VARCHAR, fecha, 103).
    private readonly Dictionary<int, int> estilosDeConversion = new Dictionary<int, int>();
    // CAST/CONVERT de un número entero (variable INT/BIGINT/SMALLINT/TINYINT o un entero escrito), por la posición de
    // su tipo -> (lo convertido, su tipo). Un entero no pasa de 20 caracteres: sin tamaño no se corta (usuaria, 23 nov.).
    private readonly Dictionary<int, Tuple<string, string>> conversionesDeEntero = new Dictionary<int, Tuple<string, string>>();
    private static readonly HashSet<string> FamiliasEnteras = new HashSet<string> { "int", "bigint", "smallint", "tinyint" };

    public override void Visit(ConvertCall llamada)
    {
        if (llamada.DataType == null) return;
        MarcarConversion(llamada.DataType, llamada.Parameter);
        // Con formato ya no es «fecha sin formato»: el formato decide el largo (y si está en una variable, no se sabe).
        if (llamada.Style != null) conversionesDeFecha.Remove(llamada.DataType.StartOffset);
        var estilo = llamada.Style as IntegerLiteral;
        int numero;
        if (estilo != null && int.TryParse(estilo.Value, out numero)) estilosDeConversion[llamada.DataType.StartOffset] = numero;
    }
    public override void Visit(TryCastCall llamada) { MarcarConversion(llamada.DataType, llamada.Parameter); }
    public override void Visit(TryConvertCall llamada) { MarcarConversion(llamada.DataType, llamada.Parameter); }

    private void MarcarConversion(DataTypeReference tipo, ScalarExpression convertido)
    {
        if (tipo == null) return;
        tiposDeConversion.Add(tipo.StartOffset);
        var entero = EnteroConvertido(convertido);
        if (entero != null) conversionesDeEntero[tipo.StartOffset] = entero;
        if (EsFechaCorta(convertido)) conversionesDeFecha.Add(tipo.StartOffset);
    }

    // CAST/CONVERT de una fecha a texto sin tamaño ni formato (CONVERT(VARCHAR, CAST(@dFecha AS DATE))), por la posición
    // de su tipo: no se observa (usuaria, 2 dic.). Probado en SQL Server: DATE 10, DATETIME 19, DATETIME2 27, TIME 16
    // caracteres, nunca pasan de 30. DATETIMEOFFSET no entra: llega a 34 y se corta la zona horaria (sigue en alto).
    private readonly HashSet<int> conversionesDeFecha = new HashSet<int>();
    private static readonly HashSet<string> FamiliasFechaCorta = new HashSet<string>
        { "date", "datetime", "smalldatetime", "datetime2", "time" };
    private static readonly HashSet<string> FuncionesFechaCorta = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "GETDATE", "GETUTCDATE", "SYSDATETIME", "SYSUTCDATETIME", "EOMONTH" };

    /// Lo convertido es seguro una fecha que no pasa de 30 caracteres: CAST/CONVERT a un tipo de fecha, una variable
    /// declarada como fecha, GETDATE() y similares. Si no se sabe, false (se queda en alto).
    private bool EsFechaCorta(ScalarExpression expresion)
    {
        while (expresion is ParenthesisExpression) expresion = ((ParenthesisExpression)expresion).Expression;
        // (SELECT CONVERT(DATE, nConsSisValor, 103) FROM dbo.ConstSistema WHERE ...): lo que devuelve la subconsulta.
        var subconsulta = expresion as ScalarSubquery;
        if (subconsulta != null)
        {
            var consulta = subconsulta.QueryExpression as QuerySpecification;
            if (consulta == null || consulta.SelectElements.Count != 1) return false;
            var columna = consulta.SelectElements[0] as SelectScalarExpression;
            return columna != null && EsFechaCorta(columna.Expression);
        }
        DataTypeReference destino = null;
        if (expresion is CastCall) destino = ((CastCall)expresion).DataType;
        else if (expresion is ConvertCall) destino = ((ConvertCall)expresion).DataType;
        else if (expresion is TryCastCall) destino = ((TryCastCall)expresion).DataType;
        else if (expresion is TryConvertCall) destino = ((TryConvertCall)expresion).DataType;
        if (destino != null)
        {
            var sql = destino as SqlDataTypeReference;
            return sql != null && FamiliasFechaCorta.Contains(sql.SqlDataTypeOption.ToString().ToLowerInvariant());
        }
        var funcion = expresion as FunctionCall;
        if (funcion != null) return funcion.CallTarget == null && FuncionesFechaCorta.Contains(funcion.FunctionName.Value);
        var sinParentesis = expresion as ParameterlessCall;
        if (sinParentesis != null) return sinParentesis.ParameterlessCallType == ParameterlessCallType.CurrentTimestamp;
        var variable = expresion as VariableReference;
        if (variable == null) return false;
        var declaracion = Declarada(variable.Name, variable.StartOffset);
        return declaracion != null && FamiliasFechaCorta.Contains(declaracion.Familia);
    }

    /// (texto, tipo) si lo convertido es seguro un número entero; null si no se sabe (se queda en alto).
    private Tuple<string, string> EnteroConvertido(ScalarExpression expresion)
    {
        while (expresion is ParenthesisExpression) expresion = ((ParenthesisExpression)expresion).Expression;
        var signo = expresion as UnaryExpression;
        if (signo != null && signo.UnaryExpressionType == UnaryExpressionType.Negative)
            expresion = signo.Expression;
        var literal = expresion as IntegerLiteral;
        if (literal != null) return Tuple.Create(literal.Value, "INT");
        var variable = expresion as VariableReference;
        if (variable == null) return null;
        var declaracion = Declarada(variable.Name, variable.StartOffset);
        if (declaracion == null || !FamiliasEnteras.Contains(declaracion.Familia)) return null;
        return Tuple.Create(variable.Name, declaracion.Familia.ToUpperInvariant());
    }

    public override void Visit(UserDataTypeReference tipo)
    {
        // Un tipo de una sola parte que SQL Server no conoce (VARCHR, DATTIME); en Python se compara con los
        // tipos de SQL Server para no confundirlo con un tipo propio de la base.
        if (tipo.Name != null && tipo.Name.Identifiers.Count == 1)
            Agregar("TIPO_DESCONOCIDO", tipo.StartLine, "tipoDato", tipo.Name.BaseIdentifier.Value);
    }

    public override void Visit(SqlDataTypeReference tipo)
    {
        var opcion = tipo.SqlDataTypeOption;
        string nombre = opcion.ToString().ToUpperInvariant();
        bool largoVariable = opcion == SqlDataTypeOption.VarChar || opcion == SqlDataTypeOption.NVarChar || opcion == SqlDataTypeOption.VarBinary;
        bool largoFijo = opcion == SqlDataTypeOption.Char || opcion == SqlDataTypeOption.NChar || opcion == SqlDataTypeOption.Binary;
        bool enConversion = tiposDeConversion.Contains(tipo.StartOffset);
        if ((largoVariable || largoFijo) && tipo.Parameters.Count == 0)
        {
            // VARCHAR sin tamaño: 1 carácter al declarar y 30 en CAST/CONVERT. CHAR sin tamaño en una columna o
            // variable suele ser a propósito (1 carácter); en CAST/CONVERT no.
            // Con un formato de fecha (CONVERT(VARCHAR, fecha, 103)) el resultado no pasa de 30 caracteres: se avisa
            // aparte, en nivel bajo (usuaria, 18 nov.). El formato se valida en Python (solo los que son de fecha).
            int estilo;
            Tuple<string, string> entero;
            if ((opcion == SqlDataTypeOption.VarChar || opcion == SqlDataTypeOption.NVarChar) && enConversion
                && conversionesDeEntero.TryGetValue(tipo.StartOffset, out entero))
                Agregar("VARCHAR_SIN_TAMANO_ENTERO", tipo.StartLine, "tipoDato", nombre, "convertido", entero.Item1,
                        "tipoConvertido", entero.Item2, "contexto", "conversion");
            else if (enConversion && estilosDeConversion.TryGetValue(tipo.StartOffset, out estilo))
                Agregar("VARCHAR_SIN_TAMANO_FECHA", tipo.StartLine, "tipoDato", nombre, "estilo", estilo,
                        "largo", 30, "contexto", "conversion");
            else if (enConversion && conversionesDeFecha.Contains(tipo.StartOffset))
                return;  // fecha sin formato: nunca pasa de 30 caracteres (usuaria, 2 dic.)
            else if (largoVariable || enConversion)
                Agregar("VARCHAR_SIN_TAMANO", tipo.StartLine, "tipoDato", nombre, "largo", enConversion ? 30 : 1,
                        "contexto", enConversion ? "conversion" : "declaracion");
            return;
        }
        if (tipo.Parameters.Count == 0 || tipo.Parameters[0] is MaxLiteral) return;
        int primero, segundo = -1;
        if (!int.TryParse(tipo.Parameters[0].Value, out primero)) return;
        if (tipo.Parameters.Count > 1) int.TryParse(tipo.Parameters[1].Value, out segundo);
        if (largoVariable || largoFijo)
        {
            bool unicode = opcion == SqlDataTypeOption.NVarChar || opcion == SqlDataTypeOption.NChar;
            int limite = unicode ? 4000 : 8000;
            if (primero == 0) Agregar("TAMANO_FUERA_DE_RANGO", tipo.StartLine, "tipoDato", nombre, "valor", Texto(tipo), "limite", "mayor que 0", "error", 1001);
            else if (primero > limite) Agregar("TAMANO_FUERA_DE_RANGO", tipo.StartLine, "tipoDato", nombre, "valor", Texto(tipo), "limite", "hasta " + limite + " (o MAX)", "error", unicode ? 2717 : 131);
        }
        else if (opcion == SqlDataTypeOption.Decimal || opcion == SqlDataTypeOption.Numeric)
        {
            if (primero < 1 || primero > 38) Agregar("TAMANO_FUERA_DE_RANGO", tipo.StartLine, "tipoDato", nombre, "valor", Texto(tipo), "limite", "una precisión de 1 a 38", "error", 2717);
            else if (segundo > primero) Agregar("TAMANO_FUERA_DE_RANGO", tipo.StartLine, "tipoDato", nombre, "valor", Texto(tipo), "limite", "una escala que no supere la precisión", "error", 192);
        }
    }

    // --- Consultas -------------------------------------------------------------------------------------
    public override void ExplicitVisit(QuerySpecification consulta)
    {
        var opcionales = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        tablasDelFrom.Push(MapaDelFrom(consulta.FromClause, opcionales));
        opcionalesDelFrom.Push(opcionales);
        consultasConFrom.Push(consulta.FromClause != null);
        consultasEnCurso.Push(consulta);
        MarcarUnionesQueSeSuman(consulta);
        // Una subconsulta dentro de un ON o un WHERE no hereda «estar en una condición»: lo que devuelve su SELECT
        // (SELECT ISNULL(nConsEquivalente, nConsValor) …) no filtra; su propio WHERE vuelve a contar (usuaria, 22 nov.).
        int condicionDeAfuera = profundidadCondicion;
        profundidadCondicion = 0;
        base.ExplicitVisit(consulta);
        profundidadCondicion = condicionDeAfuera;
        consultasEnCurso.Pop();
        consultasConFrom.Pop();
        opcionalesDelFrom.Pop();
        tablasDelFrom.Pop();
    }

    // El objetivo de un UPDATE / DELETE suele ser un alias del FROM (UPDATE C … FROM #CREDITOS C): no se registra como
    // una tabla llamada «C», que taparía a #CREDITOS (usuaria, 22 nov.: «C: NCAPVENCIDO» en ISNULL a validar).
    private static void AgregarObjetivo(TableReference objetivo, Dictionary<string, string> mapa)
    {
        var delObjetivo = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        LlenarMapa(objetivo, delObjetivo);
        foreach (var par in delObjetivo)
            if (!mapa.ContainsKey(par.Key)) mapa[par.Key] = par.Value;
    }

    public override void ExplicitVisit(UpdateSpecification actualizacion)
    {
        var opcionales = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var mapa = MapaDelFrom(actualizacion.FromClause, opcionales);
        if (actualizacion.Target != null) AgregarObjetivo(actualizacion.Target, mapa);
        tablasDelFrom.Push(mapa);
        opcionalesDelFrom.Push(opcionales);
        // El UPDATE recorre las filas que actualiza: una función propia sobre una columna en su SET (o en una
        // subconsulta del SET) se ejecuta una vez por cada fila (pedido de la usuaria, 8 nov.).
        consultasConFrom.Push(true);
        actualizacionesAbiertas++;
        RevisarJoinSinRelacion(actualizacion.FromClause, actualizacion.WhereClause);
        base.ExplicitVisit(actualizacion);
        actualizacionesAbiertas--;
        consultasConFrom.Pop();
        opcionalesDelFrom.Pop();
        tablasDelFrom.Pop();
    }

    public override void ExplicitVisit(DeleteSpecification eliminacion)
    {
        var opcionales = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var mapa = MapaDelFrom(eliminacion.FromClause, opcionales);
        if (eliminacion.Target != null) AgregarObjetivo(eliminacion.Target, mapa);
        tablasDelFrom.Push(mapa);
        opcionalesDelFrom.Push(opcionales);
        consultasConFrom.Push(false);
        RevisarJoinSinRelacion(eliminacion.FromClause, eliminacion.WhereClause);
        base.ExplicitVisit(eliminacion);
        consultasConFrom.Pop();
        opcionalesDelFrom.Pop();
        tablasDelFrom.Pop();
    }

    public override void Visit(QuerySpecification consulta)
    {
        var elementos = consulta.SelectElements;
        var columnasJson = ColumnasDeOpenJson(consulta);
        foreach (var asignacion in elementos.OfType<SelectSetVariable>())
            if (asignacion.AssignmentKind == AssignmentKind.Equals && asignacion.Variable != null)
                RevisarDatoCortado(Declarada(asignacion.Variable.Name, asignacion.StartOffset), asignacion.Expression,
                                   asignacion.StartLine, columnasJson, consulta);
        bool soloAsignaciones = elementos.Count > 0 && elementos.All(e => e is SelectSetVariable);
        bool todoAgregado = elementos.Count > 0 && elementos.All(e => EsElementoAgregado(e));

        // SELECT @x = col FROM T sin WHERE, TOP ni agregado: si trae varias filas, @x queda con cualquiera.
        if (soloAsignaciones && consulta.FromClause != null && consulta.WhereClause == null && consulta.TopRowFilter == null
            && consulta.GroupByClause == null && !todoAgregado && !DeUnaTemporalDeUnaFila(consulta)
            && !DeUnJsonOXmlDeEntrada(consulta))
        {
            var asignaciones = elementos.Cast<SelectSetVariable>().ToList();
            bool acumula = asignaciones.Any(a => a.AssignmentKind != AssignmentKind.Equals
                || Contiene(a.Expression, a.Variable.Name));
            if (!acumula)
                Agregar("ASIGNACION_VARIAS_FILAS", consulta.StartLine, "variable", asignaciones[0].Variable.Name);
        }

        // TOP sin ORDER BY: puede traer una fila distinta en cada ejecución. No si solo verifica que exista algún
        // registro (SELECT TOP 1 @bValid = 1, @cRegla = '13' FROM …): asigna valores fijos, da igual qué fila sea
        // (usuaria, 18 nov.).
        // Igual si el SELECT solo devuelve valores fijos, aunque los convierta: SELECT TOP 1 CAST(3082.00 AS MONEY),
        // '0000000000' FROM #T WHERE … (caso real PA_PagosTramas_Ins, usuaria, 24 nov.).
        bool soloVerificaExistencia = elementos.Count > 0 && elementos.All(EsElementoDeValorFijo);
        // O si la variable que recibe el valor solo se usa en «IS NULL» (usuaria, 2 dic.): igual solo verifica que exista.
        if (!soloVerificaExistencia && consulta.TopRowFilter != null)
        {
            var variables = new List<string>();
            if (elementos.Count > 0 && elementos.All(e => e is SelectSetVariable))
                variables.AddRange(elementos.Cast<SelectSetVariable>().Select(e => e.Variable.Name));
            else
            {
                string receptora;
                if (SoloEsNulo.VariableDeLaSubconsulta.TryGetValue(consulta.StartOffset, out receptora)) variables.Add(receptora);
            }
            soloVerificaExistencia = variables.Count > 0 && variables.All(SoloEsNulo.SoloSePreguntaSiEsNula);
        }
        if (consulta.TopRowFilter != null && consulta.OrderByClause == null && consulta.FromClause != null
            && profundidadExists == 0 && !todoAgregado && !consulta.TopRowFilter.WithTies && !soloVerificaExistencia
            && !TopDeTodasLasFilas(consulta.TopRowFilter) && !FiltraPorColumnaUnica(consulta))
            Agregar("TOP_SIN_ORDER_BY", consulta.TopRowFilter.StartLine, "top", Texto(consulta.TopRowFilter));

        // DISTINCT con JOIN: puede estar ocultando filas repetidas por una condición incompleta.
        if (consulta.UniqueRowFilter == UniqueRowFilter.Distinct && consulta.FromClause != null
            && consulta.FromClause.TableReferences.Any(r => r is QualifiedJoin) && !JoinSoloFiltraLoSeleccionado(consulta))
            Agregar("DISTINCT_CON_JOIN", consulta.StartLine);

        RevisarJoinSinRelacion(consulta.FromClause, consulta.WhereClause);
        RevisarLeftJoinSinUso(consulta);
        RevisarSubconsultasRepetidas(consulta);
    }

    // --- JOIN cuya condición no usa la tabla unida (usuaria, 10 dic., PRB10 PA_BienesServicios_Sel_BienesPorRubro:
    // «INNER JOIN SiniestroDetalle D ON R.nCodigoBien = A.IdProducto»): cruza con todos los registros de D. No se marca
    // si la tabla se relaciona en otro ON o en el WHERE, si alguna columna del ON va sin alias (no se sabe de quién es)
    // ni «ON 1 = 1» (cruce a propósito).
    private void RevisarJoinSinRelacion(FromClause from, WhereClause donde)
    {
        if (from == null) return;
        var joins = new List<QualifiedJoin>();
        foreach (var referencia in from.TableReferences) JuntarJoins(referencia, joins);
        if (joins.Count == 0) return;
        List<GenesisBuscaOrigenes> comparaciones = null;
        foreach (var join in joins)
        {
            var unida = join.SecondTableReference as TableReferenceWithAlias;
            if (unida == null || join.SearchCondition == null || DevuelveUnaFila(unida)) continue;
            string nombre = null, mostrar = null;
            if (unida is NamedTableReference)
            {
                var objeto = ((NamedTableReference)unida).SchemaObject;
                mostrar = Nombre(objeto);
                nombre = objeto.BaseIdentifier.Value;
            }
            else if (unida is VariableTableReference) mostrar = nombre = ((VariableTableReference)unida).Variable.Name;
            else if (!(unida is QueryDerivedTable)) continue;
            if (unida.Alias != null) nombre = unida.Alias.Value;
            if (nombre == null) continue;

            var enElOn = new GenesisBuscaOrigenes();
            join.SearchCondition.Accept(enElOn);
            if (enElOn.Tablas.Count == 0 || enElOn.Tablas.Contains("") || enElOn.Tablas.Contains(nombre)) continue;

            if (comparaciones == null)
            {
                var buscador = new GenesisBuscaComparaciones();
                from.Accept(buscador);
                if (donde != null) donde.Accept(buscador);
                comparaciones = new List<GenesisBuscaOrigenes>();
                foreach (var comparacion in buscador.Encontradas)
                {
                    var origenes = new GenesisBuscaOrigenes();
                    comparacion.Accept(origenes);
                    comparaciones.Add(origenes);
                }
            }
            if (SeRelaciona(nombre, comparaciones)) continue;
            Agregar("JOIN_SIN_RELACION", unida.StartLine, "tabla", mostrar ?? nombre, "alias", nombre,
                    "otra", enElOn.Tablas.First());
        }
    }

    // --- LEFT JOIN cuyas columnas no se usan fuera de su ON (usuaria, 11 dic., PRB11 dbo.pa_RiesgosReporteCifrasBalance
    // L263: «LEFT JOIN #ColocCalifProvProcTotal ccp» en una consulta que solo suma columnas de CC). No aporta datos y, si
    // encuentra varias filas por registro, las repite y los SUM salen mayores. Solo cuando todas las columnas de la
    // consulta llevan alias (una sin alias podría ser de esa tabla) y no hay SELECT *.
    private void RevisarLeftJoinSinUso(QuerySpecification consulta)
    {
        if (consulta.FromClause == null) return;
        var joins = new List<QualifiedJoin>();
        foreach (var referencia in consulta.FromClause.TableReferences) JuntarJoins(referencia, joins);
        foreach (var join in joins)
        {
            if (join.QualifiedJoinType != QualifiedJoinType.LeftOuter || join.SearchCondition == null) continue;
            var unida = join.SecondTableReference as TableReferenceWithAlias;
            if (unida == null) continue;
            string nombre = null, mostrar = null;
            if (unida is NamedTableReference)
            {
                var objeto = ((NamedTableReference)unida).SchemaObject;
                mostrar = Nombre(objeto);
                nombre = objeto.BaseIdentifier.Value;
            }
            else if (unida is VariableTableReference) mostrar = nombre = ((VariableTableReference)unida).Variable.Name;
            else if (!(unida is QueryDerivedTable)) continue;
            if (unida.Alias != null) nombre = unida.Alias.Value;
            if (nombre == null) continue;

            var usos = new GenesisBuscaUsos { Desde = join.SearchCondition.StartOffset,
                                              Hasta = join.SearchCondition.StartOffset + join.SearchCondition.FragmentLength };
            consulta.Accept(usos);
            if (usos.SinAlias || usos.Estrella || usos.Alias.Contains(nombre)) continue;
            Agregar("LEFT_JOIN_SIN_USO", unida.StartLine, "tabla", mostrar != null && unida.Alias != null
                    ? mostrar + " (" + nombre + ")" : mostrar ?? nombre);
        }
    }

    // D.nId = R.nId, nId = R.nId (sin alias, puede ser de D) o las dos con la misma variable (D.nId = @nId AND R.nId = @nId).
    private static bool SeRelaciona(string nombre, List<GenesisBuscaOrigenes> comparaciones)
    {
        if (comparaciones.Any(c => (c.Tablas.Contains(nombre) || c.Tablas.Contains("")) && c.Tablas.Count > 1)) return true;
        var suyas = new HashSet<string>(comparaciones.Where(c => c.Tablas.Contains(nombre)).SelectMany(c => c.Variables),
                                        StringComparer.OrdinalIgnoreCase);
        return comparaciones.Any(c => !c.Tablas.Contains(nombre) && c.Tablas.Count > 0 && c.Variables.Overlaps(suyas));
    }

    // (SELECT TOP 1 …) o (SELECT MAX(x) …) sin GROUP BY: una sola fila, el cruce no repite nada.
    private static bool DevuelveUnaFila(TableReference referencia)
    {
        var derivada = referencia as QueryDerivedTable;
        var consulta = derivada == null ? null : derivada.QueryExpression as QuerySpecification;
        if (consulta == null) return false;
        if (consulta.TopRowFilter != null) return true;
        if (consulta.GroupByClause != null) return false;
        if (consulta.FromClause == null) return true;
        var agregado = new GenesisBuscaAgregado();
        foreach (var elemento in consulta.SelectElements) elemento.Accept(agregado);
        return agregado.Linea > 0;
    }

    private static bool EsElementoAgregado(SelectElement elemento)
    {
        ScalarExpression expresion = null;
        var escalar = elemento as SelectScalarExpression;
        var asignacion = elemento as SelectSetVariable;
        if (escalar != null) expresion = escalar.Expression;
        if (asignacion != null) expresion = asignacion.Expression;
        if (expresion == null) return false;
        // El agregado puede ir dentro de otra función: ISNULL(SUM(x), 0), CAST(COUNT(*) AS INT) (caso real
        // PA_RegistrosSeguros_Ins, usuaria, 24 nov.). Igual devuelve una sola fila. No cuenta uno de una subconsulta.
        var buscador = new GenesisBuscaAgregado();
        expresion.Accept(buscador);
        return buscador.Linea != 0;
    }

    // Subconsultas escalares a la misma tabla con la misma condición: se pueden unir en un APPLY.
    private void RevisarSubconsultasRepetidas(QuerySpecification consulta)
    {
        var candidatas = new List<Tuple<string, QuerySpecification, string, int>>();
        int numero = 0;
        foreach (var elemento in consulta.SelectElements.OfType<SelectScalarExpression>())
        {
            var subconsulta = SinParentesis(elemento.Expression) as ScalarSubquery;
            if (subconsulta == null) continue;
            var interna = subconsulta.QueryExpression as QuerySpecification;
            if (interna == null || interna.FromClause == null || interna.WhereClause == null || interna.SelectElements.Count != 1
                || !(interna.SelectElements[0] is SelectScalarExpression)) continue;
            numero++;
            string clave = Normalizado(interna.TopRowFilter) + "|" + Normalizado(interna.FromClause) + "|"
                + Normalizado(interna.WhereClause) + "|" + Normalizado(interna.GroupByClause) + "|" + Normalizado(interna.OrderByClause);
            string alias = elemento.ColumnName != null ? elemento.ColumnName.Value : "cValor" + numero;
            candidatas.Add(Tuple.Create(clave, interna, alias, subconsulta.StartLine));
        }
        foreach (var grupo in candidatas.GroupBy(c => c.Item1).Where(g => g.Count() > 1))
        {
            var primera = grupo.First().Item2;
            bool siempreUnaFila = grupo.All(c => EsElementoAgregado(c.Item2.SelectElements[0])) && primera.GroupByClause == null;
            string apply = siempreUnaFila ? "CROSS APPLY" : "OUTER APPLY";
            var columnas = grupo.Select(c => Texto(((SelectScalarExpression)c.Item2.SelectElements[0]).Expression) + " AS " + c.Item3);
            string ejemplo = apply + " (SELECT " + (primera.TopRowFilter != null ? Texto(primera.TopRowFilter) + " " : "")
                + string.Join(", ", columnas) + " " + Texto(primera.FromClause) + " " + Texto(primera.WhereClause)
                + (primera.GroupByClause != null ? " " + Texto(primera.GroupByClause) : "")
                + (primera.OrderByClause != null ? " " + Texto(primera.OrderByClause) : "") + ") x";
            string tabla = MapaDelFrom(primera.FromClause).Values.FirstOrDefault() ?? "";
            Agregar("SUBCONSULTAS_A_APPLY", grupo.First().Item4, "tabla", tabla, "cantidad", grupo.Count(),
                    "lineas", grupo.Select(c => c.Item4).ToArray(), "apply", apply, "ejemplo", ejemplo);
        }
    }

    public override void ExplicitVisit(ExistsPredicate existe)
    {
        profundidadExists++;
        base.ExplicitVisit(existe);
        profundidadExists--;
    }

    // UNION con distinta cantidad de columnas (205) y UNION sin ALL.
    public override void Visit(BinaryQueryExpression union)
    {
        var izquierda = PrimeraConsulta(union.FirstQueryExpression);
        var derecha = PrimeraConsulta(union.SecondQueryExpression);
        if (izquierda != null && derecha != null && !izquierda.SelectElements.Any(e => e is SelectStarExpression)
            && !derecha.SelectElements.Any(e => e is SelectStarExpression) && izquierda.SelectElements.Count != derecha.SelectElements.Count)
            Agregar("UNION_COLUMNAS_DISTINTAS", derecha.StartLine, "primera", izquierda.SelectElements.Count,
                    "segunda", derecha.SelectElements.Count, "operacion", union.BinaryQueryExpressionType.ToString().ToUpperInvariant());
        if (union.BinaryQueryExpressionType == BinaryQueryExpressionType.Union && !union.All
            && !unionesNecesarios.Contains(union.StartOffset))
            Agregar(unionesQueSeSuman.Contains(union.StartOffset) ? "UNION_EN_SUMA" : "UNION_SIN_ALL", LineaDelUnion(union));
    }

    // SELECT moneda, SUM(importe) FROM (SELECT … UNION SELECT …) X: el UNION quita las filas iguales antes de sumar; si
    // dos importes coinciden (misma moneda y mismo monto), uno se pierde y el total sale menor (usuaria, 9 dic., PRB06
    // pa_RiesgosAnexo15A L841 y 15B L1114; comprobado en SQL Server: 1500 + 1500 da 1500 con UNION y 3000 con UNION ALL).
    private readonly HashSet<int> unionesQueSeSuman = new HashSet<int>();

    private void MarcarUnionesQueSeSuman(QuerySpecification consulta)
    {
        if (consulta.FromClause == null) return;
        var suma = new GenesisBuscaSuma();
        foreach (var elemento in consulta.SelectElements) elemento.Accept(suma);
        if (!suma.Encontrado) return;
        foreach (var referencia in consulta.FromClause.TableReferences) MarcarUnionesDerivadas(referencia);
    }

    private void MarcarUnionesDerivadas(TableReference referencia)
    {
        var derivada = referencia as QueryDerivedTable;
        if (derivada != null) { MarcarUnionesDe(derivada.QueryExpression); return; }
        var calificado = referencia as QualifiedJoin;
        if (calificado != null) { MarcarUnionesDerivadas(calificado.FirstTableReference); MarcarUnionesDerivadas(calificado.SecondTableReference); return; }
        var sinCalificar = referencia as UnqualifiedJoin;
        if (sinCalificar != null) { MarcarUnionesDerivadas(sinCalificar.FirstTableReference); MarcarUnionesDerivadas(sinCalificar.SecondTableReference); return; }
        var parentesis = referencia as JoinParenthesisTableReference;
        if (parentesis != null) MarcarUnionesDerivadas(parentesis.Join);
    }

    // Solo los UNION de primer nivel de la tabla derivada (no los de una subconsulta más adentro).
    private void MarcarUnionesDe(QueryExpression consulta)
    {
        var parentesis = consulta as QueryParenthesisExpression;
        if (parentesis != null) { MarcarUnionesDe(parentesis.QueryExpression); return; }
        var union = consulta as BinaryQueryExpression;
        if (union == null) return;
        if (union.BinaryQueryExpressionType == BinaryQueryExpressionType.Union && !union.All) unionesQueSeSuman.Add(union.StartOffset);
        MarcarUnionesDe(union.FirstQueryExpression);
        MarcarUnionesDe(union.SecondQueryExpression);
    }

    // CTE con otra cantidad de columnas que su lista (8159) y dos CTE con el mismo nombre (239).
    public override void Visit(WithCtesAndXmlNamespaces conCtes)
    {
        var nombres = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var cte in conCtes.CommonTableExpressions)
        {
            if (!nombres.Add(cte.ExpressionName.Value))
                Agregar("CTE_NOMBRE_REPETIDO", cte.StartLine, "cte", cte.ExpressionName.Value);
            var consulta = PrimeraConsulta(cte.QueryExpression);
            if (cte.Columns.Count > 0 && consulta != null && !consulta.SelectElements.Any(e => e is SelectStarExpression)
                && consulta.SelectElements.Count != cte.Columns.Count)
                Agregar("CTE_COLUMNAS_DISTINTAS", cte.StartLine, "cte", cte.ExpressionName.Value,
                        "columnas", cte.Columns.Count, "consulta", consulta.SelectElements.Count);
        }
    }

    // ORDER BY dentro de una subconsulta, tabla derivada, CTE o vista sin TOP (1033).
    private void RevisarOrdenSinTop(QueryExpression consulta)
    {
        if (consulta == null || consulta.OrderByClause == null || consulta.OffsetClause != null || consulta.ForClause != null) return;
        var especificacion = consulta as QuerySpecification;
        if (especificacion != null && especificacion.TopRowFilter != null) return;
        Agregar("ORDER_BY_EN_SUBCONSULTA", consulta.OrderByClause.StartLine);
    }

    public override void Visit(ScalarSubquery subconsulta) { RevisarOrdenSinTop(subconsulta.QueryExpression); }
    public override void Visit(QueryDerivedTable derivada) { RevisarOrdenSinTop(derivada.QueryExpression); }
    public override void Visit(CommonTableExpression cte) { RevisarOrdenSinTop(cte.QueryExpression); }
    public override void Visit(ViewStatementBody vista) { if (vista.SelectStatement != null) RevisarOrdenSinTop(vista.SelectStatement.QueryExpression); }

    // --- INSERT ------------------------------------------------------------------------------------------
    public override void Visit(InsertSpecification insert)
    {
        string tabla = "";
        var nombrada = insert.Target as NamedTableReference;
        var variable = insert.Target as VariableTableReference;
        if (nombrada != null) tabla = Nombre(nombrada.SchemaObject);
        else if (variable != null) tabla = variable.Variable.Name;
        var select = insert.InsertSource as SelectInsertSource;
        var consulta = select != null ? select.Select : null;

        // Temporal llenada una sola vez con un SELECT de puros agregados sin GROUP BY (SELECT COUNT(…), SUM(…)): tiene
        // exactamente una fila (usuaria, 25 nov., #RECAUDO_TOTAL de PA_PagosSeguros_Ins_PagosSeguros). Otro INSERT a la
        // misma temporal le quita esa certeza.
        if (EsTemporal(tabla))
        {
            int previos;
            insertsEnTemporal.TryGetValue(tabla, out previos);
            insertsEnTemporal[tabla] = previos + 1;
            var deAgregados = consulta as QuerySpecification;
            if (previos == 0 && deAgregados != null && deAgregados.GroupByClause == null
                && deAgregados.SelectElements.Count > 0 && deAgregados.SelectElements.All(e => EsElementoAgregado(e)))
                temporalesDeUnaFila.Add(tabla);
            else
                temporalesDeUnaFila.Remove(tabla);
        }

        // ORDER BY en un INSERT ... SELECT sin TOP: no deja la tabla ordenada. Si la temporal o variable de tabla
        // tiene IDENTITY, el ORDER BY define la numeración y es necesario (usuaria, 22 nov.: #ValoresVivienda en
        // FluGenSol_InsPropuesta_SP, que luego actualiza por nId IN (1, 5, 9...)): no se observa. Si la temporal no
        // se define en el script (la crea quien llama), no se sabe si tiene IDENTITY: se pide validarlo.
        if (consulta != null && consulta.OrderByClause != null && consulta.OffsetClause == null
            && !(EsTemporal(tabla) && TemporalesConIdentity.Contains(tabla)))
        {
            var especificacion = consulta as QuerySpecification;
            if (especificacion == null || especificacion.TopRowFilter == null)
                Agregar("ORDER_BY_EN_INSERT", consulta.OrderByClause.StartLine, "tabla", tabla,
                        "definida", !EsTemporal(tabla) || TemporalesDefinidas.Contains(tabla));
        }

        int columnas = insert.Columns.Count;
        if (EsTemporal(tabla) && columnas > 0 && consulta is QuerySpecification)
        {
            var especificacion = (QuerySpecification)consulta;
            if (especificacion.SelectElements.Count == columnas)
                for (int i = 0; i < columnas; i++)
                    GuardarOrigen(tabla, NombreColumna(insert.Columns[i]), especificacion.SelectElements[i], especificacion.FromClause);
        }
        if (columnas == 0)
        {
            // Sin lista de columnas no se conoce la tabla, pero cada fila del VALUES debe traer la misma cantidad que la
            // primera (usuaria, 9 dic.; SQL Server: error 10709, comprobado en SQLEXPRESS).
            var filas = insert.InsertSource as ValuesInsertSource;
            if (filas != null && filas.RowValues.Count > 1)
            {
                int esperados = filas.RowValues[0].ColumnValues.Count;
                foreach (var fila in filas.RowValues)
                    if (fila.ColumnValues.Count != esperados)
                    {
                        Agregar("VALUES_FILAS_DISTINTAS", fila.StartLine, "tabla", tabla, "esperados", esperados,
                                "valores", fila.ColumnValues.Count);
                        break;
                    }
            }
            return;  // sin lista de columnas, lo demás necesitaría la tabla real
        }
        var valores = insert.InsertSource as ValuesInsertSource;
        if (valores != null)
        {
            foreach (var fila in valores.RowValues)
            {
                if (fila.ColumnValues.Count != columnas)
                {
                    Agregar("INSERT_COLUMNAS_NO_COINCIDEN", fila.StartLine, "tabla", tabla, "columnas", columnas,
                            "valores", fila.ColumnValues.Count, "origen", "VALUES");
                    return;
                }
            }
            return;
        }
        var primera = consulta != null ? PrimeraConsulta(consulta) : null;
        if (primera == null || primera.SelectElements.Any(e => e is SelectStarExpression)) return;
        if (primera.SelectElements.Count != columnas)
            Agregar("INSERT_COLUMNAS_NO_COINCIDEN", primera.StartLine, "tabla", tabla, "columnas", columnas,
                    "valores", primera.SelectElements.Count, "origen", "SELECT");
    }

    public override void Visit(SelectStatement sentencia)
    {
        if (sentencia.Into != null) CreaTemporal(sentencia.Into, sentencia.Into.StartLine);
        var especificacion = sentencia.QueryExpression as QuerySpecification;
        string destino = sentencia.Into != null ? Nombre(sentencia.Into) : null;
        if (destino != null && EsTemporal(destino) && especificacion != null)
            foreach (var elemento in especificacion.SelectElements.OfType<SelectScalarExpression>())
            {
                var columna = SinParentesis(elemento.Expression) as ColumnReferenceExpression;
                string nombre = elemento.ColumnName != null ? elemento.ColumnName.Value : columna != null ? NombreColumna(columna) : null;
                if (nombre != null) GuardarOrigen(destino, nombre, elemento, especificacion.FromClause);
            }
        GuardarSentencia(sentencia, "SELECT");
    }

    // La columna de la temporal se llena directo desde una columna de una tabla física (no de un cálculo, una
    // temporal ni el lado opcional de un OUTER JOIN): para el ISNULL se valida esa columna de origen.
    private void GuardarOrigen(string temporal, string columnaTemporal, SelectElement elemento, FromClause from)
    {
        var escalar = elemento as SelectScalarExpression;
        var columna = escalar != null ? SinParentesis(escalar.Expression) as ColumnReferenceExpression : null;
        Tuple<string, string> origen = null;
        if (columna != null && columna.MultiPartIdentifier != null)
        {
            var opcionales = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var mapa = MapaDelFrom(from, opcionales);
            var partes = columna.MultiPartIdentifier.Identifiers;
            string clave = partes.Count >= 2 ? partes[partes.Count - 2].Value : null;
            string tabla = null;
            if (clave != null) mapa.TryGetValue(clave, out tabla);
            else if (mapa.Values.Distinct(StringComparer.OrdinalIgnoreCase).Count() == 1) { tabla = mapa.Values.First(); clave = mapa.Keys.First(); }
            if (tabla != null && !EsTemporal(tabla) && !EsSubconsulta(tabla) && !opcionales.Contains(clave))
                origen = Tuple.Create(tabla, NombreColumna(columna));
        }
        Dictionary<string, Tuple<string, string>> deLaTabla;
        if (!origenes.TryGetValue(temporal, out deLaTabla))
            origenes[temporal] = deLaTabla = new Dictionary<string, Tuple<string, string>>(StringComparer.OrdinalIgnoreCase);
        Tuple<string, string> anterior;
        // Si dos INSERT llenan la columna desde orígenes distintos, ya no se sabe cuál validar.
        if (deLaTabla.TryGetValue(columnaTemporal, out anterior))
        {
            if (anterior == null || origen == null || !string.Equals(anterior.Item1 + "." + anterior.Item2,
                origen.Item1 + "." + origen.Item2, StringComparison.OrdinalIgnoreCase)) deLaTabla[columnaTemporal] = null;
        }
        else deLaTabla[columnaTemporal] = origen;
    }

    public override void Visit(InsertStatement sentencia)
    {
        GuardarSentencia(sentencia, "INSERT");
        MarcarUnionNecesario(sentencia.InsertSpecification);
    }

    // INSERT INTO #T (a, b) SELECT … UNION SELECT …, con #T que tiene PRIMARY KEY / UNIQUE sobre columnas que el INSERT
    // llena: el UNION quita los repetidos que harían fallar el INSERT; no se observa (usuaria, 8 dic., PRB05).
    private void MarcarUnionNecesario(InsertSpecification insercion)
    {
        var origen = insercion != null ? insercion.InsertSource as SelectInsertSource : null;
        var objetivo = insercion != null ? insercion.Target as NamedTableReference : null;
        string tabla = objetivo != null ? Nombre(objetivo.SchemaObject)
            : (insercion != null && insercion.Target is VariableTableReference ? ((VariableTableReference)insercion.Target).Variable.Name : null);
        List<HashSet<string>> claves;
        if (origen == null || tabla == null || !clavesUnicas.TryGetValue(tabla, out claves) || claves.Count == 0) return;
        var llenadas = new HashSet<string>(insercion.Columns.Select(c => NombreColumna(c)), StringComparer.OrdinalIgnoreCase);
        bool todas = insercion.Columns.Count == 0;  // sin lista: llena todas las columnas
        if (!claves.Any(clave => todas || clave.All(llenadas.Contains))) return;
        MarcarUniones(origen.Select);
    }

    private void MarcarUniones(QueryExpression consulta)
    {
        while (consulta is QueryParenthesisExpression) consulta = ((QueryParenthesisExpression)consulta).QueryExpression;
        var union = consulta as BinaryQueryExpression;
        if (union == null || union.BinaryQueryExpressionType != BinaryQueryExpressionType.Union) return;
        unionesNecesarios.Add(union.StartOffset);
        MarcarUniones(union.FirstQueryExpression);
        MarcarUniones(union.SecondQueryExpression);
    }

    // Línea de la palabra UNION (no la del SELECT que sigue).
    private static int LineaDelUnion(BinaryQueryExpression union)
    {
        var tokens = union.ScriptTokenStream;
        if (tokens != null && union.FirstQueryExpression != null && union.SecondQueryExpression != null)
            for (int i = union.FirstQueryExpression.LastTokenIndex + 1; i < union.SecondQueryExpression.FirstTokenIndex; i++)
                if (tokens[i].TokenType == TSqlTokenType.Union) return tokens[i].Line;
        return union.StartLine;
    }
    public override void Visit(UpdateStatement sentencia) { GuardarSentencia(sentencia, "UPDATE"); }
    public override void Visit(DeleteStatement sentencia) { GuardarSentencia(sentencia, "DELETE"); }

    // Bloques repetidos: la misma instrucción (de cierto tamaño) escrita dos o más veces en el bloque.
    private void GuardarSentencia(TSqlStatement sentencia, string tipo)
    {
        if (CantidadDeFichas(sentencia) < 40) return;
        sentencias.Add(Tuple.Create(Normalizado(sentencia), sentencia.StartLine, tipo));
        if (profundidadCatch > 0) sentenciasEnCatch.Add(sentencia.StartLine);
    }

    // --- 7. Alias repetido en el mismo FROM (1011) o la misma tabla sin alias dos veces (1013) ----------
    public override void Visit(FromClause from)
    {
        var nombres = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase);
        foreach (var referencia in from.TableReferences) RevisarExpuestos(referencia, nombres);
    }

    private void RevisarExpuestos(TableReference referencia, Dictionary<string, bool> nombres)
    {
        var calificado = referencia as QualifiedJoin;
        var sinCalificar = referencia as UnqualifiedJoin;
        var parentesis = referencia as JoinParenthesisTableReference;
        if (calificado != null) { RevisarExpuestos(calificado.FirstTableReference, nombres); RevisarExpuestos(calificado.SecondTableReference, nombres); return; }
        if (sinCalificar != null) { RevisarExpuestos(sinCalificar.FirstTableReference, nombres); RevisarExpuestos(sinCalificar.SecondTableReference, nombres); return; }
        if (parentesis != null) { RevisarExpuestos(parentesis.Join, nombres); return; }

        string expuesto = null;
        bool esAlias = false;
        int linea = referencia.StartLine;
        var conAlias = referencia as TableReferenceWithAlias;
        if (conAlias != null && conAlias.Alias != null)
        {
            expuesto = conAlias.Alias.Value;
            esAlias = true;
            linea = conAlias.Alias.StartLine;
        }
        else if (referencia is NamedTableReference)
        {
            expuesto = Nombre(((NamedTableReference)referencia).SchemaObject);
        }
        else if (referencia is VariableTableReference)
        {
            expuesto = ((VariableTableReference)referencia).Variable.Name;
        }
        if (expuesto == null) return;
        bool primeroEraAlias;
        if (nombres.TryGetValue(expuesto, out primeroEraAlias))
            Agregar("ALIAS_REPETIDO_EN_FROM", linea, "nombre", expuesto, "esAlias", esAlias && primeroEraAlias);
        else
            nombres[expuesto] = esAlias;
    }

    // --- Condiciones (WHERE y ON) ----------------------------------------------------------------------
    public override void ExplicitVisit(WhereClause donde)
    {
        // 147: agregado en el WHERE (fuera de una subconsulta).
        var buscador = new GenesisBuscaAgregado();
        if (donde.SearchCondition != null) donde.SearchCondition.Accept(buscador);
        if (buscador.Linea > 0) Agregar("AGREGADO_EN_WHERE", buscador.Linea);
        RevisarOrEntreColumnas(donde.SearchCondition);
        profundidadCondicion++;
        condicionesActuales.Push(donde.SearchCondition);
        base.ExplicitVisit(donde);
        condicionesActuales.Pop();
        profundidadCondicion--;
    }

    public override void ExplicitVisit(QualifiedJoin union)
    {
        union.FirstTableReference.Accept(this);
        union.SecondTableReference.Accept(this);
        if (union.SearchCondition == null) return;
        profundidadCondicion++;
        condicionesActuales.Push(union.SearchCondition);
        union.SearchCondition.Accept(this);
        condicionesActuales.Pop();
        profundidadCondicion--;
    }

    // Filtros unidos con AND al nivel más alto del WHERE/ON: valen para todas las filas que se leen.
    private static IEnumerable<BooleanExpression> CondicionesConAnd(BooleanExpression condicion)
    {
        var expresion = SinParentesis(condicion);
        var binaria = expresion as BooleanBinaryExpression;
        if (binaria != null && binaria.BinaryExpressionType == BooleanBinaryExpressionType.And)
        {
            foreach (var parte in CondicionesConAnd(binaria.FirstExpression)) yield return parte;
            foreach (var parte in CondicionesConAnd(binaria.SecondExpression)) yield return parte;
        }
        else if (expresion != null) yield return expresion;
    }

    private bool MismaColumna(ScalarExpression expresion, ColumnReferenceExpression columna)
    {
        var otra = SinParentesis(expresion) as ColumnReferenceExpression;
        if (otra == null || otra.MultiPartIdentifier == null || columna.MultiPartIdentifier == null) return false;
        var nombreOtra = otra.MultiPartIdentifier.Identifiers.Last().Value;
        var nombre = columna.MultiPartIdentifier.Identifiers.Last().Value;
        return string.Equals(nombreOtra, nombre, StringComparison.OrdinalIgnoreCase)
            && string.Equals(TablaDe(otra) ?? "", TablaDe(columna) ?? "", StringComparison.OrdinalIgnoreCase);
    }

    // Valor que no es una columna (texto, número, variable, cálculo con ellos): con él se puede buscar en el índice.
    private static bool EsValorDeBusqueda(ScalarExpression expresion)
    {
        var valor = SinParentesis(expresion);
        if (valor is Literal || valor is VariableReference || valor is GlobalVariableExpression) return true;
        var binaria = valor as BinaryExpression;
        if (binaria != null) return EsValorDeBusqueda(binaria.FirstExpression) && EsValorDeBusqueda(binaria.SecondExpression);
        var funcion = valor as FunctionCall;
        if (funcion != null) return funcion.Parameters.All(EsValorDeBusqueda);
        return false;
    }

    // El patrón empieza con algo fijo: 'ABC%' o @cPeriodo + '%' (no '%…', '_…' ni una variable sola, que puede traer %).
    private static bool PatronConInicioFijo(ScalarExpression patron)
    {
        var valor = SinParentesis(patron);
        var binaria = valor as BinaryExpression;
        if (binaria != null && binaria.BinaryExpressionType == BinaryExpressionType.Add)
        {
            var primero = SinParentesis(binaria.FirstExpression);
            while (primero is BinaryExpression && ((BinaryExpression)primero).BinaryExpressionType == BinaryExpressionType.Add)
                primero = SinParentesis(((BinaryExpression)primero).FirstExpression);
            var textoInicial = primero as StringLiteral;
            if (textoInicial != null) return textoInicial.Value.Length > 0 && textoInicial.Value[0] != '%' && textoInicial.Value[0] != '_';
            return primero is VariableReference && EsValorDeBusqueda(binaria);
        }
        var texto = valor as StringLiteral;
        return texto != null && texto.Value.Length > 0 && texto.Value[0] != '%' && texto.Value[0] != '_' && texto.Value[0] != '[';
    }

    // «FROM #T WHERE nId = @i» (una sola tabla), con nId una columna que no se repite en #T: una sola fila.
    private bool FiltraPorColumnaUnica(QuerySpecification consulta)
    {
        if (consulta.WhereClause == null || consulta.WhereClause.SearchCondition == null
            || consulta.FromClause == null || consulta.FromClause.TableReferences.Count != 1) return false;
        string tabla = null, alias = null;
        var nombrada = consulta.FromClause.TableReferences[0] as NamedTableReference;
        if (nombrada != null)
        {
            tabla = Nombre(nombrada.SchemaObject);
            alias = nombrada.Alias != null ? nombrada.Alias.Value : null;
        }
        var variable = consulta.FromClause.TableReferences[0] as VariableTableReference;
        if (variable != null)
        {
            tabla = variable.Variable.Name;
            alias = variable.Alias != null ? variable.Alias.Value : null;
        }
        HashSet<string> unicas;
        if (tabla == null || !ColumnasUnicas.TryGetValue(tabla, out unicas)) return false;
        Func<ScalarExpression, bool> esUnica = expresion =>
        {
            var columna = SinParentesis(expresion) as ColumnReferenceExpression;
            if (columna == null || columna.MultiPartIdentifier == null) return false;
            var partes = columna.MultiPartIdentifier.Identifiers;
            if (!unicas.Contains(partes.Last().Value)) return false;
            if (partes.Count == 1) return true;
            string calificador = partes[partes.Count - 2].Value;
            return string.Equals(calificador, alias ?? tabla, StringComparison.OrdinalIgnoreCase)
                || string.Equals(calificador, tabla, StringComparison.OrdinalIgnoreCase);
        };
        // El otro lado no es una columna de la misma tabla (un valor, una variable o una columna de la consulta de afuera).
        Func<ScalarExpression, bool> deAfuera = expresion =>
        {
            if (EsValorDeBusqueda(expresion)) return true;
            var columna = SinParentesis(expresion) as ColumnReferenceExpression;
            if (columna == null || columna.MultiPartIdentifier == null || columna.MultiPartIdentifier.Identifiers.Count < 2) return false;
            var partes = columna.MultiPartIdentifier.Identifiers;
            string calificador = partes[partes.Count - 2].Value;
            return !string.Equals(calificador, alias ?? tabla, StringComparison.OrdinalIgnoreCase)
                && !string.Equals(calificador, tabla, StringComparison.OrdinalIgnoreCase);
        };
        foreach (var parte in CondicionesConAnd(consulta.WhereClause.SearchCondition))
        {
            var comparacion = parte as BooleanComparisonExpression;
            if (comparacion == null || comparacion.ComparisonType != BooleanComparisonType.Equals) continue;
            if ((esUnica(comparacion.FirstExpression) && deAfuera(comparacion.SecondExpression))
                || (esUnica(comparacion.SecondExpression) && deAfuera(comparacion.FirstExpression)))
                return true;
        }
        return false;
    }

    private bool SeBuscaPorSuInicio(BooleanExpression condicion, ColumnReferenceExpression columna)
    {
        foreach (var parte in CondicionesConAnd(condicion))
        {
            var like = parte as LikePredicate;
            if (like != null && !like.NotDefined && MismaColumna(like.FirstExpression, columna)
                && PatronConInicioFijo(like.SecondExpression))
                return true;
            var comparacion = parte as BooleanComparisonExpression;
            if (comparacion != null && comparacion.ComparisonType != BooleanComparisonType.NotEqualToBrackets
                && comparacion.ComparisonType != BooleanComparisonType.NotEqualToExclamation
                && ((MismaColumna(comparacion.FirstExpression, columna) && EsValorDeBusqueda(comparacion.SecondExpression))
                    || (MismaColumna(comparacion.SecondExpression, columna) && EsValorDeBusqueda(comparacion.FirstExpression))))
                return true;
            var entre = parte as BooleanTernaryExpression;
            if (entre != null && entre.TernaryExpressionType == BooleanTernaryExpressionType.Between
                && MismaColumna(entre.FirstExpression, columna)
                && EsValorDeBusqueda(entre.SecondExpression) && EsValorDeBusqueda(entre.ThirdExpression))
                return true;
        }
        return false;
    }

    private void RevisarOrEntreColumnas(BooleanExpression condicion)
    {
        var o = SinParentesis(condicion) as BooleanBinaryExpression;
        if (o == null || o.BinaryExpressionType != BooleanBinaryExpressionType.Or) return;
        var izquierda = ColumnaComparada(SinParentesis(o.FirstExpression));
        var derecha = ColumnaComparada(SinParentesis(o.SecondExpression));
        if (izquierda != null && derecha != null && !string.Equals(izquierda, derecha, StringComparison.OrdinalIgnoreCase))
            Agregar("OR_ENTRE_COLUMNAS", condicion.StartLine, "primera", izquierda, "segunda", derecha);
    }

    // «col = valor» (valor: literal o variable): devuelve el nombre de la columna; si no, null.
    private static string ColumnaComparada(BooleanExpression expresion)
    {
        var comparacion = expresion as BooleanComparisonExpression;
        if (comparacion == null) return null;
        var columna = SinParentesis(comparacion.FirstExpression) as ColumnReferenceExpression;
        var valor = SinParentesis(comparacion.SecondExpression);
        if (columna == null || !(valor is Literal || valor is VariableReference)) return null;
        return Texto(columna);
    }

    // Variables que el código ya compara con 0 antes de dividir (IF ISNULL(@nTipoCambio, 0) = 0 … no sigue): la división
    // ya está protegida (usuaria, 25 nov., PA_CuentasOrden_Ins_AjusteCapital).
    private readonly HashSet<string> variablesValidadasEnCero = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    private static string VariableComparadaConCero(ScalarExpression lado, ScalarExpression otro)
    {
        var cero = SinParentesis(otro) as Literal;
        decimal valor;
        if (cero == null || cero is StringLiteral
            || !decimal.TryParse(cero.Value, System.Globalization.NumberStyles.Any,
                                 System.Globalization.CultureInfo.InvariantCulture, out valor) || valor != 0) return null;
        var e = SinParentesis(lado);
        var llamada = e as FunctionCall;
        if (llamada != null && string.Equals(llamada.FunctionName.Value, "ISNULL", StringComparison.OrdinalIgnoreCase)
            && llamada.Parameters.Count == 2)
            e = SinParentesis(llamada.Parameters[0]);
        var variable = e as VariableReference;
        return variable != null ? variable.Name : null;
    }

    public override void Visit(BooleanComparisonExpression comparacion)
    {
        var primera = SinParentesis(comparacion.FirstExpression);
        var segunda = SinParentesis(comparacion.SecondExpression);
        var tipo = comparacion.ComparisonType;
        var validada = VariableComparadaConCero(primera, segunda) ?? VariableComparadaConCero(segunda, primera);
        if (validada != null) variablesValidadasEnCero.Add(validada);
        bool igualdad = tipo == BooleanComparisonType.Equals || tipo == BooleanComparisonType.NotEqualToBrackets
            || tipo == BooleanComparisonType.NotEqualToExclamation;

        // = NULL / <> NULL: con ANSI_NULLS (lo normal) nunca es verdadero.
        if (igualdad && (primera is NullLiteral || segunda is NullLiteral))
            Agregar("COMPARACION_CON_NULL", comparacion.StartLine, "comparacion", Texto(comparacion),
                    "negada", tipo != BooleanComparisonType.Equals);

        RevisarConteo(primera, segunda, tipo, comparacion);
        RevisarConteo(segunda, primera, Espejo(tipo), comparacion);

        if (profundidadCondicion == 0) return;
        RevisarFuncionSobreColumna(primera, segunda, tipo, comparacion);
        RevisarFuncionSobreColumna(segunda, primera, Espejo(tipo), comparacion);
        RevisarConversion(primera, segunda, comparacion);
        RevisarConversion(segunda, primera, comparacion);
    }

    private static BooleanComparisonType Espejo(BooleanComparisonType tipo)
    {
        switch (tipo)
        {
            case BooleanComparisonType.GreaterThan: return BooleanComparisonType.LessThan;
            case BooleanComparisonType.LessThan: return BooleanComparisonType.GreaterThan;
            case BooleanComparisonType.GreaterThanOrEqualTo: return BooleanComparisonType.LessThanOrEqualTo;
            case BooleanComparisonType.LessThanOrEqualTo: return BooleanComparisonType.GreaterThanOrEqualTo;
            default: return tipo;
        }
    }

    // (SELECT COUNT(*) ...) > 0  ->  EXISTS (...); = 0  ->  NOT EXISTS (...).
    private void RevisarConteo(ScalarExpression lado, ScalarExpression otro, BooleanComparisonType tipo, TSqlFragment comparacion)
    {
        var subconsulta = lado as ScalarSubquery;
        var numero = otro as IntegerLiteral;
        if (subconsulta == null || numero == null) return;
        var consulta = subconsulta.QueryExpression as QuerySpecification;
        if (consulta == null || consulta.GroupByClause != null || consulta.SelectElements.Count != 1) return;
        var elemento = consulta.SelectElements[0] as SelectScalarExpression;
        var funcion = elemento != null ? SinParentesis(elemento.Expression) as FunctionCall : null;
        if (funcion == null || funcion.CallTarget != null
            || !(string.Equals(funcion.FunctionName.Value, "COUNT", StringComparison.OrdinalIgnoreCase)
                 || string.Equals(funcion.FunctionName.Value, "COUNT_BIG", StringComparison.OrdinalIgnoreCase))) return;
        string valor = numero.Value;
        bool existe = (valor == "0" && (tipo == BooleanComparisonType.GreaterThan || tipo == BooleanComparisonType.NotEqualToBrackets
                        || tipo == BooleanComparisonType.NotEqualToExclamation))
                      || (valor == "1" && tipo == BooleanComparisonType.GreaterThanOrEqualTo);
        bool noExiste = (valor == "0" && tipo == BooleanComparisonType.Equals) || (valor == "1" && tipo == BooleanComparisonType.LessThan);
        if (existe || noExiste)
            Agregar("COUNT_EN_LUGAR_DE_EXISTS", comparacion.StartLine, "comparacion", Texto(comparacion),
                    "propuesta", noExiste ? "NOT EXISTS" : "EXISTS");
    }

    private static string Operador(BooleanComparisonType tipo)
    {
        switch (tipo)
        {
            case BooleanComparisonType.Equals: return "=";
            case BooleanComparisonType.GreaterThan: return ">";
            case BooleanComparisonType.LessThan: return "<";
            case BooleanComparisonType.GreaterThanOrEqualTo: return ">=";
            case BooleanComparisonType.LessThanOrEqualTo: return "<=";
            default: return "<>";
        }
    }

    // `lado` tiene la función; `otro` es lo que se compara; `tipo`, el operador visto desde `lado`.
    private void RevisarFuncionSobreColumna(ScalarExpression lado, ScalarExpression otro, BooleanComparisonType tipo,
                                            TSqlFragment comparacion)
    {
        // Fecha convertida a texto en el filtro (LEFT(CONVERT(VARCHAR(8), dFecha, 112), 6) = @cAnio + @cMes): se filtra
        // por un rango de fechas (usuaria, 11 dic., PRB11). ScriptDom lee LEFT/RIGHT aparte (LeftFunctionCall).
        string grano;
        var fecha = FechaComoTexto(lado, out grano);
        if (fecha != null)
        {
            if (NoEsFisica(TablaDe(fecha)) || EsDeLaConsultaExterna(fecha)) return;
            Agregar("FUNCION_SOBRE_COLUMNA", comparacion.StartLine, "funcion", "FECHA_TEXTO", "columna", Texto(fecha),
                    "expresion", Texto(lado), "comparacion", Texto(comparacion), "ejemplo", "", "grano", grano);
            return;
        }
        string funcion = null;
        ColumnReferenceExpression columna = null;
        var llamada = lado as FunctionCall;
        if (llamada != null && llamada.CallTarget == null && FuncionesSobreColumna.Contains(llamada.FunctionName.Value))
        {
            funcion = llamada.FunctionName.Value.ToUpperInvariant();
            columna = llamada.Parameters.Select(p => SinParentesis(p) as ColumnReferenceExpression).FirstOrDefault(c => c != null);
            // YEAR(CAST(dFecha AS DATE)): la columna está dentro de otra función (no en un ISNULL, que se revisa aparte).
            if (columna == null && funcion != "ISNULL")
                columna = llamada.Parameters.Select(p => ColumnaDentro(p)).FirstOrDefault(c => c != null);
        }
        var cast = lado as CastCall;
        var convert = lado as ConvertCall;
        if (cast != null) { funcion = "CAST"; columna = ColumnaDentro(cast.Parameter); }
        if (convert != null) { funcion = "CONVERT"; columna = ColumnaDentro(convert.Parameter); }
        if (funcion == null || columna == null) return;
        // CAST(dFecha AS DATE) / CONVERT(DATE, dFecha) sobre una columna de fecha y hora: SQL Server sí usa el índice
        // (comprobado en SQL Server, 18 nov.: Index Seek y las mismas filas leídas que sin la función, también en un
        // JOIN). No se marca. CONVERT(DATE, LEFT(cMovNro, 8)) sí: ahí la columna está dentro de otra función.
        if (ConvierteColumnaFechaADate(cast != null ? cast.Parameter : convert != null ? convert.Parameter : null,
                                       cast != null ? cast.DataType : convert != null ? convert.DataType : null))
            return;
        // ISNULL(col, r) op v: sin la función queda «(col op v OR col IS NULL)» si r es el mismo valor, o
        // «(col op v OR (col IS NULL AND r op v))» en general; así no se pierden las filas con NULL.
        string ejemplo = "";
        if (funcion == "ISNULL" && llamada.Parameters.Count == 2)
        {
            string col = Texto(columna), op = Operador(tipo), valor = Texto(otro), reemplazo = Texto(llamada.Parameters[1]);
            ejemplo = reemplazo == valor && op == "="
                ? "(" + col + " = " + valor + " OR " + col + " IS NULL)"
                : "(" + col + " " + op + " " + valor + " OR (" + col + " IS NULL AND " + reemplazo + " " + op + " " + valor + "))";
        }
        if (funcion == "ISNULL")
        {
            // Primero se valida si la columna acepta NULL (con la consulta); si no se puede saber de qué tabla
            // física es, queda como función sobre la columna.
            isnullRevisados.Add(llamada.StartOffset);
            if (RevisarIsnull(llamada, columna, "condicion", ejemplo)) return;
        }
        if (NoEsFisica(TablaDe(columna))) return;
        if (EsDeLaConsultaExterna(columna)) return;
        Agregar("FUNCION_SOBRE_COLUMNA", comparacion.StartLine, "funcion", funcion, "columna", Texto(columna),
                "expresion", Texto(lado), "comparacion", Texto(comparacion), "ejemplo", ejemplo);
    }

    // Columna de fecha pasada a texto para compararla: CONVERT(VARCHAR(8), dFecha, 112), LEFT/RIGHT/SUBSTRING de eso,
    // CAST(dFecha AS VARCHAR) o FORMAT(dFecha, 'yyyyMM'). Es fecha si el CONVERT trae estilo de fecha o la columna
    // empieza con d (dFecha). `grano`: «mes» (6 caracteres del estilo 112), «anio» (4), «dia» (todo el 112) o «".
    private static readonly HashSet<string> TiposDeTextoParaFecha = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "VARCHAR", "CHAR", "NVARCHAR", "NCHAR" };

    private static ColumnReferenceExpression FechaComoTexto(ScalarExpression expresion, out string grano)
    {
        grano = "";
        var e = SinParentesis(expresion);
        int? largo = null;
        ScalarExpression interior = null;
        var izquierda = e as LeftFunctionCall;
        if (izquierda != null && izquierda.Parameters.Count == 2) { interior = izquierda.Parameters[0]; largo = Entero(izquierda.Parameters[1]); }
        var derecha = e as RightFunctionCall;
        if (derecha != null && derecha.Parameters.Count == 2) interior = derecha.Parameters[0];
        var llamada = e as FunctionCall;
        if (llamada != null && llamada.CallTarget == null && llamada.Parameters.Count == 3
            && string.Equals(llamada.FunctionName.Value, "SUBSTRING", StringComparison.OrdinalIgnoreCase))
        {
            interior = llamada.Parameters[0];
            if (Entero(llamada.Parameters[1]) == 1) largo = Entero(llamada.Parameters[2]);
        }
        if (interior != null)
        {
            string interno;
            var columnaInterior = FechaComoTexto(interior, out interno);
            if (columnaInterior == null) return null;
            grano = interno == "dia" && largo == 6 ? "mes" : interno == "dia" && largo == 4 ? "anio" : "";
            return columnaInterior;
        }
        if (llamada != null && llamada.CallTarget == null && llamada.Parameters.Count >= 2
            && string.Equals(llamada.FunctionName.Value, "FORMAT", StringComparison.OrdinalIgnoreCase))
        {
            var col = SinParentesis(llamada.Parameters[0]) as ColumnReferenceExpression;
            return col != null && EsNombreDeFecha(col) ? col : null;
        }
        var convert = e as ConvertCall;
        if (convert != null && EsTipoTexto(convert.DataType))
        {
            var col = SinParentesis(convert.Parameter) as ColumnReferenceExpression;
            if (col == null || (convert.Style == null && !EsNombreDeFecha(col))) return null;
            int? estilo = convert.Style != null ? Entero(convert.Style) : null;
            if (convert.Style != null && (estilo == null || !EstilosDeFecha.Contains(estilo.Value))) return null;
            // Los estilos 0-2, 126, 128 y 129 también son de números (CONVERT(VARCHAR, nMonto, 1)): ahí la columna tiene
            // que llamarse como fecha (dFecha).
            if (estilo != null && !EstilosSoloDeFecha.Contains(estilo.Value) && !EsNombreDeFecha(col)) return null;
            if (estilo == 112 || estilo == 12) grano = "dia";
            return col;
        }
        var cast = e as CastCall;
        if (cast != null && EsTipoTexto(cast.DataType))
        {
            var col = SinParentesis(cast.Parameter) as ColumnReferenceExpression;
            return col != null && EsNombreDeFecha(col) ? col : null;
        }
        return null;
    }

    // Estilos de CONVERT para fechas (0-14, 20-25, 100-114, 120-131): con otro estilo (CONVERT(VARCHAR, nMonto, 1)) no es fecha.
    private static readonly HashSet<int> EstilosDeFecha = new HashSet<int>(
        Enumerable.Range(0, 15).Concat(Enumerable.Range(20, 6)).Concat(Enumerable.Range(100, 15)).Concat(Enumerable.Range(120, 12)));

    private static readonly HashSet<int> EstilosSoloDeFecha = new HashSet<int>(
        Enumerable.Range(3, 12).Concat(Enumerable.Range(20, 6)).Concat(Enumerable.Range(100, 15))
            .Concat(new[] { 120, 121, 122, 123, 124, 125, 127, 130, 131 }));

    private static bool EsTipoTexto(DataTypeReference tipo)
    {
        var sql = tipo as SqlDataTypeReference;
        return sql != null && TiposDeTextoParaFecha.Contains(sql.SqlDataTypeOption.ToString());
    }

    private static bool EsNombreDeFecha(ColumnReferenceExpression columna)
    {
        var partes = columna.MultiPartIdentifier == null ? null : columna.MultiPartIdentifier.Identifiers;
        string nombre = partes == null || partes.Count == 0 ? "" : partes[partes.Count - 1].Value;
        return Regex.IsMatch(nombre, "^d[A-Z]") || Regex.IsMatch(nombre, "fecha", RegexOptions.IgnoreCase);
    }

    private static int? Entero(ScalarExpression valor)
    {
        var literal = SinParentesis(valor) as IntegerLiteral;
        int numero;
        return literal != null && int.TryParse(literal.Value, out numero) ? numero : (int?)null;
    }

    // ISNULL sobre una columna: si es de una tabla física (o de una temporal que se llena desde una), se pide
    // validar si acepta NULL con una consulta; si es de una temporal definida NOT NULL, ya se sabe que sobra.
    // No se marca la columna del lado opcional de un OUTER JOIN: ahí el NULL llega aunque la tabla no lo tenga.
    private bool RevisarIsnull(FunctionCall isnull, ColumnReferenceExpression columna, string contexto, string ejemplo)
    {
        bool opcional;
        string tabla = TablaDe(columna, out opcional);
        if (tabla == null || opcional || EsSubconsulta(tabla)) return false;
        // Columna de una CTE: no es una tabla física y su valor puede venir de una variable que sí llega en NULL
        // (usuaria, 18 nov.: ISNULL(MP.cCopiaDestinatarios, '') con cCopiaDestinatarios = @cCopiaDestinatarios).
        if (NombresCte.Contains(tabla)) return false;
        string nombre = NombreColumna(columna);
        string tipo = contexto == "condicion" ? "ISNULL_EN_CONDICION" : "ISNULL_VALIDAR_NULOS";
        if (!EsTemporal(tabla))
        {
            Agregar(tipo, isnull.StartLine, "tabla", tabla, "columna", nombre, "expresion", Texto(isnull), "ejemplo", ejemplo);
            return true;
        }
        Dictionary<string, int> noNulas;
        int lineaDefinicion;
        if (columnasNoNulas.TryGetValue(tabla, out noNulas) && noNulas.TryGetValue(nombre, out lineaDefinicion))
        {
            Agregar("ISNULL_EN_COLUMNA_NOT_NULL", isnull.StartLine, "tabla", tabla, "columna", nombre,
                    "expresion", Texto(isnull), "definicion", lineaDefinicion, "contexto", contexto);
            return true;
        }
        Dictionary<string, Tuple<string, string>> deLaTabla;
        Tuple<string, string> origen;
        if (origenes.TryGetValue(tabla, out deLaTabla) && deLaTabla.TryGetValue(nombre, out origen) && origen != null)
        {
            Agregar(tipo, isnull.StartLine, "tabla", origen.Item1, "columna", origen.Item2, "expresion", Texto(isnull),
                    "ejemplo", ejemplo, "temporal", tabla, "columnaTemporal", nombre);
            return true;
        }
        return false;
    }

    // Conversión implícita previsible: la columna de texto se convierte para compararla con un número o con
    // un NVARCHAR, y entonces no se puede usar su índice.
    private void RevisarConversion(ScalarExpression ladoColumna, ScalarExpression otro, TSqlFragment comparacion)
    {
        var columna = ladoColumna as ColumnReferenceExpression;
        if (columna == null) return;
        bool _opcional;
        // Columna sin alias en un FROM de una sola tabla (WHERE cNumGarant = …): también se sabe su tabla (22 nov.).
        string tabla = TablaDe(columna, out _opcional);
        string nombre = NombreColumna(columna);
        string familia = null;
        Dictionary<string, string> tipos = null;
        // El tipo exacto solo se conoce en las temporales del script; en una tabla real el prefijo c dice que es
        // texto, pero no si es VARCHAR o NVARCHAR: ahí solo se observa la comparación con un número.
        bool tipoConocido = tabla != null && columnasDeTablas.TryGetValue(tabla, out tipos);
        if (tipoConocido) tipos.TryGetValue(nombre, out familia);
        else if (!EsTemporal(tabla) && Regex.IsMatch(nombre, "^c[A-Z]")) familia = "texto";
        if (familia != "varchar" && familia != "char" && familia != "texto") return;

        string otroTipo = null;
        var variable = otro as VariableReference;
        var literal = otro as StringLiteral;
        if (otro is IntegerLiteral || otro is NumericLiteral) otroTipo = "número";
        else if (literal != null && literal.IsNational && familia != "texto") otroTipo = "NVARCHAR";
        else if (variable != null)
        {
            var declaracion = Declarada(variable.Name, variable.StartOffset);
            if (declaracion != null && TiposNumero.Contains(declaracion.Familia)) otroTipo = declaracion.Familia.ToUpperInvariant();
            else if (declaracion != null && familia != "texto" && (declaracion.Familia == "nvarchar" || declaracion.Familia == "nchar"))
                otroTipo = declaracion.Familia.ToUpperInvariant();
        }
        // Tipo leído del CREATE TABLE de la temporal: se afirma. Solo por el prefijo c (tabla física): no se sabe si de
        // verdad es texto (en el mismo PA, #BienesAsegurados define cNumGarant BIGINT), así que se pide validar el tipo
        // con una consulta (usuaria, 22 nov.: «si no sabemos, se recomienda validar, no de frente cambiar»).
        if (otroTipo != null)
            Agregar(familia == "texto" ? "CONVERSION_PREVISIBLE_VALIDAR" : "CONVERSION_PREVISIBLE", comparacion.StartLine,
                    "columna", Texto(columna), "otro", Texto(otro), "tipoDato", otroTipo,
                    "tabla", tabla ?? "", "nombreColumna", nombre);
    }

    public override void Visit(InPredicate predicado)
    {
        // STRING_SPLIT nunca devuelve NULL (con NULL no devuelve filas): ahí NOT IN no tiene el riesgo del NULL
        // (usuaria, 7 dic.: FluCredAprb_InsDatos_SP).
        if (predicado.NotDefined && predicado.Subquery != null && !SoloDeStringSplit(predicado.Subquery.QueryExpression))
            Agregar("NOT_IN_SUBCONSULTA", predicado.StartLine, "expresion", Texto(predicado.Expression));
    }

    private static bool SoloDeStringSplit(QueryExpression consulta)
    {
        while (consulta is QueryParenthesisExpression) consulta = ((QueryParenthesisExpression)consulta).QueryExpression;
        var especificacion = consulta as QuerySpecification;
        if (especificacion == null || especificacion.FromClause == null
            || especificacion.FromClause.TableReferences.Count != 1) return false;
        var funcion = especificacion.FromClause.TableReferences[0] as GlobalFunctionTableReference;
        return funcion != null && string.Equals(funcion.Name.Value, "STRING_SPLIT", StringComparison.OrdinalIgnoreCase);
    }

    public override void Visit(LikePredicate predicado)
    {
        var columna = SinParentesis(predicado.FirstExpression) as ColumnReferenceExpression;
        var patron = SinParentesis(predicado.SecondExpression) as StringLiteral;
        // Solo en un filtro (WHERE u ON): en el SELECT (CASE WHEN cMovDesc LIKE '%covid%') no hay índice que perder
        // (usuaria, 25 nov.).
        // Si en el mismo filtro (con AND) la columna ya se busca por su inicio (M.cMovNro LIKE @cPeriodo + '%', =, >=,
        // BETWEEN), SQL Server usa el índice con ese filtro y el '%…' solo revisa esas filas: no se recorre toda la tabla
        // (usuaria, 7 dic., CONTABILIDAD.PA_AsientoDNHistorico_Sel_LibroCajaMovimientoEfectivo; probado: 52 lecturas
        // contra 1094 sin el periodo).
        if (columna != null && patron != null && patron.Value.StartsWith("%") && profundidadCondicion > 0
            && !NoEsFisica(TablaDe(columna))
            && !(condicionesActuales.Count > 0 && SeBuscaPorSuInicio(condicionesActuales.Peek(), columna)))
            Agregar("LIKE_COMODIN_INICIO", predicado.StartLine, "columna", Texto(columna), "patron", patron.Value);
        // LEFT(M.cMovNro, 8) LIKE @cAnio + @cMes + '%': igual a M.cMovNro LIKE ..., que sí usa el índice.
        // ScriptDom lee LEFT(...) como LeftFunctionCall (LEFT también es palabra reservada: LEFT JOIN).
        var izquierda = SinParentesis(predicado.FirstExpression) as LeftFunctionCall;
        if (izquierda != null && izquierda.Parameters.Count == 2)
        {
            var col = SinParentesis(izquierda.Parameters[0]) as ColumnReferenceExpression;
            if (col != null && !NoEsFisica(TablaDe(col)))
                Agregar("FUNCION_SOBRE_COLUMNA", predicado.StartLine, "funcion", "LEFT", "columna", Texto(col),
                        "expresion", Texto(izquierda), "comparacion", Texto(predicado),
                        "ejemplo", Texto(col) + " LIKE " + Texto(predicado.SecondExpression));
        }
    }

    // BETWEEN con una fecha sin hora sobre un DATETIME: se pierde el último día después de las 00:00.
    public override void Visit(BooleanTernaryExpression rango)
    {
        if (rango.TernaryExpressionType != BooleanTernaryExpressionType.Between) return;
        string familia = null;
        bool porValidar = false;
        var variable = SinParentesis(rango.FirstExpression) as VariableReference;
        var columna = SinParentesis(rango.FirstExpression) as ColumnReferenceExpression;
        if (variable != null)
        {
            var declaracion = Declarada(variable.Name, variable.StartOffset);
            if (declaracion != null) familia = declaracion.Familia;
        }
        else if (columna != null)
        {
            Dictionary<string, string> tipos;
            string tabla = TablaDe(columna);
            if (tabla != null && columnasDeTablas.TryGetValue(tabla, out tipos)) tipos.TryGetValue(NombreColumna(columna), out familia);
            if (familia == null)
            {
                bool hayOtras;
                if (tabla == null) familia = TipoEnTemporalesDelFrom(columna, out hayOtras); else hayOtras = NoEsFisica(tabla);
                porValidar = familia == null && !hayOtras && tablasDelFrom.Count > 0;
            }
        }
        var fin = SinParentesis(rango.ThirdExpression);
        if (familia != null ? !TiposFecha.Contains(familia) : !porValidar) return;
        if (!EsFechaSinHora(fin, 0)) return;
        if (porValidar && !PuedeGuardarHora(NombreColumna(columna), EsDeTipoFecha(fin))) return;
        Agregar(porValidar ? "BETWEEN_FECHA_VALIDAR" : "BETWEEN_FECHA_SIN_HORA", rango.StartLine,
                "expresion", Texto(rango.FirstExpression), "hasta", Texto(fin));
    }

    // Columna sin alias con varias tablas en el FROM: si una temporal creada aquí la tiene, ese es su tipo. «hayOtras»: hay
    // una subconsulta, una CTE o una temporal cuyas columnas no se conocen, o el alias no está en el FROM (no se opina).
    private string TipoEnTemporalesDelFrom(ColumnReferenceExpression columna, out bool hayOtras)
    {
        hayOtras = true;
        if (tablasDelFrom.Count == 0 || columna.MultiPartIdentifier == null || columna.MultiPartIdentifier.Identifiers.Count > 1) return null;
        hayOtras = tablasDelFrom.Peek().Count == 0;
        foreach (var tabla in tablasDelFrom.Peek().Values)
        {
            Dictionary<string, string> tipos;
            string tipo;
            if (tabla != null && columnasDeTablas.TryGetValue(tabla, out tipos)) { if (tipos.TryGetValue(NombreColumna(columna), out tipo)) return tipo; }
            else if (tabla == null || NoEsFisica(tabla)) hayOtras = true;
        }
        return null;
    }

    private GenesisValoresDeVariables valoresDeVariables = new GenesisValoresDeVariables();
    private static readonly Regex NombreDeFecha = new Regex(@"^dt?\p{Lu}|fec|date", RegexOptions.None);
    private static readonly Regex NombreDeTextoONumero = new Regex(@"^[cn](\p{Lu}|fec)");
    private static readonly Regex FechaDeNacimiento = new Regex(@"nacim|fecnac|cumple", RegexOptions.IgnoreCase);

    // cFecha y nFecha (texto o número AAAAMMDD) no guardan hora; una fecha de nacimiento tampoco. Si el límite es un texto
    // ('20261031'), la columna debe llamarse como una fecha: cPeriodo o Codigo BETWEEN '20260101' AND … no son fechas.
    private static bool PuedeGuardarHora(string columna, bool limiteDeTipoFecha)
    {
        if (NombreDeTextoONumero.IsMatch(columna) || FechaDeNacimiento.IsMatch(columna)) return false;
        return limiteDeTipoFecha || NombreDeFecha.IsMatch(columna) || columna.StartsWith("fec", StringComparison.OrdinalIgnoreCase);
    }

    // El límite es de un tipo de fecha (y no un texto): la columna comparada es una fecha.
    private bool EsDeTipoFecha(ScalarExpression expresion)
    {
        var e = SinParentesis(expresion);
        var variable = e as VariableReference;
        if (variable != null)
        {
            var declaracion = Declarada(variable.Name, variable.StartOffset);
            return declaracion != null && (declaracion.Familia == "date" || TiposFecha.Contains(declaracion.Familia));
        }
        var destino = DestinoDeConversion(e);
        if (destino != null) return !TiposTexto.Contains(destino.SqlDataTypeOption.ToString().ToLowerInvariant());
        return !(e is StringLiteral);
    }

    private static SqlDataTypeReference DestinoDeConversion(ScalarExpression e)
    {
        if (e is CastCall) return ((CastCall)e).DataType as SqlDataTypeReference;
        if (e is ConvertCall) return ((ConvertCall)e).DataType as SqlDataTypeReference;
        if (e is TryCastCall) return ((TryCastCall)e).DataType as SqlDataTypeReference;
        if (e is TryConvertCall) return ((TryConvertCall)e).DataType as SqlDataTypeReference;
        return null;
    }

    private static ScalarExpression LoConvertido(ScalarExpression e)
    {
        if (e is CastCall) return ((CastCall)e).Parameter;
        if (e is ConvertCall) return ((ConvertCall)e).Parameter;
        if (e is TryCastCall) return ((TryCastCall)e).Parameter;
        return ((TryConvertCall)e).Parameter;
    }

    /// El valor es seguro una fecha a las 00:00 que no se adelantó un día: '20261031', una variable DATE, CAST(x AS DATE),
    /// EOMONTH(x), DATEADD(MONTH, 1, @dDate)… DATEADD(DAY, 1, @dFin) no: ya incluye el último día completo.
    private bool EsFechaSinHora(ScalarExpression expresion, int nivel)
    {
        var e = SinParentesis(expresion);
        if (e == null || nivel > 5) return false;
        var literal = e as StringLiteral;
        if (literal != null) return SoloFecha.IsMatch(literal.Value) || FechaAMedianoche.IsMatch(literal.Value);
        var variable = e as VariableReference;
        if (variable != null)
        {
            var declaracion = Declarada(variable.Name, variable.StartOffset);
            if (declaracion == null || declaracion.EsTabla) return false;
            List<ScalarExpression> valores;
            if (!valoresDeVariables.Valores.TryGetValue(variable.Name, out valores)) valores = new List<ScalarExpression>();
            valores = valores.Where(v => !(SinParentesis(v) is NullLiteral)).ToList();
            if (valores.Any(v => SeAdelantaUnDia(v, 0))) return false;
            if (declaracion.Familia == "date") return true;
            // VARCHAR(8) '20261031' o VARCHAR(10) '2026-10-31': no cabe la hora.
            if (TiposTexto.Contains(declaracion.Familia)) return declaracion.Largo == 8 || declaracion.Largo == 10;
            // DATETIME que en todo el procedimiento solo recibe fechas sin hora.
            return TiposFecha.Contains(declaracion.Familia) && valores.Count > 0 && !valoresDeVariables.DeAfuera.Contains(variable.Name)
                && valores.All(v => EsFechaSinHora(v, nivel + 1));
        }
        var destino = DestinoDeConversion(e);
        if (destino != null)
        {
            string familia = destino.SqlDataTypeOption.ToString().ToLowerInvariant();
            var interno = SinParentesis(LoConvertido(e));
            if (familia == "date") return !SeAdelantaUnDia(interno, 0);
            if (TiposFecha.Contains(familia)) return EsFechaSinHora(interno, nivel + 1);
            if (!TiposTexto.Contains(familia) || destino.Parameters.Count == 0) return false;
            // CONVERT(VARCHAR(8), @d, 112), CONVERT(CHAR(10), @d, 120): solo la fecha.
            var conversion = e as ConvertCall;
            var estilo = conversion == null ? null : SinParentesis(conversion.Style) as IntegerLiteral;
            string largo = destino.Parameters[0].Value;
            return estilo != null && !SeAdelantaUnDia(interno, 0)
                && ((largo == "8" && estilo.Value == "112") || (largo == "10" && new[] { "23", "101", "103", "111", "112", "120", "121", "126" }.Contains(estilo.Value)));
        }
        var coalesce = e as CoalesceExpression;
        if (coalesce != null) return coalesce.Expressions.All(x => EsFechaSinHora(x, nivel + 1));
        var iif = e as IIfCall;
        if (iif != null) return EsFechaSinHora(iif.ThenExpression, nivel + 1) && EsFechaSinHora(iif.ElseExpression, nivel + 1);
        var funcion = e as FunctionCall;
        if (funcion == null || funcion.CallTarget != null) return false;
        string nombre = funcion.FunctionName.Value.ToUpperInvariant();
        if (nombre == "EOMONTH" || nombre == "DATEFROMPARTS") return true;
        if (nombre == "ISNULL") return funcion.Parameters.Count == 2 && funcion.Parameters.All(x => EsFechaSinHora(x, nivel + 1));
        if (nombre != "DATEADD" || funcion.Parameters.Count != 3 || SeAdelantaUnDia(funcion, 0)) return false;
        return EsParteDeDias(funcion.Parameters[0]) && EsFechaSinHora(funcion.Parameters[2], nivel + 1);
    }

    private static readonly Regex FechaAMedianoche = new Regex(@"^\s*\d{4}-?\d{2}-?\d{2}[ T]00:00(:00(\.0+)?)?\s*$");
    private static readonly HashSet<string> PartesDeDias = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        { "DAY", "DD", "D", "DAYOFYEAR", "DY", "Y", "WEEK", "WK", "WW", "WEEKDAY", "DW", "MONTH", "MM", "M", "QUARTER", "QQ", "Q", "YEAR", "YY", "YYYY" };

    private static bool EsParteDeDias(ScalarExpression parte)
    {
        return PartesDeDias.Contains(Texto(parte).Trim());
    }

    // DATEADD(DAY, 1, x), también dentro de un CAST o de otro DATEADD: el límite ya es el día siguiente. Con una variable
    // (DATEADD(DAY, @nDias, x)) no se sabe: tampoco se marca.
    private bool SeAdelantaUnDia(ScalarExpression expresion, int nivel)
    {
        var e = SinParentesis(expresion);
        if (e == null || nivel > 5) return false;
        if (DestinoDeConversion(e) != null) return SeAdelantaUnDia(LoConvertido(e), nivel + 1);
        var suma = e as BinaryExpression;
        if (suma != null) return suma.BinaryExpressionType == BinaryExpressionType.Add;
        var funcion = e as FunctionCall;
        if (funcion == null || !string.Equals(funcion.FunctionName.Value, "DATEADD", StringComparison.OrdinalIgnoreCase) || funcion.Parameters.Count != 3) return false;
        bool dias = new[] { "DAY", "DD", "D" }.Contains(Texto(funcion.Parameters[0]).Trim().ToUpperInvariant());
        var cantidad = SinParentesis(funcion.Parameters[1]);
        bool negativa = cantidad is UnaryExpression && ((UnaryExpression)cantidad).UnaryExpressionType == UnaryExpressionType.Negative;
        bool cero = cantidad is IntegerLiteral && ((IntegerLiteral)cantidad).Value.Trim('0') == "";
        return (dias && !negativa && !cero) || SeAdelantaUnDia(funcion.Parameters[2], nivel + 1);
    }

    // --- Variables de sistema y división ----------------------------------------------------------------
    public override void Visit(GlobalVariableExpression variable)
    {
        if (string.Equals(variable.Name, "@@IDENTITY", StringComparison.OrdinalIgnoreCase))
            Agregar("USO_ARROBA_IDENTITY", variable.StartLine);
    }

    public override void ExplicitVisit(SearchedCaseExpression caso)
    {
        RevisarCaseSinElse(caso, caso.ElseExpression);
        condicionesCase.Add(string.Join(" ", caso.WhenClauses.Select(c => Texto(c.WhenExpression))));
        profundidadCase++;
        base.ExplicitVisit(caso);
        profundidadCase--;
        condicionesCase.RemoveAt(condicionesCase.Count - 1);
    }
    public override void ExplicitVisit(SimpleCaseExpression caso)
    {
        RevisarCaseSinElse(caso, caso.ElseExpression);
        foreach (var cuando in caso.WhenClauses)
            if (SinParentesis(cuando.WhenExpression) is NullLiteral)
                Agregar("COMPARACION_CON_NULL", cuando.StartLine, "comparacion", Texto(caso.InputExpression) + " WHEN NULL", "negada", false);
        condicionesCase.Add(Texto(caso.InputExpression));
        profundidadCase++;
        base.ExplicitVisit(caso);
        profundidadCase--;
        condicionesCase.RemoveAt(condicionesCase.Count - 1);
    }
    public override void ExplicitVisit(IIfCall llamada)
    {
        condicionesCase.Add(Texto(llamada.Predicate));
        profundidadCase++;
        base.ExplicitVisit(llamada);
        profundidadCase--;
        condicionesCase.RemoveAt(condicionesCase.Count - 1);
    }

    private readonly Dictionary<string, int> insertsEnTemporal = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
    private readonly HashSet<string> temporalesDeUnaFila = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

    // SELECT @x = … FROM #T, donde #T es una temporal que se sabe de una sola fila.
    // «SELECT @c = CodigoEntidad, … FROM OPENJSON(@cJsonDatos) WITH (…)»: lee el JSON (o XML) que recibe el propio
    // procedimiento, no una tabla (usuaria, 7 dic., dbo.PA_IncidentesBCRP_Ins_Incidente); también OPENXML. Solo si es lo único del FROM
    // y se lee de una variable o parámetro: con un JOIN o un OPENJSON sobre una columna se sigue marcando.
    private static bool DeUnJsonOXmlDeEntrada(QuerySpecification consulta)
    {
        if (consulta.FromClause == null || consulta.FromClause.TableReferences.Count != 1) return false;
        var origen = consulta.FromClause.TableReferences[0];
        var json = origen as OpenJsonTableReference;
        if (json != null) return SinParentesis(json.Variable) is VariableReference;
        // @xml.nodes('…') no: puede traer varios nodos (un lote) y la usuaria aún no lo decidió (7 dic.).
        return origen is OpenXmlTableReference;
    }

    private bool DeUnaTemporalDeUnaFila(QuerySpecification consulta)
    {
        if (consulta.FromClause.TableReferences.Count != 1) return false;
        // FROM dbo.FN_NET_GENERAL_GetTableCodigoRetorno(@nIDOrigen, @nIDSubOrigen, @CodigoRetorno): la función ya
        // filtra por sus parámetros (usuaria, 1 dic., PA_CCE_Inmediatas_ExtTransfInterbancaria). Sin parámetros, no.
        var funcion = consulta.FromClause.TableReferences[0] as SchemaObjectFunctionTableReference;
        if (funcion != null) return funcion.Parameters.Count > 0;
        // @xml.nodes('AperturaCts'): el nodo raíz del XML, siempre una fila (usuaria, 2 dic.,
        // CAPTACIONES.AperNorE_InsCuentaCts_SP). También 'AperturaCts/Captaciones[1]': cada paso después de la raíz
        // toma solo el primero.
        var metodo = consulta.FromClause.TableReferences[0] as VariableMethodCallTableReference;
        if (metodo != null) return string.Equals(metodo.MethodName.Value, "nodes", StringComparison.OrdinalIgnoreCase)
            && metodo.Parameters.Count == 1 && metodo.Parameters[0] is StringLiteral
            && RutaDeUnNodo(((StringLiteral)metodo.Parameters[0]).Value);
        var tabla = consulta.FromClause.TableReferences[0] as NamedTableReference;
        return tabla != null && temporalesDeUnaFila.Contains(Nombre(tabla.SchemaObject));
    }

    /// 'Raiz', '/Raiz', 'Raiz[1]' o 'Raiz/Hijo[1]/Nieto[1]': una sola fila. No: '//X' (cualquier nivel), 'Raiz/Hijo'
    /// (puede repetirse), '*' en un paso, otro predicado ('Raiz[@Id=1]'), ejes ('..', 'descendant::') ni '|'.
    private static bool RutaDeUnNodo(string ruta)
    {
        if (ruta == null) return false;
        ruta = ruta.Trim();
        if (ruta.StartsWith("/")) ruta = ruta.Substring(1);
        if (ruta.Length == 0 || ruta.Contains("|") || ruta.Contains("::")) return false;
        var pasos = ruta.Split('/');
        for (int i = 0; i < pasos.Length; i++)
        {
            string paso = pasos[i].Trim();
            if (paso.EndsWith("[1]")) paso = paso.Substring(0, paso.Length - 3).TrimEnd();
            else if (i > 0) return false;  // un hijo sin [1] puede venir varias veces
            if (!System.Text.RegularExpressions.Regex.IsMatch(paso, @"^[A-Za-z_][\w.\-]*(:[A-Za-z_][\w.\-]*)?$")) return false;
        }
        return true;
    }

    private void RevisarCaseSinElse(TSqlFragment caso, ScalarExpression sino)
    {
        if (sino == null && !casesEnAgregado.Contains(caso.StartOffset) && !WhereCubreElCase(caso as SimpleCaseExpression)
            && !DevuelveLoComparado(caso as SearchedCaseExpression) && !CubreTodosLosValores(caso as SearchedCaseExpression)
            && !CubreLasTresComparaciones(caso as SearchedCaseExpression) && !CubreTodosLosBits(caso as SearchedCaseExpression))
            Agregar("CASE_SIN_ELSE", caso.StartLine);
    }

    // WHEN x IN ('1010', '1020') … WHEN x = '2052' … WHEN x NOT IN ('1010', '1020', '2052') … WHEN x IS NULL: todo
    // valor cae en un WHEN (el NOT IN solo excluye valores ya cubiertos antes, y el NULL tiene el suyo); el ELSE nunca
    // se usaría (usuaria, 9 dic., PRB06 pa_RiesgosAnexo15A, cPersJurTpo). Sin «IS NULL», el NULL sí llega al ELSE.
    private static bool CubreTodosLosValores(SearchedCaseExpression caso)
    {
        if (caso == null || caso.WhenClauses.Count < 2) return false;
        string columna = null;
        var cubiertos = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var excluidos = new List<string>();
        bool hayNegacion = false, hayNulo = false;
        foreach (var cuando in caso.WhenClauses)
        {
            var condicion = cuando.WhenExpression;
            while (condicion is BooleanParenthesisExpression) condicion = ((BooleanParenthesisExpression)condicion).Expression;
            ScalarExpression sujeto;
            var en = condicion as InPredicate;
            var igual = condicion as BooleanComparisonExpression;
            var nulo = condicion as BooleanIsNullExpression;
            if (en != null && en.Subquery == null && en.Values.Count > 0)
            {
                sujeto = en.Expression;
                var valores = en.Values.Select(v => SinParentesis(v) as Literal).ToList();
                if (valores.Any(v => v == null || v is NullLiteral)) return false;
                if (en.NotDefined) { hayNegacion = true; excluidos.AddRange(valores.Select(v => v.Value)); }
                else foreach (var v in valores) cubiertos.Add(v.Value);
            }
            else if (igual != null && (igual.ComparisonType == BooleanComparisonType.Equals
                                       || igual.ComparisonType == BooleanComparisonType.NotEqualToBrackets
                                       || igual.ComparisonType == BooleanComparisonType.NotEqualToExclamation))
            {
                var valor = SinParentesis(igual.SecondExpression) as Literal;
                sujeto = igual.FirstExpression;
                if (valor == null) { valor = SinParentesis(igual.FirstExpression) as Literal; sujeto = igual.SecondExpression; }
                if (valor == null || valor is NullLiteral) return false;
                if (igual.ComparisonType == BooleanComparisonType.Equals) cubiertos.Add(valor.Value);
                else { hayNegacion = true; excluidos.Add(valor.Value); }
            }
            else if (nulo != null && !nulo.IsNot) { sujeto = nulo.Expression; hayNulo = true; }
            else return false;
            var col = SinParentesis(sujeto) as ColumnReferenceExpression;
            if (col == null) return false;
            string nombre = Texto(col);
            if (columna == null) columna = nombre;
            else if (!string.Equals(columna, nombre, StringComparison.OrdinalIgnoreCase)) return false;
        }
        return hayNegacion && hayNulo && excluidos.All(v => cubiertos.Contains(v));
    }

    // WHEN DAY(@a) = DAY(@b) … WHEN DAY(@a) > DAY(@b) … WHEN DAY(@a) < DAY(@b): los WHEN comparan siempre los mismos dos
    // valores y entre todos cubren «menor», «igual» y «mayor»; el ELSE nunca se usaría (usuaria, 9 dic., PRB09
    // FluCredAprb_InsDatos_SP L1493). Vale con >=, <=, <> y con los lados invertidos (DAY(@b) < DAY(@a)).
    private static bool CubreLasTresComparaciones(SearchedCaseExpression caso)
    {
        if (caso == null || caso.WhenClauses.Count < 2) return false;
        const int menor = 1, igual = 2, mayor = 4;
        string izquierda = null, derecha = null;
        int cubre = 0;
        foreach (var cuando in caso.WhenClauses)
        {
            var condicion = cuando.WhenExpression;
            while (condicion is BooleanParenthesisExpression) condicion = ((BooleanParenthesisExpression)condicion).Expression;
            var comparacion = condicion as BooleanComparisonExpression;
            if (comparacion == null) return false;
            int relacion;
            switch (comparacion.ComparisonType)
            {
                case BooleanComparisonType.LessThan: relacion = menor; break;
                case BooleanComparisonType.Equals: relacion = igual; break;
                case BooleanComparisonType.GreaterThan: relacion = mayor; break;
                case BooleanComparisonType.LessThanOrEqualTo: relacion = menor | igual; break;
                case BooleanComparisonType.GreaterThanOrEqualTo: relacion = mayor | igual; break;
                case BooleanComparisonType.NotEqualToBrackets:
                case BooleanComparisonType.NotEqualToExclamation: relacion = menor | mayor; break;
                default: return false;
            }
            // Con una columna, el NULL sí llega al ELSE (LEFT JOIN, columna que permite NULL): «nTipo = 2 / nTipo <> 2» se sigue
            // observando, como en CubreTodosLosValores, que para columnas exige «IS NULL» (Motor_CalcularConfiguracion L1706).
            if (TieneColumna(comparacion.FirstExpression) || TieneColumna(comparacion.SecondExpression)) return false;
            string a = Regex.Replace(Texto(SinParentesis(comparacion.FirstExpression)), @"\s+", "").ToUpperInvariant();
            string b = Regex.Replace(Texto(SinParentesis(comparacion.SecondExpression)), @"\s+", "").ToUpperInvariant();
            if (izquierda == null) { izquierda = a; derecha = b; }
            else if (a == derecha && b == izquierda)
                relacion = (relacion & igual) | ((relacion & menor) != 0 ? mayor : 0) | ((relacion & mayor) != 0 ? menor : 0);
            else if (a != izquierda || b != derecha) return false;
            cubre |= relacion;
        }
        return cubre == (menor | igual | mayor);
    }

    // WHEN @bDevolucion = 1 THEN 2 WHEN @bSeguro = 1 THEN 1 WHEN @bDevolucion = 0 AND @bSeguro = 0 THEN 0: los WHEN solo
    // miran variables BIT que nunca quedan NULL (GenesisBuscaBitsConValor) y toda combinación de 0 y 1 cae en alguno;
    // el ELSE nunca se usaría (usuaria, 9 dic., PRB09 FluCredAprb_InsDatos_SP L1182, nTipoDesgravamen).
    private bool CubreTodosLosBits(SearchedCaseExpression caso)
    {
        if (caso == null || caso.WhenClauses.Count < 2 || BitsConValor.Count == 0) return false;
        var variables = new List<string>();
        foreach (var cuando in caso.WhenClauses)
            if (!SoloBits(cuando.WhenExpression, variables)) return false;
        if (variables.Count == 0 || variables.Count > 6) return false;
        for (int combinacion = 0; combinacion < (1 << variables.Count); combinacion++)
        {
            var valores = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < variables.Count; i++) valores[variables[i]] = (combinacion >> i) & 1;
            if (!caso.WhenClauses.Any(c => CumpleBits(c.WhenExpression, valores))) return false;
        }
        return true;
    }

    // La condición está hecha solo de «@bit = 0/1» (en cualquier orden) unidos con AND, OR y paréntesis.
    private bool SoloBits(BooleanExpression condicion, List<string> variables)
    {
        while (condicion is BooleanParenthesisExpression) condicion = ((BooleanParenthesisExpression)condicion).Expression;
        var binaria = condicion as BooleanBinaryExpression;
        if (binaria != null) return SoloBits(binaria.FirstExpression, variables) && SoloBits(binaria.SecondExpression, variables);
        var comparacion = condicion as BooleanComparisonExpression;
        if (comparacion == null || comparacion.ComparisonType != BooleanComparisonType.Equals) return false;
        var variable = SinParentesis(comparacion.FirstExpression) as VariableReference;
        var valor = comparacion.SecondExpression;
        if (variable == null) { variable = SinParentesis(comparacion.SecondExpression) as VariableReference; valor = comparacion.FirstExpression; }
        if (variable == null || !BitsConValor.Contains(variable.Name) || !GenesisBuscaBitsConValor.EsCeroOUno(valor)) return false;
        if (!variables.Contains(variable.Name, StringComparer.OrdinalIgnoreCase)) variables.Add(variable.Name);
        return true;
    }

    private static bool CumpleBits(BooleanExpression condicion, Dictionary<string, int> valores)
    {
        while (condicion is BooleanParenthesisExpression) condicion = ((BooleanParenthesisExpression)condicion).Expression;
        var binaria = condicion as BooleanBinaryExpression;
        if (binaria != null)
            return binaria.BinaryExpressionType == BooleanBinaryExpressionType.And
                ? CumpleBits(binaria.FirstExpression, valores) && CumpleBits(binaria.SecondExpression, valores)
                : CumpleBits(binaria.FirstExpression, valores) || CumpleBits(binaria.SecondExpression, valores);
        var comparacion = (BooleanComparisonExpression)condicion;
        var variable = SinParentesis(comparacion.FirstExpression) as VariableReference;
        var valor = comparacion.SecondExpression;
        if (variable == null) { variable = (VariableReference)SinParentesis(comparacion.SecondExpression); valor = comparacion.FirstExpression; }
        while (valor is ParenthesisExpression) valor = ((ParenthesisExpression)valor).Expression;
        return valores[variable.Name] == int.Parse(((IntegerLiteral)valor).Value);
    }

    // «CASE WHEN MIN(x) = MAX(x) THEN MAX(x) END» o «CASE WHEN A.c <> C.c THEN A.c END»: un solo WHEN que devuelve el
    // mismo valor que compara; es un «solo si…» a propósito, como un NULLIF (usuaria, 8 dic., PRB05 Sel_Resumen).
    private static bool DevuelveLoComparado(SearchedCaseExpression caso)
    {
        if (caso == null || caso.WhenClauses.Count != 1) return false;
        var entonces = SinParentesis(caso.WhenClauses[0].ThenExpression);
        if (entonces == null || entonces is Literal || entonces is VariableReference) return false;
        string valor = System.Text.RegularExpressions.Regex.Replace(Texto(entonces), @"\s+", "");
        string condicion = System.Text.RegularExpressions.Regex.Replace(Texto(caso.WhenClauses[0].WhenExpression), @"\s+", "");
        return System.Text.RegularExpressions.Regex.IsMatch(condicion,
            @"(?<![\w@#.\[])" + System.Text.RegularExpressions.Regex.Escape(valor) + @"(?![\w.\]])",
            System.Text.RegularExpressions.RegexOptions.IgnoreCase);
    }

    // CASE x WHEN 1 … WHEN 2 … WHEN 5 … END con «x IN (1, 2, 5)» en el WHERE de la misma consulta: toda fila cumple
    // un WHEN, nunca da NULL; el ELSE sobra (usuaria, 8 dic., PRB05 ConciliacionDiaria).
    private bool WhereCubreElCase(SimpleCaseExpression caso)
    {
        if (caso == null || consultasEnCurso.Count == 0 || consultasEnCurso.Peek().WhereClause == null) return false;
        var columna = SinParentesis(caso.InputExpression) as ColumnReferenceExpression;
        if (columna == null) return false;
        var cuandos = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var cuando in caso.WhenClauses)
        {
            var valor = SinParentesis(cuando.WhenExpression) as Literal;
            if (valor == null || valor is NullLiteral) return false;
            cuandos.Add(valor.Value);
        }
        string nombre = Texto(columna);
        foreach (var condicion in CondicionesConAnd(consultasEnCurso.Peek().WhereClause.SearchCondition))
        {
            var en = condicion as InPredicate;
            if (en == null || en.NotDefined || en.Subquery != null || en.Values.Count == 0) continue;
            if (!string.Equals(Texto(SinParentesis(en.Expression)), nombre, StringComparison.OrdinalIgnoreCase)) continue;
            if (en.Values.All(v => SinParentesis(v) is Literal && cuandos.Contains(((Literal)SinParentesis(v)).Value))) return true;
        }
        return false;
    }


    public override void Visit(BinaryExpression expresion)
    {
        if (expresion.BinaryExpressionType == BinaryExpressionType.Add) RevisarTextoMasNumero(expresion);
        if (expresion.BinaryExpressionType != BinaryExpressionType.Divide) return;
        var divisor = SinParentesis(expresion.SecondExpression);
        if (divisor is Literal) return;
        // Dentro de un CASE / IIF que revisa el divisor (o la columna que convierte), ya está protegida.
        var columnaDivisor = ColumnaDentro(divisor);
        string clave = columnaDivisor != null ? NombreColumna(columnaDivisor) : Texto(divisor);
        if (condicionesCase.Any(c => c.IndexOf(clave, StringComparison.OrdinalIgnoreCase) >= 0)) return;
        if (divisor is CastCall || divisor is ConvertCall)
        {
            if (columnaDivisor == null && !Contiene(divisor, "@")) return;
            Agregar("DIVISION_SIN_NULLIF", expresion.StartLine, "expresion", Texto(expresion), "divisor", Texto(divisor));
            return;
        }
        var funcion = divisor as FunctionCall;
        if (funcion != null && string.Equals(funcion.FunctionName.Value, "NULLIF", StringComparison.OrdinalIgnoreCase)) return;
        if (CountQueNoFalla(funcion, expresion.FirstExpression)) return;
        var variableDivisor = divisor as VariableReference;
        if (variableDivisor != null && variablesValidadasEnCero.Contains(variableDivisor.Name)) return;
        // SUM(IIF(x = 0, NULL, x)): el divisor ya convierte el 0 en NULL por dentro (usuaria, 28 nov.).
        var ceroANull = new GenesisBuscaCeroANull();
        divisor.Accept(ceroANull);
        if (ceroANull.Encontrado) return;
        if (!Contiene(divisor, "@") && !(divisor is ColumnReferenceExpression) && !(divisor is VariableReference) && !(divisor is FunctionCall)
            && !(divisor is BinaryExpression)) return;
        Agregar("DIVISION_SIN_NULLIF", expresion.StartLine, "expresion", Texto(expresion), "divisor", Texto(divisor));
    }

    // SELECT DISTINCT PC.cPersCod FROM #DetalleCapta PC JOIN Persona P ON P.cPersCod = PC.cPersCod WHERE P.cPersNombre
    // LIKE …: todo lo que se devuelve es de una sola tabla y cada JOIN se une por igualdad con una columna devuelta; el
    // JOIN solo filtra y las repetidas vienen de la propia tabla (una persona con varias cuentas). El DISTINCT es
    // necesario, no oculta un JOIN incompleto (usuaria, 9 dic., PRB06 pa_RiesgosAnexo15B).
    private static bool JoinSoloFiltraLoSeleccionado(QuerySpecification consulta)
    {
        var seleccionadas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        string calificador = null;
        foreach (var elemento in consulta.SelectElements)
        {
            var escalar = elemento as SelectScalarExpression;
            var columna = escalar == null ? null : SinParentesis(escalar.Expression) as ColumnReferenceExpression;
            if (columna == null || columna.MultiPartIdentifier == null || columna.MultiPartIdentifier.Identifiers.Count < 2)
                return false;
            var partes = columna.MultiPartIdentifier.Identifiers;
            string propio = partes[partes.Count - 2].Value;
            if (calificador == null) calificador = propio;
            else if (!string.Equals(calificador, propio, StringComparison.OrdinalIgnoreCase)) return false;
            seleccionadas.Add(propio + "." + partes[partes.Count - 1].Value);
        }
        if (seleccionadas.Count == 0) return false;
        var joins = new List<QualifiedJoin>();
        foreach (var referencia in consulta.FromClause.TableReferences) JuntarJoins(referencia, joins);
        return joins.Count > 0 && joins.All(j => CondicionesConAnd(j.SearchCondition).Any(c =>
        {
            var igual = c as BooleanComparisonExpression;
            if (igual == null || igual.ComparisonType != BooleanComparisonType.Equals) return false;
            return new[] { igual.FirstExpression, igual.SecondExpression }.Any(lado =>
            {
                var col = SinParentesis(lado) as ColumnReferenceExpression;
                if (col == null || col.MultiPartIdentifier == null || col.MultiPartIdentifier.Identifiers.Count < 2) return false;
                var p = col.MultiPartIdentifier.Identifiers;
                return seleccionadas.Contains(p[p.Count - 2].Value + "." + p[p.Count - 1].Value);
            });
        }));
    }

    private static void JuntarJoins(TableReference referencia, List<QualifiedJoin> joins)
    {
        var calificado = referencia as QualifiedJoin;
        if (calificado != null)
        {
            joins.Add(calificado);
            JuntarJoins(calificado.FirstTableReference, joins);
            JuntarJoins(calificado.SecondTableReference, joins);
            return;
        }
        var sinCalificar = referencia as UnqualifiedJoin;
        if (sinCalificar != null) { JuntarJoins(sinCalificar.FirstTableReference, joins); JuntarJoins(sinCalificar.SecondTableReference, joins); return; }
        var parentesis = referencia as JoinParenthesisTableReference;
        if (parentesis != null) JuntarJoins(parentesis.Join, joins);
    }

    // SUM(nSaldo) / COUNT(*): con filas, COUNT(*) es al menos 1; sin filas, SUM da NULL y NULL / 0 es NULL, sin error
    // (comprobado en SQL Server, usuaria, 9 dic., PRB06 pa_RiesgosAnexo15A). Con GROUP BY, cada grupo tiene al menos una
    // fila. Solo COUNT(*) / COUNT(1): COUNT(col) es 0 si la columna viene toda en NULL.
    private bool CountQueNoFalla(FunctionCall divisor, ScalarExpression dividendo)
    {
        if (divisor == null || divisor.CallTarget != null) return false;
        string nombre = divisor.FunctionName.Value;
        if (!string.Equals(nombre, "COUNT", StringComparison.OrdinalIgnoreCase)
            && !string.Equals(nombre, "COUNT_BIG", StringComparison.OrdinalIgnoreCase)) return false;
        if (divisor.OverClause != null || divisor.Parameters.Count != 1) return false;
        var parametro = SinParentesis(divisor.Parameters[0]);
        bool estrella = parametro is ColumnReferenceExpression
            && ((ColumnReferenceExpression)parametro).ColumnType == ColumnType.Wildcard;
        if (!estrella && !(parametro is IntegerLiteral)) return false;
        if (consultasEnCurso.Count > 0 && consultasEnCurso.Peek().GroupByClause != null) return true;
        var agregado = SinParentesis(dividendo) as FunctionCall;
        return agregado != null && agregado.CallTarget == null && agregado.OverClause == null
            && new[] { "SUM", "AVG", "MIN", "MAX" }.Contains(agregado.FunctionName.Value.ToUpperInvariant());
    }

    // --- Control de flujo y transacciones -----------------------------------------------------------------
    public override void ExplicitVisit(IfStatement si)
    {
        // Un ELSE IF no es un nivel más de anidamiento.
        bool guarda = Contiene(si.Predicate, "@@TRANCOUNT", "XACT_STATE");
        if (guarda && profundidadCatch > 0 && !usaSavepoint && nivelTransaccionMaximo < 2 && ExigeMasDeUnaTransaccion(si.Predicate)
            && Contiene(si.ThenStatement, "ROLLBACK"))
            Agregar("ROLLBACK_CON_TRANCOUNT_MAYOR_A_1", si.StartLine, "condicion", Texto(si.Predicate));
        if (guarda) profundidadGuarda++;
        si.Predicate.Accept(this);
        Anidar(si.StartLine, +1);
        si.ThenStatement.Accept(this);
        if (si.ElseStatement is IfStatement) { Anidar(0, -1); si.ElseStatement.Accept(this); }
        else { if (si.ElseStatement != null) si.ElseStatement.Accept(this); Anidar(0, -1); }
        if (guarda) profundidadGuarda--;
    }

    // «@@TRANCOUNT > 1» o «@@TRANCOUNT >= 2» (también al revés: «1 < @@TRANCOUNT»).
    private static bool ExigeMasDeUnaTransaccion(BooleanExpression predicado)
    {
        var comparacion = predicado as BooleanComparisonExpression;
        if (comparacion == null)
        {
            var parentesis = predicado as BooleanParenthesisExpression;
            return parentesis != null && ExigeMasDeUnaTransaccion(parentesis.Expression);
        }
        bool izquierda = comparacion.FirstExpression is GlobalVariableExpression
            && string.Equals(((GlobalVariableExpression)comparacion.FirstExpression).Name, "@@TRANCOUNT", StringComparison.OrdinalIgnoreCase);
        bool derecha = comparacion.SecondExpression is GlobalVariableExpression
            && string.Equals(((GlobalVariableExpression)comparacion.SecondExpression).Name, "@@TRANCOUNT", StringComparison.OrdinalIgnoreCase);
        var numero = (izquierda ? comparacion.SecondExpression : derecha ? comparacion.FirstExpression : null) as IntegerLiteral;
        if (numero == null) return false;
        int valor;
        if (!int.TryParse(numero.Value, out valor)) return false;
        var tipo = comparacion.ComparisonType;
        if (derecha)  // 1 < @@TRANCOUNT  ≡  @@TRANCOUNT > 1
            tipo = tipo == BooleanComparisonType.LessThan ? BooleanComparisonType.GreaterThan
                 : tipo == BooleanComparisonType.LessThanOrEqualTo ? BooleanComparisonType.GreaterThanOrEqualTo : tipo;
        return (tipo == BooleanComparisonType.GreaterThan && valor >= 1)
            || (tipo == BooleanComparisonType.GreaterThanOrEqualTo && valor >= 2);
    }

    public override void Visit(SaveTransactionStatement guardar) { usaSavepoint = true; }

    public override void ExplicitVisit(WhileStatement mientras)
    {
        mientras.Predicate.Accept(this);
        profundidadWhile++;
        Anidar(mientras.StartLine, +1);
        mientras.Statement.Accept(this);
        Anidar(0, -1);
        profundidadWhile--;
    }

    private void Anidar(int linea, int paso)
    {
        profundidadAnidamiento += paso;
        if (paso > 0 && profundidadAnidamiento == 4 && !anidamientoAvisado)
        {
            anidamientoAvisado = true;
            Agregar("ANIDAMIENTO_EXCESIVO", linea, "niveles", profundidadAnidamiento);
        }
    }

    public override void Visit(BreakStatement salida) { if (profundidadWhile == 0) Agregar("BREAK_FUERA_DE_WHILE", salida.StartLine, "instruccion", "BREAK"); }
    public override void Visit(ContinueStatement salida) { if (profundidadWhile == 0) Agregar("BREAK_FUERA_DE_WHILE", salida.StartLine, "instruccion", "CONTINUE"); }
    public override void Visit(LabelStatement etiqueta) { etiquetas.Add(etiqueta.Value.TrimEnd(':')); }
    public override void Visit(GoToStatement salto) { etiquetasGoto.Add(Tuple.Create(salto.LabelName.Value, salto.StartLine)); }

    // BEGIN TRAN justo antes de BEGIN TRY (patrón de los scripts de pase): la transacción ya está abierta
    // cuando entra al TRY, así que el BEGIN TRAN está protegido y el ROLLBACK de su CATCH es seguro.
    private readonly HashSet<int> transaccionesProtegidas = new HashSet<int>();
    private readonly HashSet<int> intentosConTransaccion = new HashSet<int>();
    private int profundidadCatchProtegido;

    public override void ExplicitVisit(TryCatchStatement intento)
    {
        if (profundidadFuncion > 0) EfectoEnFuncion("BEGIN TRY … BEGIN CATCH", intento.StartLine);
        bool protegido = intentosConTransaccion.Contains(intento.StartOffset) || TransaccionCubreElTry(intento);
        profundidadTry++;
        intento.TryStatements.Accept(this);
        profundidadTry--;
        profundidadCatch++;
        if (protegido) profundidadCatchProtegido++;
        intento.CatchStatements.Accept(this);
        if (protegido) profundidadCatchProtegido--;
        profundidadCatch--;
    }

    // BEGIN TRAN es lo primero del TRY y COMMIT lo último: cualquier error en medio llega al CATCH con la transacción
    // abierta, así que su ROLLBACK no puede fallar (usuaria, 8 dic., PRB04 PA_MovLav_PreCierreEjecutaNew).
    private static bool TransaccionCubreElTry(TryCatchStatement intento)
    {
        var sentencias = intento.TryStatements != null ? intento.TryStatements.Statements : null;
        return sentencias != null && sentencias.Count >= 2
            && sentencias[0] is BeginTransactionStatement
            && sentencias[sentencias.Count - 1] is CommitTransactionStatement;
    }

    public override void Visit(PredicateSetStatement opcion)
    {
        if ((opcion.Options & SetOptions.XactAbort) == SetOptions.XactAbort && opcion.IsOn) xactAbort = true;
    }

    public override void Visit(BeginTransactionStatement inicio)
    {
        if (profundidadFuncion > 0) { EfectoEnFuncion("BEGIN TRANSACTION", inicio.StartLine); return; }
        if (profundidadCatch == 0) nivelTransaccionMaximo = Math.Max(nivelTransaccionMaximo, ++nivelTransaccion);
        if (profundidadTry == 0 && !xactAbort && !transaccionesProtegidas.Contains(inicio.StartOffset))
            Agregar("TRANSACCION_SIN_TRY", inicio.StartLine);
    }

    public override void Visit(RollbackTransactionStatement deshacer)
    {
        if (profundidadFuncion > 0) { EfectoEnFuncion("ROLLBACK", deshacer.StartLine); return; }
        if (profundidadCatch > 0 && profundidadGuarda == 0 && profundidadCatchProtegido == 0)
            Agregar("ROLLBACK_SIN_VALIDAR", deshacer.StartLine);
        RevisarThrowComoNombre(deshacer, "ROLLBACK TRANSACTION");
    }

    public override void Visit(CommitTransactionStatement confirmar)
    {
        if (profundidadFuncion > 0) { EfectoEnFuncion("COMMIT", confirmar.StartLine); return; }
        if (profundidadCatch == 0 && nivelTransaccion > 0) nivelTransaccion--;
        RevisarThrowComoNombre(confirmar, "COMMIT TRANSACTION");
    }

    // --- Funciones (usuaria, 29 nov.): SQL Server no deja crear una función con transacciones, TRY…CATCH (error 443) ni
    // tablas temporales # (error 2772), aunque la transacción esté completa. Probado en su SQLEXPRESS. Una observación por
    // función, con todas sus líneas.
    private int profundidadFuncion;
    private List<Tuple<string, int>> efectosFuncion = new List<Tuple<string, int>>();
    private List<Tuple<string, int>> temporalesFuncion = new List<Tuple<string, int>>();

    private void EfectoEnFuncion(string instruccion, int linea) { efectosFuncion.Add(Tuple.Create(instruccion, linea)); }

    private void TemporalEnFuncion(string tabla, int linea)
    {
        if (profundidadFuncion > 0 && tabla != null && tabla.StartsWith("#")) temporalesFuncion.Add(Tuple.Create(tabla, linea));
    }

    private void EnFuncion(Action visitar)
    {
        if (profundidadFuncion == 0)
        {
            efectosFuncion = new List<Tuple<string, int>>();
            temporalesFuncion = new List<Tuple<string, int>>();
        }
        profundidadFuncion++;
        visitar();
        profundidadFuncion--;
        if (profundidadFuncion > 0) return;
        if (efectosFuncion.Count > 0)
            Agregar("FUNCION_CON_TRANSACCION", efectosFuncion[0].Item2,
                    "instrucciones", efectosFuncion.Select(e => e.Item1).Distinct().ToArray(),
                    "lineas", efectosFuncion.Select(e => e.Item2).Distinct().OrderBy(n => n).ToArray());
        if (temporalesFuncion.Count > 0)
            Agregar("FUNCION_CON_TEMPORAL", temporalesFuncion[0].Item2,
                    "tablas", temporalesFuncion.Select(t => t.Item1).Distinct(StringComparer.OrdinalIgnoreCase).ToArray(),
                    "lineas", temporalesFuncion.Select(t => t.Item2).Distinct().OrderBy(n => n).ToArray());
    }

    public override void ExplicitVisit(CreateFunctionStatement funcion) { EnFuncion(() => base.ExplicitVisit(funcion)); }
    public override void ExplicitVisit(AlterFunctionStatement funcion) { EnFuncion(() => base.ExplicitVisit(funcion)); }
    public override void ExplicitVisit(CreateOrAlterFunctionStatement funcion) { EnFuncion(() => base.ExplicitVisit(funcion)); }

    public override void Visit(NamedTableReference referencia)
    {
        TemporalEnFuncion(Nombre(referencia.SchemaObject), referencia.StartLine);
        RevisarPistaSinWith(referencia);
    }

    // «FROM NETLogTrx (NOLOCK)»: la pista sin WITH es sintaxis obsoleta (deprecated) según Microsoft; lo correcto es
    // «WITH (NOLOCK)» (usuaria, 1 dic., PA_CCE_Inmediatas_ExtTransfInterbancaria).
    private void RevisarPistaSinWith(NamedTableReference referencia)
    {
        if (referencia.TableHints == null || referencia.TableHints.Count == 0 || referencia.ScriptTokenStream == null) return;
        for (int i = referencia.FirstTokenIndex; i <= referencia.LastTokenIndex; i++)
            if (referencia.ScriptTokenStream[i].TokenType == TSqlTokenType.With) return;
        var pistas = string.Join(", ", referencia.TableHints.Select(p => Texto(p)));
        Agregar("PISTA_SIN_WITH", referencia.StartLine, "tabla", Nombre(referencia.SchemaObject), "pista", pistas);
    }

    // «ROLLBACK TRANSACTION» y en la línea siguiente «THROW», sin «;»: SQL Server acepta el código, pero toma THROW como el
    // nombre de la transacción (error 6401 al ejecutarse) y el error original nunca se relanza (probado en SQL Server).
    private void RevisarThrowComoNombre(TransactionStatement sentencia, string instruccion)
    {
        var nombre = sentencia.Name != null ? sentencia.Name.Identifier : null;
        if (nombre != null && nombre.QuoteType == QuoteType.NotQuoted
            && string.Equals(nombre.Value, "THROW", StringComparison.OrdinalIgnoreCase))
            Agregar("THROW_TOMADO_COMO_TRANSACCION", nombre.StartLine, "instruccion", instruccion, "inicio", sentencia.StartLine);
    }

    // --- Listas de instrucciones: «;», @@ROWCOUNT y código después de RETURN -----------------------------
    public override void Visit(StatementList lista) { RevisarLista(lista.Statements); }

    // El BEGIN TRAN que es la rama del IF (o la única instrucción de su BEGIN … END).
    private static IEnumerable<BeginTransactionStatement> TransaccionesDirectas(TSqlStatement rama)
    {
        var bloque = rama as BeginEndBlockStatement;
        if (bloque != null && bloque.StatementList != null && bloque.StatementList.Statements.Count == 1)
            rama = bloque.StatementList.Statements[0];
        var transaccion = rama as BeginTransactionStatement;
        if (transaccion != null) yield return transaccion;
    }

    private void RevisarLista(IList<TSqlStatement> lista)
    {
        for (int i = 0; i + 1 < lista.Count; i++)
        {
            if (lista[i] is BeginTransactionStatement && lista[i + 1] is TryCatchStatement)
            {
                transaccionesProtegidas.Add(lista[i].StartOffset);
                intentosConTransaccion.Add(lista[i + 1].StartOffset);
            }
            // «IF @@TRANCOUNT = 0 BEGIN TRANSACTION ELSE SAVE TRANSACTION» justo antes del TRY (PA que puede llamarse
            // dentro de otra transacción): el BEGIN TRAN también está protegido (usuaria, 25 nov.,
            // PA_CuentasOrden_Ajuste_EstadisticoCapitalMensual).
            var condicion = lista[i] as IfStatement;
            if (condicion != null && lista[i + 1] is TryCatchStatement)
            {
                var transacciones = TransaccionesDirectas(condicion.ThenStatement)
                    .Concat(TransaccionesDirectas(condicion.ElseStatement)).ToList();
                foreach (var transaccion in transacciones) transaccionesProtegidas.Add(transaccion.StartOffset);
                if (transacciones.Count > 0) intentosConTransaccion.Add(lista[i + 1].StartOffset);
            }
        }
        for (int i = 1; i < lista.Count; i++)
        {
            var sentencia = lista[i];
            var anterior = lista[i - 1];
            var conCte = sentencia as StatementWithCtesAndXmlNamespaces;
            string instruccion = null;
            if (conCte != null && conCte.WithCtesAndXmlNamespaces != null) instruccion = "WITH";
            else if (sentencia is ThrowStatement) instruccion = "THROW";
            if (instruccion != null && !TerminaEnPuntoYComa(anterior))
            {
                // Dónde se escribe el «;»: la línea donde TERMINA la instrucción anterior (en un IF … BEGIN … END,
                // la del END), no donde empieza (usuaria, 9 nov.: «línea 17» apuntaba al IF y confundía).
                var ultima = anterior.ScriptTokenStream[anterior.LastTokenIndex];
                // Una regla por instrucción, cada una con su título (usuaria, 10 nov.: «Falta de punto y coma (;) antes de THROW»).
                Agregar(instruccion == "WITH" ? "PUNTO_Y_COMA_ANTES_DE_WITH" : "PUNTO_Y_COMA_FALTANTE", sentencia.StartLine,
                        "instruccion", instruccion, "anterior", anterior.StartLine,
                        "fin", ultima.Line, "termina", ultima.Text);
            }

            // @@ROWCOUNT / @@ERROR justo después de un SET, DECLARE o PRINT: ya no son los del INSERT/UPDATE.
            TSqlFragment dondeSeLee = sentencia is IfStatement ? (TSqlFragment)((IfStatement)sentencia).Predicate
                : sentencia is WhileStatement ? (TSqlFragment)((WhileStatement)sentencia).Predicate
                : sentencia is BeginEndBlockStatement ? null
                // BEGIN TRY … END CATCH: sus instrucciones se revisan en su propia lista; mirarlo entero confundía el
                // «SET @n = @@ROWCOUNT» que está justo después del UPDATE (usuaria, 7 dic., PRB03 AlmacenamientoS3_Fin).
                : sentencia is TryCatchStatement ? null : sentencia;
            if (dondeSeLee != null && Contiene(dondeSeLee, "@@ROWCOUNT", "@@ERROR")
                && (anterior is SetVariableStatement || anterior is DeclareVariableStatement || anterior is PrintStatement))
                Agregar("ROWCOUNT_DESPUES_DE_OTRA", sentencia.StartLine, "variable",
                        Contiene(dondeSeLee, "@@ROWCOUNT") ? "@@ROWCOUNT" : "@@ERROR", "anterior", anterior.StartLine);

            if (anterior is ReturnStatement && !(sentencia is LabelStatement))
            {
                Agregar("CODIGO_INALCANZABLE", sentencia.StartLine, "retorno", anterior.StartLine);
                break;
            }
        }
    }

    private static bool TerminaEnPuntoYComa(TSqlFragment sentencia)
    {
        var fichas = sentencia.ScriptTokenStream;
        if (fichas == null || sentencia.LastTokenIndex < 0) return true;
        if (fichas[sentencia.LastTokenIndex].TokenType == TSqlTokenType.Semicolon) return true;
        for (int j = sentencia.LastTokenIndex + 1; j < fichas.Count; j++)
        {
            var tipo = fichas[j].TokenType;
            if (tipo == TSqlTokenType.WhiteSpace || tipo == TSqlTokenType.SingleLineComment
                || tipo == TSqlTokenType.MultilineComment) continue;
            return tipo == TSqlTokenType.Semicolon;
        }
        return true;
    }

    // SELECT 2 seguido de THROW sin «;»: SQL Server toma THROW como nombre de columna y el error no se relanza.
    public override void Visit(SelectScalarExpression elemento)
    {
        if (elemento.ColumnName == null || elemento.ColumnName.Identifier == null) return;
        var alias = elemento.ColumnName.Identifier;
        if (alias.QuoteType == QuoteType.NotQuoted && string.Equals(alias.Value, "THROW", StringComparison.OrdinalIgnoreCase))
            Agregar("THROW_TOMADO_COMO_ALIAS", alias.StartLine);
    }

    // --- Seguridad --------------------------------------------------------------------------------------
    // SQL dinámico armado concatenando un parámetro de texto: riesgo de inyección (se avisa si se ejecuta).
    private void RevisarConcatenacion(ScalarExpression expresion, string destino)
    {
        var partes = new List<ScalarExpression>();
        Partes(expresion, partes);
        if (partes.Count < 2) return;
        bool tieneSql = partes.OfType<StringLiteral>().Any(l => PalabrasSql.IsMatch(l.Value));
        if (!tieneSql) return;
        foreach (var variable in partes.OfType<VariableReference>())
        {
            var declaracion = Declarada(variable.Name, variable.StartOffset);
            if (declaracion != null && declaracion.EsParametro && TiposTexto.Contains(declaracion.Familia))
            {
                concatenaciones.Add(Tuple.Create(expresion.StartLine, variable.Name));
                return;
            }
        }
    }

    private static void Partes(ScalarExpression expresion, List<ScalarExpression> partes)
    {
        expresion = SinParentesis(expresion);
        var suma = expresion as BinaryExpression;
        if (suma != null && suma.BinaryExpressionType == BinaryExpressionType.Add)
        {
            Partes(suma.FirstExpression, partes);
            Partes(suma.SecondExpression, partes);
        }
        else if (expresion != null) partes.Add(expresion);
    }

    public override void Visit(ExecutableProcedureReference referencia)
    {
        if (referencia.ProcedureReference == null || referencia.ProcedureReference.ProcedureReference == null) return;
        string nombre = referencia.ProcedureReference.ProcedureReference.Name.BaseIdentifier.Value;
        if (string.Equals(nombre, "sp_executesql", StringComparison.OrdinalIgnoreCase)) ejecutaDinamico = true;
        if (string.Equals(nombre, "xp_cmdshell", StringComparison.OrdinalIgnoreCase)) Agregar("XP_CMDSHELL", referencia.StartLine);
    }

    public override void Visit(StringLiteral literal)
    {
        if (Credencial.IsMatch(literal.Value)) Agregar("CREDENCIAL_EN_CODIGO", literal.StartLine);
    }

    public override void Visit(CreateLoginStatement login) { Agregar("CREDENCIAL_EN_CODIGO", login.StartLine); }

    // --- Mantenibilidad -------------------------------------------------------------------------------
    public override void Visit(ProcedureStatementBody procedimiento)
    {
        int ultima = procedimiento.ScriptTokenStream[procedimiento.LastTokenIndex].Line;
        int lineas = ultima - procedimiento.StartLine + 1;
        if (lineas > 500) Agregar("PROCEDIMIENTO_MUY_LARGO", procedimiento.StartLine, "lineas", lineas);
    }
}
