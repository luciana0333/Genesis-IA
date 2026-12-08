# -*- coding: utf-8 -*-
"""
Reglas de estructura de tablas, según el manual de nomenclatura de base de
datos de CAJA ICA.

Este catálogo es la fuente de verdad: el analizador de tablas toma de aquí la
severidad de cada regla y omite las que tengan activo=False.

- CREATE TABLE (tabla nueva): se aplican todas las reglas.
- ALTER TABLE: solo se revisan las columnas nuevas (nombre, prefijo, COLLATE)
  y, si aceptan NULL, se pide evaluar un valor por defecto.
"""

from app.reglas.reglas_base import ReglaDiccionario


def _regla(codigo, nombre, severidad, descripcion):
    return ReglaDiccionario(
        codigo=codigo,
        nombre=nombre,
        severidad=severidad,
        descripcion=descripcion,
        alcance="tabla",
        activo=True,
    )


REGLAS_TABLAS = {
    # --- Tabla (solo CREATE) --------------------------------------------
    "TIPO_DISTINTO_CON_HISTORICO": _regla(
        "TIPO_DISTINTO_CON_HISTORICO", "Columna con distinto tipo que en su histórico", "alto",
        "Una tabla y su histórico (…Hist, …Historico, …Log) del mismo script deben tener cada columna con el mismo "
        "tipo y tamaño: el histórico guarda los mismos datos (usuaria, 7 dic., dbo.IncidentesBCRP).",
    ),
    "TABLA_DUPLICADA": _regla(
        "TABLA_DUPLICADA", "Tabla duplicada en el script", "critico",
        "La misma tabla se crea dos veces (dos CREATE TABLE); SQL Server falla en la segunda (error 2714).",
    ),
    "CREATE_SIN_PARENTESIS": _regla(
        "CREATE_SIN_PARENTESIS", "Columnas sin paréntesis", "critico",
        "En un CREATE TABLE las columnas van entre paréntesis; sin ellos SQL Server no puede crear la tabla.",
    ),
    "TABLA_SIN_ESQUEMA": _regla(
        "TABLA_SIN_ESQUEMA", "Tabla sin esquema", "alto",
        "Toda tabla nueva debe indicar explícitamente su esquema (ej.: dbo.Persona).",
    ),
    "TABLA_NOMBRE_MAL_ESCRITO": _regla(
        "TABLA_NOMBRE_MAL_ESCRITO", "Nombre de tabla mal escrito", "medio",
        "Una palabra del nombre de la tabla parece mal escrita (ej.: IncidetesBCRP → IncidentesBCRP). Solo palabras "
        "de 6 letras o más con una corrección segura, como en las columnas (usuaria, 7 dic.).",
    ),
    "TABLA_NOMBRE_NO_PASCALCASE": _regla(
        "TABLA_NOMBRE_NO_PASCALCASE", "Nombre de tabla fuera del estándar", "alto",
        "El nombre de la tabla va en PascalCase: cada palabra con mayúscula inicial y el resto en "
        "minúscula, sin guiones bajos ni espacios (ej.: Persona, CuentasPorPagar).",
    ),
    "TABLA_NOMBRE_CON_SIGLA": _regla(
        "TABLA_NOMBRE_CON_SIGLA", "Nombre de tabla con sigla por validar", "medio",
        "El nombre de la tabla lleva varias mayúsculas seguidas (posible sigla, ej.: MetaTPPP): validar su "
        "significado y, de ser posible, usar palabras descriptivas.",
    ),
    "TABLA_NOMBRE_MUY_LARGO": _regla(
        "TABLA_NOMBRE_MUY_LARGO", "Nombre de tabla muy largo", "bajo",
        "El nombre de la tabla (sin el esquema) no debe pasar de 30 caracteres, ya que dificulta escribir y "
        "leer las consultas.",
    ),
    "COLUMNA_NOMBRE_MUY_LARGO": _regla(
        "COLUMNA_NOMBRE_MUY_LARGO", "Nombre de columna muy largo", "bajo",
        "El nombre de la columna no debe pasar de 40 caracteres, ya que dificulta escribir y leer las consultas.",
    ),
    "TABLA_CON_PALABRA_OMITIBLE": _regla(
        "TABLA_CON_PALABRA_OMITIBLE", "Nombre de tabla con palabra omitible", "alto",
        "El nombre de la tabla no debe incluir palabras de enlace como de, mi o su.",
    ),

    # --- Clave primaria (solo CREATE) -----------------------------------
    "PK_FALTANTE": _regla(
        "PK_FALTANTE", "Tabla sin clave primaria", "critico",
        "Toda tabla nueva debe tener un índice clúster identidad llamado nNombreTablaId.",
    ),
    "PK_COMPUESTA": _regla(
        "PK_COMPUESTA", "Clave primaria compuesta", "alto",
        "La clave primaria debe ser una sola columna identidad (nNombreTablaId).",
    ),
    "PK_NO_CLUSTER": _regla(
        "PK_NO_CLUSTER", "Clave primaria no clúster", "alto",
        "La clave primaria debe ser el índice clúster de la tabla (no NONCLUSTERED).",
    ),
    "PK_NOMBRE_INVALIDO": _regla(
        "PK_NOMBRE_INVALIDO", "Nombre de clave primaria inválido", "alto",
        "La columna de la clave primaria debe llamarse n + NombreTabla + Id (ej.: nPersonaId).",
    ),
    "PK_SIN_IDENTITY": _regla(
        "PK_SIN_IDENTITY", "Clave primaria sin IDENTITY", "alto",
        "La clave primaria debe ser una identidad de la tabla (IDENTITY).",
    ),
    "PK_NO_NUMERICA": _regla(
        "PK_NO_NUMERICA", "Clave primaria no numérica", "medio",
        "De preferencia, la clave primaria debe ser numérica (INT o BIGINT).",
    ),
    "PK_HEREDADA": _regla(
        "PK_HEREDADA", "Clave primaria heredada", "bajo",
        "Caso poco común: la clave primaria es también la relación (FK) con otra tabla (uno a uno) y conserva su "
        "tipo de dato; se valida con el DBA en vez de pedir identidad numérica.",
    ),

    # --- Columnas (CREATE y columnas nuevas de un ALTER) ----------------
    "COLUMNA_PREFIJO_TIPO_INVALIDO": _regla(
        "COLUMNA_PREFIJO_TIPO_INVALIDO", "Prefijo de columna inválido", "alto",
        "La primera letra en minúscula indica el tipo de dato: c texto, n número, b bit, d fecha u hora.",
    ),
    "COLUMNA_NOMBRE_NO_PASCALCASE": _regla(
        "COLUMNA_NOMBRE_NO_PASCALCASE", "Nombre de columna fuera del estándar", "alto",
        "Después del prefijo, el nombre de la columna va en PascalCase, sin guiones bajos "
        "(ej.: cPersonaNombre, dPersonaFechaNacimiento).",
    ),
    "COLUMNA_NOMBRE_CON_SIGLA": _regla(
        "COLUMNA_NOMBRE_CON_SIGLA", "Nombre de columna con sigla por validar", "bajo",
        "El nombre de la columna lleva varias mayúsculas seguidas (posible sigla, ej.: nSaldoTCF): validar "
        "su significado y, de ser posible, usar palabras descriptivas.",
    ),
    "COLUMNA_FECHA_COMO_TEXTO": _regla(
        "COLUMNA_FECHA_COMO_TEXTO", "Fecha definida como texto", "bajo",
        "Una columna con «Fecha» en el nombre está definida como VARCHAR o CHAR: evaluar su cambio a DATE "
        "(el periodo, cPeriodo yyyyMM, no cuenta).",
    ),
    "COLUMNA_NOMBRE_MAL_ESCRITO": _regla(
        "COLUMNA_NOMBRE_MAL_ESCRITO", "Nombre de columna mal escrito", "medio",
        "Una palabra del nombre de la columna parece mal escrita (ej.: dFechaResgistro → dFechaRegistro). Solo "
        "palabras de 6 letras o más con una corrección segura.",
    ),
    "COLUMNA_NOMBRE_CON_NUMERO": _regla(
        "COLUMNA_NOMBRE_CON_NUMERO", "Nombre de columna con números", "alto",
        "El nombre de una columna nueva no puede contener números (ej.: cNombre89).",
    ),
    "COLUMNA_VARBINARY_PROHIBIDA": _regla(
        "COLUMNA_VARBINARY_PROHIBIDA", "Almacenamiento de documentos en la base de datos", "alto",
        "No se permiten columnas VARBINARY ni IMAGE: la base de datos es solo para datos "
        "transaccionales; los documentos van en una solución externa y se registra su ruta.",
    ),
    "COLUMNA_TIPO_LEGACY": _regla(
        "COLUMNA_TIPO_LEGACY", "Tipo de dato legacy", "alto",
        "No se permiten tipos legacy (TEXT, NTEXT, REAL): usar VARCHAR(MAX), NVARCHAR(MAX) o DECIMAL.",
    ),
    "COLUMNA_TIPO_APROXIMADO": _regla(
        "COLUMNA_TIPO_APROXIMADO", "Tipo de dato aproximado", "alto",
        "No se usa FLOAT: guarda valores aproximados. Para montos, tasas y cantidades se emplea DECIMAL(p, s).",
    ),
    "COLUMNA_SIN_COLLATE": _regla(
        "COLUMNA_SIN_COLLATE", "Columna sin COLLATE", "alto",
        "Las columnas de texto deben definir COLLATE, salvo en tablas de DBCMAICA.",
    ),
    "COLLATE_EN_TIPO_NO_TEXTO": _regla(
        "COLLATE_EN_TIPO_NO_TEXTO", "COLLATE en tipo no textual", "alto",
        "COLLATE solo corresponde a columnas CHAR, VARCHAR, NCHAR o NVARCHAR.",
    ),
    "COLUMNA_SIN_NOT_NULL_NI_DEFAULT": _regla(
        "COLUMNA_SIN_NOT_NULL_NI_DEFAULT", "Columna sin NOT NULL ni DEFAULT", "alto",
        "Solo CREATE: toda columna debe ser NOT NULL o tener un valor DEFAULT.",
    ),
    "COLUMNA_NOT_NULL_SIN_DEFAULT_EN_ALTER": _regla(
        "COLUMNA_NOT_NULL_SIN_DEFAULT_EN_ALTER", "Columna NOT NULL sin DEFAULT", "critico",
        "Solo ALTER: una columna nueva NOT NULL necesita un DEFAULT; si no, el ALTER TABLE falla cuando la "
        "tabla ya tiene registros.",
    ),
    "COLUMNA_NULL_EN_ALTER": _regla(
        "COLUMNA_NULL_EN_ALTER", "Evaluar valor por defecto", "bajo",
        "Solo ALTER: la columna nueva acepta NULL. No se exige NOT NULL porque la tabla ya tiene "
        "registros, pero conviene evaluar un valor DEFAULT.",
    ),

    # --- Índices (segunda cajita: CREATE INDEX de la tabla) --------------
    "INDICE_SINTAXIS_INVALIDA": _regla(
        "INDICE_SINTAXIS_INVALIDA", "Índice mal escrito", "critico",
        "El CREATE INDEX debe tener nombre, tabla (ON Esquema.Tabla) y columnas entre paréntesis.",
    ),
    "INDICE_SENTENCIA_NO_RECONOCIDA": _regla(
        "INDICE_SENTENCIA_NO_RECONOCIDA", "Instrucción que no es un índice", "medio",
        "La cajita de índices solo lleva CREATE INDEX; un DROP INDEX u otra instrucción se señala.",
    ),
    "INDICE_PREFIJO_INVALIDO": _regla(
        "INDICE_PREFIJO_INVALIDO", "Nomenclatura incorrecta del índice", "alto",
        "El prefijo indica el tipo: IX clúster, IXN nonclustered, IXU unique clúster, IXUN unique nonclustered.",
    ),
    "INDICE_NOMBRE_NO_ESTANDAR": _regla(
        "INDICE_NOMBRE_NO_ESTANDAR", "Nombre de índice fuera del estándar", "alto",
        "Formato: <Prefijo>_<Tabla>_<Campos indexados>_INC<nn> (nn = columnas incluidas con dos dígitos, "
        "ej.: INC02; solo si hay INCLUDE).",
    ),
    "INDICE_SIN_ESQUEMA": _regla(
        "INDICE_SIN_ESQUEMA", "Índice sin esquema", "alto",
        "El índice se crea sobre Esquema.Tabla (ej.: ON dbo.Cliente).",
    ),
    "INDICE_TABLA_EXISTENTE": _regla(
        "INDICE_TABLA_EXISTENTE", "Índice sobre tabla existente", "medio",
        "Si el índice es de una tabla que ya existe (no se crea en el script), se valida si de verdad lo "
        "necesita: consultas que lo usarán e índices que ya tiene.",
    ),
    "INDICE_COLUMNA_NO_EXISTE": _regla(
        "INDICE_COLUMNA_NO_EXISTE", "Columna del índice inexistente", "critico",
        "Las columnas del índice (y de su INCLUDE) deben existir en la tabla.",
    ),
    "INDICE_COLUMNA_REPETIDA": _regla(
        "INDICE_COLUMNA_REPETIDA", "Columna repetida en el índice", "critico",
        "Una columna no puede repetirse en la clave del índice ni estar a la vez en la clave y en el INCLUDE.",
    ),
    "INDICE_COLUMNA_NO_INDEXABLE": _regla(
        "INDICE_COLUMNA_NO_INDEXABLE", "Columna no válida en índice", "critico",
        "VARCHAR(MAX), NVARCHAR(MAX), VARBINARY(MAX) y XML no pueden ser columna clave de un índice (sí van en "
        "el INCLUDE); TEXT, NTEXT e IMAGE no pueden ir en un índice, ni siquiera en el INCLUDE.",
    ),
    "INDICE_CLUSTERED_CON_PK": _regla(
        "INDICE_CLUSTERED_CON_PK", "Índice clustered innecesario", "alto",
        "La clave primaria se declara como CONSTRAINT PRIMARY KEY CLUSTERED sobre la columna IDENTITY(1,1): "
        "así ya es el índice clustered y no hace falta otro (ni un UNIQUE CLUSTERED sobre la identidad).",
    ),
    "INDICE_SEGUNDO_CLUSTERED": _regla(
        "INDICE_SEGUNDO_CLUSTERED", "Segundo índice clustered", "critico",
        "La tabla ya tiene su clave primaria CLUSTERED: SQL Server no crea un segundo índice clustered.",
    ),
    "INDICE_IDENTIFICA_POR_DESCRIPCION": _regla(
        "INDICE_IDENTIFICA_POR_DESCRIPCION", "Descripción usada como identificador", "alto",
        "Una columna de texto descriptivo no identifica registros: un índice UNIQUE o CLUSTERED no la usa "
        "como clave; la tabla se identifica por su clave primaria identidad (nNombreTablaId).",
    ),
    "INDICE_CLUSTERED_DESCRIPTIVO": _regla(
        "INDICE_CLUSTERED_DESCRIPTIVO", "Índice clustered sobre columna descriptiva", "alto",
        "Un índice CLUSTERED no usa texto descriptivo como clave: se retira y la tabla se ordena por su clave "
        "primaria identidad (CONSTRAINT PRIMARY KEY CLUSTERED).",
    ),
    "INDICE_COLUMNA_DESCRIPTIVA": _regla(
        "INDICE_COLUMNA_DESCRIPTIVA", "Columna descriptiva en el índice", "alto",
        "Se evita indexar texto descriptivo (descripción, dirección, observación, opinión, comentario...), "
        "con o sin prefijo: se indexan "
        "columnas que sirven para buscar o filtrar (códigos, fechas, estados).",
    ),
    "INDICE_INCLUDE_EXTENSO": _regla(
        "INDICE_INCLUDE_EXTENSO", "INCLUDE con muchas columnas", "medio",
        "Un índice con más de 5 columnas en el INCLUDE se valida: cada columna incluida se copia en el índice.",
    ),
    "INDICE_COLUMNA_FIJA_EN_FILTRO": _regla(
        "INDICE_COLUMNA_FIJA_EN_FILTRO", "Columna del índice fija en el filtro", "bajo",
        "En un índice filtrado, una columna de la clave que el WHERE fija en un solo valor (WHERE bVigente = 1) "
        "no aporta: se retira de la clave.",
    ),
    "INDICE_DUPLICADO": _regla(
        "INDICE_DUPLICADO", "Índice duplicado", "medio",
        "No debe haber dos índices con las mismas columnas clave (ni uno igual a la clave primaria).",
    ),
    # Usuaria, 11 nov.: en una tabla o columna nueva, validar si el VARCHAR(MAX) puede tener una longitud definida.
    "COLUMNA_VARCHAR_MAX": ReglaDiccionario(
        codigo="COLUMNA_VARCHAR_MAX",
        nombre="Uso de VARCHAR(MAX)",
        severidad="medio",
        descripcion="Una columna nueva (N)VARCHAR(MAX) que no guarda JSON, XML ni HTML: validar si puede tener una "
                    "longitud definida.",
        alcance="tabla",
        activo=True,
    ),
    # --- Esquema (CREATE SCHEMA, usuaria 29 nov.): solo estas tres; el nombre, el GO y lo demás no se observan.
    "ESQUEMA_METADATOS_SISTEMA": _regla(
        "ESQUEMA_METADATOS_SISTEMA", "Consulta de metadatos del sistema", "alto",
        "El script del esquema no consulta tablas internas de SQL Server (sys.schemas, sys.objects…) para ver si "
        "ya existe.",
    ),
    "ESQUEMA_SQL_DINAMICO": _regla(
        "ESQUEMA_SQL_DINAMICO", "Uso de SQL dinámico", "alto",
        "El esquema se crea con CREATE SCHEMA directo, no armado como texto con EXEC o sp_executesql.",
    ),
    "ESQUEMA_TRANSACCION_INCOMPLETA": _regla(
        "ESQUEMA_TRANSACCION_INCOMPLETA", "Transacción sin COMMIT o ROLLBACK", "alto",
        "Si el script del esquema abre una transacción (BEGIN TRANSACTION), debe tener su COMMIT y su ROLLBACK.",
    ),
    # Usuaria, 29 nov.: SQL Server acepta «;;» (lo probó en SQLEXPRESS), pero es desorden: baja. Tabla, índices y esquema.
    "PUNTO_Y_COMA_REPETIDO": _regla(
        "PUNTO_Y_COMA_REPETIDO", "Punto y coma repetido", "bajo",
        "Cada instrucción termina con un solo punto y coma; el segundo (;;) no hace nada.",
    ),
}
